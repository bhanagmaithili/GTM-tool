"""Publish (new flow), Newsletter: "Create the Brevo draft" from the agent's package. DRAFT ONLY: the Brevo client is mocked and only create_draft, update_draft and campaign (read) may ever be called; a second press updates the same draft."""

from __future__ import annotations

import re
import uuid
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.tool_publish import NotConnected
from gtm.modules.content_publish import brevo_draft
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from tests.gtm.test_gtm_content_publish_page import URL, _on, _setup

PACK = {
    "target": "brevo",
    "mode": "draft",
    "send": False,
    "name": "Newsletter - Late go-lives - Nov 2026",
    "subject": "Your go-live is late. The plan is probably fine.",
    "previewText": "Repeated manual configuration work is where the weeks go.",
    "sender": {"name": "Beacon", "email": "news@beacon.li"},
    "htmlContent": "<p>Most late go-lives are not planning failures.</p>",
    "textContent": "Most late go-lives are not planning failures.",
    "tag": "newsletter",
    "recipients": {"listIds": [12]},
    "link": {"url": "https://beacon.li/implementation?utm_source=brevo&utm_medium=email"},
}
ALLOWED = {"create_draft", "update_draft", "campaign"}


class FakeBrevo:
    """Has NO send, schedule or status method at all: a call to anything else is an AttributeError, which fails the test."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.drafts: list[dict] = []
        self.updates: list[tuple[int, dict]] = []
        self.status = "draft"
        self.gone = False

    async def create_draft(self, **given) -> int:
        self.calls.append("create_draft")
        self.drafts.append(given)
        return 501

    async def update_draft(self, campaign_id: int, **given) -> None:
        self.calls.append("update_draft")
        self.updates.append((campaign_id, given))

    async def campaign(self, campaign_id: int) -> dict | None:
        self.calls.append("campaign")
        return None if self.gone else {"id": campaign_id, "status": self.status}


@pytest.fixture
def fake(monkeypatch):
    brevo = FakeBrevo()

    async def client_for(session):
        return brevo

    monkeypatch.setattr(brevo_draft, "client_for", client_for)
    return brevo


async def _newsletter(api, db_session, package=PACK, *, approve=True):
    s = await _setup(api, db_session, channel="Newsletter")
    await _on(api, s, "Newsletter", db_session)
    pid = uuid.UUID(s["pid"])
    await db_session.execute(
        text("UPDATE content_pieces SET kind = 'newsletter', title = 'Late go-lives' WHERE id = :p"), {"p": pid}
    )
    if package is not None:
        db_session.add(
            Run(
                id=uuid.uuid4(),
                sequence_id=None,
                channel_key="newsletter",
                period_start=date(2026, 11, 23),
                piece_id=pid,
                package=package,
            )
        )
    await db_session.commit()
    return s, s["pid"]


def _row(rows, pid):
    return next(r for r in rows if r["piece_id"] == pid)


async def test_the_publish_row_shows_the_package_and_the_button_is_ready(api, db_session, fake):
    s, pid = await _newsletter(api, db_session)
    row = _row((await api.get(URL, headers=s["harikas"])).json()["rows"], pid)
    brevo = row["brevo"]
    assert (
        row["destination"] == "brevo"
        and brevo["can_create"]
        and brevo["reason"] is None
        and brevo["campaign_id"] is None
    )
    assert (
        brevo["subject"] == PACK["subject"]
        and brevo["preheader"] == PACK["previewText"]
        and brevo["sender"] == "Beacon <news@beacon.li>"
        and brevo["list_ids"] == [12]
    )


async def test_the_press_makes_one_draft_with_subject_preheader_body_link_sender_and_list_and_nothing_else(
    api, db_session, fake
):
    s, pid = await _newsletter(api, db_session)
    got = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    assert got.status_code == 200, got.text
    body = got.json()
    assert (
        body["campaign_id"] == 501
        and body["status_text"] == "Draft in Brevo, not sent"
        and body["campaign_url"].endswith("/501")
        and body["can_create"]
    )
    (made,) = fake.drafts
    assert (
        made["subject"] == PACK["subject"]
        and made["preview_text"] == PACK["previewText"]
        and made["list_id"] == 12
        and (made["sender_name"], made["sender_email"]) == ("Beacon", "news@beacon.li")
    )
    assert (
        "Most late go-lives" in made["html"]
        and PACK["link"]["url"].replace("&", "&amp;") in made["html"]
        and len(made["name"]) <= 60
    )
    assert set(fake.calls) <= ALLOWED and fake.calls == ["create_draft"]
    events = (await db_session.scalars(select(Event).where(Event.kind == "brevo_draft"))).all()
    assert len(events) == 1 and events[0].body == "Draft in Brevo, not sent. Brevo campaign 501 (created); list 12."
    again = _row((await api.get(URL, headers=s["harikas"])).json()["rows"], pid)["brevo"]
    assert again["campaign_id"] == 501 and again["status_text"] == "Draft in Brevo, not sent" and again["made_at"]


async def test_a_second_press_updates_the_same_draft_and_never_makes_a_new_one(api, db_session, fake):
    s, pid = await _newsletter(api, db_session)
    await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    second = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["raghavs"])
    assert second.status_code == 200 and second.json()["campaign_id"] == 501
    assert len(fake.drafts) == 1 and [u[0] for u in fake.updates] == [501] and set(fake.calls) <= ALLOWED
    assert (
        fake.updates[0][1]["subject"] == PACK["subject"] and fake.updates[0][1]["preview_text"] == PACK["previewText"]
    )
    assert (
        len((await db_session.scalars(select(Event).where(Event.kind == "brevo_draft"))).all()) == 2
    )  # the story says created, then updated


async def test_a_draft_that_is_gone_or_no_longer_a_draft_in_brevo_is_never_touched_or_remade(api, db_session, fake):
    s, pid = await _newsletter(api, db_session)
    await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    fake.status = "sent"
    sent = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    assert sent.status_code == 409 and "no longer a draft in Brevo (sent)" in sent.text and not fake.updates
    fake.status, fake.gone = "draft", True
    gone = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    assert (
        gone.status_code == 409
        and "no longer has this draft" in gone.text
        and len(fake.drafts) == 1
        and not fake.updates
    )


@pytest.mark.parametrize(
    "change, said",
    [
        ({"send": True}, "send false"),
        ({"mode": "live"}, "send false"),
        ({"recipients": {}}, "Brevo list"),
        ({"sender": {"name": "Beacon"}}, "sender"),
        ({"htmlContent": ""}, "text"),
        ({"subject": ""}, "subject"),
    ],
)
async def test_a_package_that_is_not_a_clean_draft_is_refused_before_any_brevo_call(
    api, db_session, fake, change, said
):
    s, pid = await _newsletter(api, db_session, package={**PACK, **change})
    assert _row((await api.get(URL, headers=s["harikas"])).json()["rows"], pid)["brevo"]["can_create"] is False
    got = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    assert got.status_code == 422 and said in got.text and fake.calls == []


async def test_no_package_no_draft(api, db_session, fake):
    s, pid = await _newsletter(api, db_session, package=None)
    got = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    assert got.status_code == 422 and "no Brevo package" in got.text and fake.calls == []
    assert _row((await api.get(URL, headers=s["harikas"])).json()["rows"], pid)["brevo"]["reason"]


async def test_the_publish_write_gate_holds_and_a_tool_that_is_not_connected_says_so(
    api, db_session, fake, monkeypatch
):
    s, pid = await _newsletter(api, db_session)
    assert (
        await api.post(f"{URL}/{pid}/brevo-draft", headers=s["others"])
    ).status_code == 403  # not named: the page is not open to them
    assert fake.calls == []

    async def off(session):
        raise NotConnected("This tool's connection is switched off in Settings, Integrations.")

    monkeypatch.setattr(brevo_draft, "client_for", off)
    got = await api.post(f"{URL}/{pid}/brevo-draft", headers=s["harikas"])
    assert got.status_code == 409 and "switched off" in got.text
    assert (await db_session.scalars(select(Event).where(Event.kind == "brevo_draft"))).first() is None


async def test_a_piece_that_is_not_a_newsletter_on_the_new_flow_has_no_such_button(api, db_session, fake):
    s = await _setup(api, db_session)  # a LinkedIn post
    await _on(api, s, db=db_session)
    assert (await api.post(f"{URL}/{s['pid']}/brevo-draft", headers=s["harikas"])).status_code == 404
    assert all(r["brevo"] is None for r in (await api.get(URL, headers=s["harikas"])).json()["rows"])


def test_the_module_can_only_ever_call_the_drafting_and_reading_methods_of_the_client():
    source = Path(brevo_draft.__file__).read_text()
    assert set(re.findall(r"\bbrevo\.(\w+)\(", source)) == ALLOWED
    assert not re.search(
        r"send_test|sendNow|scheduledAt|\.send\(", source.replace("never sends", "").replace("send false", "")
    )
