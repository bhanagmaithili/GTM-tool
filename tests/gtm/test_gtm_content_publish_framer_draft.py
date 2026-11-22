"""New-flow Publish, Framer: the agent's packaged page is written as a DRAFT item through the existing Framer client (mocked here; the real Framer is never called). A second press updates the same item, the state and item id show on the
Publish row and in History, the hourly check keeps marking it posted, and nothing can make it live from here."""
from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import select, text

from gtm.integrations.framer import Framer
from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.tool_publish_framer_channels import ARTICLES, COMPARISON, PILLAR
from gtm.modules.content_publish import framer_draft
from gtm.modules.content_sequences.models import ContentRunRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_publish_page import MARKETING, URL, _person
from tests.gtm.test_gtm_tool_publish_framer import FAKE, KEY, _on as _slot_on, framer as framer_module  # noqa: F401

PAYLOAD = {"title": "Why Enterprise SaaS Implementations Run Late", "slug": "why-implementations-run-late", "body_html": "<p>Teams repeat the same configuration work.</p>", "meta_title": "Why implementations run late | Beacon",
           "meta_description": "What slows go-lives.", "faq": [{"q": "Why late?", "a": "Repeated work."}, {"q": "Fix?", "a": "Automate."}], "internal_links": [{"anchor": "a", "url": "https://beacon.li/x"}], "author": "Rakesh"}
PACKAGE = {"target": "framer", "payload": PAYLOAD, "final_url_expected": "https://www.beacon.li/pillar/why-implementations-run-late", "utm_links": [], "json_ld": {}}


@pytest.fixture(autouse=True)
def _framer(monkeypatch):
    FAKE.__init__()

    async def saved(session, tool, needed):
        return {"api_key": KEY, "project_url": "https://framer.com/projects/x"}

    monkeypatch.setattr(framer_module, "values_for", saved)
    monkeypatch.setattr(framer_module, "Framer", lambda key, project: FAKE)


async def _piece(api, db_session, package=PACKAGE, slot=True):
    author, mine = await _person(db_session)
    approver, theirs = await _person(db_session)
    other, others = await _person(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Why implementations run late", "kind": "page", "channel": "Pillar pages (5)", "body": "Approved text.", "approver_id": str(approver)})).json()["id"]
    await db_session.execute(text("UPDATE content_pieces SET publish_target = 'Pillar pages' WHERE id = :i"), {"i": pid})
    await db_session.commit()
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    if package is not None:
        db_session.add(ContentRunRecord(channel_key="pillar pages", period_start=date(2026, 11, 22), piece_id=uuid.UUID(pid), package=package))
        await db_session.commit()
    if slot:
        await _slot_on(api, db_session)  # the Framer slot is switched on AFTER approval: no old-way row yet
    await db_session.execute(text("UPDATE mp_channel SET new_flow = true WHERE name LIKE 'Pillar pages%'"))
    await db_session.commit()
    return {"pid": pid, "mine": mine, "others": others, "others_id": other, "theirs": theirs, "author": author}


async def _flow_on(api, db_session, s):
    from gtm.modules.marketing_plan import seed

    await seed.apply(db_session, dry_run=False)
    await db_session.execute(text("UPDATE mp_channel SET new_flow = true WHERE name LIKE 'Pillar pages%'"))
    await db_session.commit()
    admin = await make_user(db_session, role="admin")
    named = await api.put(f"{URL}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"people": [str(s["author"]), str(s["others_id"])]})  # the author and the other person are named; only the author may press
    assert named.status_code == 200, named.text
    return s


def test_a_page_collection_is_filled_from_the_package_by_exact_field_names_and_faq_becomes_html():
    fields, notes = framer_draft.fields_for(PILLAR, ["Title", "Slug", "Body", "Meta title", "Meta description", "CRM ID", "Author", "Published date", "FAQ"], PACKAGE, "Someone", "2026-11-22", {})
    assert fields["Body"] == PAYLOAD["body_html"] and fields["Meta title"] == PAYLOAD["meta_title"] and fields["Author"] == "Rakesh" and fields["Published date"] == "2026-11-22" and notes == []
    assert fields["FAQ"] == "<h3>Why late?</h3><p>Repeated work.</p><h3>Fix?</h3><p>Automate.</p>"
    comp, _ = framer_draft.fields_for(COMPARISON, ["Competitor", "FAQ"], PACKAGE, "x", "2026-11-22", {"competitor": "Acme"})
    assert comp["Competitor"] == "Acme"
    bare, note = framer_draft.fields_for(PILLAR, ["FAQ"], {"payload": {**PAYLOAD, "faq": [], "author": None}}, "Byline Person", "2026-11-22", {})
    assert "FAQ" not in bare and bare["Author"] == "Byline Person" and note  # no FAQ: said, not hidden


def test_the_blog_articles_collection_uses_its_own_names_and_at_most_five_faq_pairs():
    faq = [{"q": f"q{i}", "a": f"a{i}"} for i in range(7)]
    available = ["Title", "Slug", "Date", "Content", "Meta Title", "Meta Description", *[f"FAQ {p} {n}" for n in range(1, 6) for p in ("Question", "Answer")]]
    fields, notes = framer_draft.fields_for(ARTICLES, available, {"payload": {**PAYLOAD, "faq": faq}}, "x", "2026-11-22", {})
    assert fields["Content"] == PAYLOAD["body_html"] and fields["Meta Title"] == PAYLOAD["meta_title"] and fields["Date"] == "2026-11-22" and fields["FAQ Question 5"] == "q4" and "FAQ Question 6" not in fields and notes == ["Only the first 5 FAQ questions went to Framer."]


def test_the_client_has_no_way_to_publish_or_deploy():
    assert not any(name in dir(Framer) for name in ("publish", "deploy", "make_live", "go_live"))


async def test_the_press_needs_a_yes_a_package_an_approved_piece_and_its_author(api, db_session):
    s = await _piece(api, db_session)
    await _flow_on(api, db_session, s)
    press = f"{URL}/{s['pid']}/framer-draft"
    assert (await api.post(press, headers=s["mine"], json={})).status_code == 409  # no yes: "Confirm first: This writes a DRAFT item in Framer. Nothing goes live."
    assert (await api.post(press, headers=s["others"], json={"confirmed": True})).status_code == 403  # not its author
    assert FAKE.upserts == []
    row = (await api.get(URL, headers=s["mine"])).json()["rows"][0]
    assert row["framer"]["can_put"] is True and row["framer"]["state"] == "none" and row["framer"]["ask"] == "This writes a DRAFT item in Framer. Nothing goes live."
    assert {r["label"] for r in row["package"]["rows"]} >= {"Page title", "Slug", "Expected address"}


async def test_no_package_means_no_button_and_a_refusal(api, db_session):
    s = await _piece(api, db_session, package=None)
    await _flow_on(api, db_session, s)
    row = (await api.get(URL, headers=s["mine"])).json()["rows"][0]
    assert row["framer"]["can_put"] is False and row["framer"]["ready"] is False
    answer = await api.post(f"{URL}/{s['pid']}/framer-draft", headers=s["mine"], json={"confirmed": True})
    assert answer.status_code == 409 and "no package from the agent" in answer.text and FAKE.upserts == []


async def test_a_press_writes_one_draft_item_and_a_second_press_updates_the_same_one(api, db_session):
    s = await _piece(api, db_session)
    await _flow_on(api, db_session, s)
    press = f"{URL}/{s['pid']}/framer-draft"
    first = await api.post(press, headers=s["mine"], json={"confirmed": True})
    assert first.status_code == 200, first.text
    assert first.json()["state"] == "draft" and first.json()["words"] == "Draft in Framer, not live" and first.json()["item_id"] == "item-1"
    written = FAKE.upserts[0]["fields"]
    assert written["Title"] == PAYLOAD["title"] and written["Body"] == PAYLOAD["body_html"] and written["Slug"] == PAYLOAD["slug"] and "draft" not in {k.lower() for k in written}
    assert FAKE.upserts[0]["crm_id"] == s["pid"]  # found by the CRM id
    again = await api.post(press, headers=s["mine"], json={"confirmed": True})
    assert again.status_code == 200 and again.json()["item_id"] == "item-1" and len(FAKE.items) == 1 and len(FAKE.upserts) == 2  # the same item, never a second
    shown = (await api.get(URL, headers=s["mine"])).json()["rows"][0]
    assert shown["framer"]["again"] is True and shown["framer"]["item_id"] == "item-1" and shown["state"] == "staged" and shown["can_mark_posted"] is False
    row = await flow.row_of(db_session, uuid.UUID(s["pid"]))
    assert row.state == "staged" and row.external_id == "item-1" and row.details["source"] == "package"
    events = (await db_session.scalars(select(Event).where(Event.piece_id == uuid.UUID(s["pid"]), Event.kind == "publish_details"))).all()
    assert len(events) == 2 and all("Draft in Framer, not live" in e.body and "item-1" in e.body for e in events)  # History says so


async def test_an_item_published_or_edited_in_framer_is_left_alone_and_the_reason_is_said(api, db_session):
    s = await _piece(api, db_session)
    await _flow_on(api, db_session, s)
    press = f"{URL}/{s['pid']}/framer-draft"
    assert (await api.post(press, headers=s["mine"], json={"confirmed": True})).status_code == 200
    item = FAKE.items[s["pid"]]
    item["title"] = "Changed in Framer"
    answer = await api.post(press, headers=s["mine"], json={"confirmed": True})
    assert answer.status_code == 422 and "changed in Framer" in answer.text
    item.update(title=PAYLOAD["title"], draft=False)  # a person made it live in Framer
    answer = await api.post(press, headers=s["mine"], json={"confirmed": True})
    assert answer.status_code == 422 and "not a draft in Framer any more" in answer.text and len(FAKE.upserts) == 1


async def test_with_the_framer_slot_off_it_says_so_and_writes_nothing(api, db_session):
    s = await _piece(api, db_session, slot=False)
    await _flow_on(api, db_session, s)
    answer = await api.post(f"{URL}/{s['pid']}/framer-draft", headers=s["mine"], json={"confirmed": True})
    assert answer.status_code == 409 and "Framer slot is switched off" in answer.text and FAKE.upserts == []


async def test_a_package_with_no_slug_or_the_test_slug_writes_nothing(api, db_session):
    for bad in ({"slug": ""}, {"slug": "test-do-not-publish"}):
        s = await _piece(api, db_session, package={**PACKAGE, "payload": {**PAYLOAD, **bad}})
        await _flow_on(api, db_session, s)
        answer = await api.post(f"{URL}/{s['pid']}/framer-draft", headers=s["mine"], json={"confirmed": True})
        assert answer.status_code == 422 and FAKE.upserts == []


async def test_the_existing_check_marks_it_posted_once_a_person_makes_it_live_in_framer(api, db_session):
    s = await _piece(api, db_session)
    await _flow_on(api, db_session, s)
    assert (await api.post(f"{URL}/{s['pid']}/framer-draft", headers=s["mine"], json={"confirmed": True})).status_code == 200
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=s["mine"])
    assert (await flow.row_of(db_session, uuid.UUID(s["pid"]))).state == "staged"  # still a draft there: the check changes nothing
    FAKE.items[s["pid"]]["draft"] = False  # a person made it live in Framer
    live = "https://www.beacon.li/pillar/" + PAYLOAD["slug"]
    FAKE.pages[live] = (200, "<title>Why implementations run late</title>")
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=s["mine"])
    await db_session.commit()
    shown = (await api.get(URL, headers=s["mine"])).json()["rows"]
    assert shown[0]["state"] == "posted" and shown[0]["framer"]["state"] == "live"


async def test_the_piece_page_says_draft_in_framer_not_live_with_the_item_once_it_is_written(api, db_session):
    s = await _piece(api, db_session)
    await _flow_on(api, db_session, s)
    page = f"{URL}/{s['pid']}/page"
    assert "Draft in Framer" not in str((await api.get(page, headers=s["mine"])).json().get("agent_note"))
    assert (await api.post(f"{URL}/{s['pid']}/framer-draft", headers=s["mine"], json={"confirmed": True})).status_code == 200
    assert (await api.get(page, headers=s["mine"])).json()["agent_note"] == "Draft in Framer, not live (item item-1)"
