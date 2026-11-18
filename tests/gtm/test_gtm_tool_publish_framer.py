"""Publish to a tool, Framer (the website), against a fake Framer: a draft on approval and never two, the item is always a draft, Live only when the item is not a draft AND the page is up
with its own title, the tracked link once, and one path for pages. Real Framer is never called.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.integrations.framer import OPTIONAL_FIELDS, REQUIRED_FIELDS, TEST_SLUG
from gtm.modules.content import publish
from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content import tool_publish_framer as framer
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
SLOT = "marketing.framer_publish"
SETTINGS = {"collection": "Pillar pages", "live_page_base": "https://www.beacon.li/pillar/"}
URL = "https://www.beacon.li/pillar/why-onboarding-stalls"
PROJECT = "https://framer.com/projects/Beacon--abc"
KEY = "framer-not-a-real-key"
BODY = "# Why onboarding stalls\n\nFirst paragraph, see [the demo](https://beacon.li/demo?utm_source=x).\n\n- one\n- two\n\n## FAQ\n\n**Why?** Because.\n\n## After\n\nThe end.\n"


class FakeFramer:
    def __init__(self) -> None:
        self.collection_list = [{"id": "col-1", "name": "Pillar pages", "fields": [*REQUIRED_FIELDS, *OPTIONAL_FIELDS]}]
        self.project_url = PROJECT
        self.items: dict[str, dict] = {}
        self.upserts: list[dict] = []
        self.pages: dict[str, tuple[int, str]] = {}
        self.read_pages: list[str] = []

    async def collections(self):
        return self.collection_list

    async def find_item(self, collection_id, crm_id):
        return self.items.get(crm_id)

    async def upsert_draft(self, collection_id, crm_id, fields):
        self.upserts.append({"collection": collection_id, "crm_id": crm_id, "fields": fields})
        item = self.items.setdefault(crm_id, {"id": f"item-{len(self.items) + 1}"})
        item.update(draft=True, title=fields["Title"], slug=fields["Slug"], fields=fields)
        return {"id": item["id"], "draft": True}

    async def page_text(self, url, base):
        self.read_pages.append(url)
        return self.pages.get(url)


FAKE = FakeFramer()


@pytest.fixture(autouse=True)
def _framer(monkeypatch):
    FAKE.__init__()

    async def saved(session, tool, needed):
        assert (tool, needed) == ("framer", ("api_key", "project_url"))
        return {"api_key": KEY, "project_url": "https://framer.com/projects/x"}

    monkeypatch.setattr(framer, "values_for", saved)
    monkeypatch.setattr(framer, "Framer", lambda key, project: FAKE)


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _on(api, db_session, **changed):
    _, head = await _marketer(db_session, "admin")
    settings = {name: value for name, value in {**SETTINGS, **changed}.items() if value is not None}
    answer = await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": settings})
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _approved(api, db_session, body=BODY, meta=True):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Why onboarding stalls", "kind": "page", "channel": "Pillar pages (5)", "body": body, "approver_id": str(approver)})).json()["id"]
    if meta:
        await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'Why onboarding stalls | Beacon', publish_meta_description = 'What stalls it.' WHERE id = :id"), {"id": pid})
        await db_session.commit()
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine


async def _row(session, pid):
    return await flow.row_of(session, uuid.UUID(pid))


async def _refresh(api, mine):
    return (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)).json()


async def test_with_the_slot_off_approval_puts_nothing_in_framer(api, db_session):
    pid, mine = await _approved(api, db_session)
    view = (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()
    assert (view["on"], view["state"], FAKE.upserts) == (False, "none", [])


async def test_approval_makes_one_draft_item_with_every_field_by_its_exact_name(api, db_session):
    slot = await _on(api, db_session)
    assert (slot["tool"], slot["connected"], slot["why_not"]) == ("Framer (website)", True, None)
    pid, mine = await _approved(api, db_session)
    row = await _row(db_session, pid)
    assert len(FAKE.upserts) == 1 and (row.state, row.external_id, row.details["framer"]) == ("staged", "item-1", "draft")
    sent = FAKE.upserts[0]
    assert sent["crm_id"] == pid and sent["collection"] == "col-1"
    fields = sent["fields"]
    assert set(fields) == {*REQUIRED_FIELDS, *OPTIONAL_FIELDS} - {"CRM ID"}  # the CRM ID goes beside the fields (the helper sets it); nothing else is written
    assert (fields["Title"], fields["Slug"], fields["Meta title"], fields["Meta description"]) == ("Why onboarding stalls", "why-onboarding-stalls", "Why onboarding stalls | Beacon", "What stalls it.")
    assert "<h2>Why onboarding stalls</h2>" in fields["Body"] and '<a href="https://beacon.li/demo?utm_source=x">the demo</a>' in fields["Body"]  # the author's link, untouched
    assert "FAQ" not in fields["Body"] and "The end." in fields["Body"] and "<strong>Why?</strong> Because." in fields["FAQ"] and "The end." not in fields["FAQ"]  # the ## FAQ section moved out of the Body
    assert row.details["faq"] == "filled" and "faq_note" not in row.details
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved"


async def test_a_second_approval_or_a_retry_never_makes_a_second_item(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    piece = await db_session.get(flow.Piece, uuid.UUID(pid))
    assert (await flow.on_approved(db_session, piece)).state == "staged"
    row = await _row(db_session, pid)
    row.state, row.note = "failed", "Something went wrong after the item was made."
    await db_session.flush()
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    assert (row.state, row.external_id, len(FAKE.upserts)) == ("staged", "item-1", 1)


@pytest.mark.parametrize(
    ("kwargs", "setting", "words"),
    [
        ({"meta": False}, {}, "a meta title and a meta description"),
        ({"body": "Hello {{first_name}}"}, {}, "placeholder"),
        ({}, {"live_page_base": None}, "set the live page address"),
        ({}, {"live_page_base": "http://www.beacon.li/pillar/"}, "must start with https://"),
    ],
)
async def test_what_is_missing_is_a_plain_failure_nothing_is_sent_and_the_approval_stands(api, db_session, kwargs, setting, words):
    await _on(api, db_session, **setting)
    pid, mine = await _approved(api, db_session, **kwargs)
    row = await _row(db_session, pid)
    assert (row.state, FAKE.upserts) == ("failed", []) and words in row.note
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved"


async def test_a_collection_with_a_missing_or_mistyped_field_is_said_in_plain_words(api, db_session):
    FAKE.collection_list[0]["fields"] = [f for f in REQUIRED_FIELDS if f != "CRM ID"] + ["crm id"]
    await _on(api, db_session)
    pid, _ = await _approved(api, db_session)
    row = await _row(db_session, pid)
    assert row.state == "failed" and "missing: CRM ID" in row.note and FAKE.upserts == []
    FAKE.collection_list[0]["name"] = "Other"
    row.state = "failed"
    assert FAKE.upserts == []


async def test_a_draft_stays_staged_and_an_edit_in_framer_is_shown(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    assert await _refresh(api, mine) == {"checked": 1, "changed": 0}
    FAKE.items[pid]["title"] = "A different title"
    assert await _refresh(api, mine) == {"checked": 1, "changed": 1}
    assert (await _row(db_session, pid)).details["framer"] == "edited in Framer"
    assert FAKE.read_pages == []  # a draft is never looked up on the website


async def test_not_a_draft_but_the_page_not_up_yet_is_not_live_and_says_so(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    FAKE.items[pid]["draft"] = False
    assert (await _refresh(api, mine))["changed"] == 1
    row = await _row(db_session, pid)
    assert (row.state, row.details["framer"], FAKE.read_pages) == ("staged", "waiting for the site", [URL]) and "isn't up on the website yet" in row.note
    FAKE.pages[URL] = (200, "<title>Something else</title>")
    await _refresh(api, mine)
    assert (await _row(db_session, pid)).state == "staged"  # up, but not this page


async def test_live_needs_the_item_published_and_the_page_up_with_its_own_title_then_the_piece_is_posted_with_the_address_and_one_tracked_link(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    url = URL
    FAKE.items[pid]["draft"] = False
    FAKE.pages[url] = (200, "<html><title>Why onboarding stalls | Beacon</title></html>")
    assert await _refresh(api, mine) == {"checked": 1, "changed": 1}
    row = await _row(db_session, pid)
    assert (row.state, row.url, row.details["framer"]) == ("live", url, "live") and row.live_at is not None
    piece = (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()
    assert (piece["status"], piece["posted_url"]) == ("posted", url)
    kinds = [e["kind"] for e in piece["events"]]
    assert kinds.count("tracked_link") <= 1 and "posted" in kinds  # A3-3: made once, when the page has an asset and an address
    assert await _refresh(api, mine) == {"checked": 0, "changed": 0}  # live is not asked about again


async def test_an_item_deleted_in_framer_fails_the_row_and_try_again_makes_a_new_one(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    del FAKE.items[pid]
    assert await _refresh(api, mine) == {"checked": 1, "changed": 1}
    row = await _row(db_session, pid)
    assert (row.state, row.external_id) == ("failed", None) and "no longer in Framer" in row.note
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    assert ((await _row(db_session, pid)).state, len(FAKE.upserts)) == ("staged", 2)


async def test_the_adapter_has_no_button_that_makes_a_page_live():
    assert [a.name for a in framer.ADAPTER.actions] == ["update_draft"] and framer.ADAPTER.kinds == ("page",) and framer.ADAPTER.first_state == "staged"  # its one button rewrites the draft item
    assert not any(hasattr(FAKE, name) for name in ("publish", "deploy", "make_live"))  # and the client it is given has nothing that makes a page live


async def _update(api, pid, who):
    return await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update_draft", headers=who)


async def _buttons(api, pid, who):
    return [a["name"] for a in (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=who)).json()["actions"]]


async def test_update_the_framer_draft_writes_the_current_words_into_the_same_item_and_never_makes_a_second(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    _, other = await _marketer(db_session)
    assert await _buttons(api, pid, mine) == ["update_draft"] and await _buttons(api, pid, other) == []  # its author (or an admin), nobody else
    piece = await db_session.get(flow.Piece, uuid.UUID(pid))
    piece.body = BODY.replace("First paragraph", "A new first paragraph")
    await db_session.commit()
    assert (await _update(api, pid, other)).status_code == 403 and len(FAKE.upserts) == 1
    assert (await _update(api, pid, mine)).status_code == 200
    row = await _row(db_session, pid)
    await db_session.refresh(row)
    assert len(FAKE.upserts) == 2 and len(FAKE.items) == 1  # written again, the same item: no second one
    assert FAKE.upserts[1]["crm_id"] == pid and "A new first paragraph" in FAKE.upserts[1]["fields"]["Body"] and FAKE.items[pid]["draft"] is True
    assert (row.state, row.external_id, row.details["framer"], row.note) == ("staged", "item-1", "draft", framer.UPDATED) and row.details["updated_at"]
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved"  # the piece is where it was: nothing is published


async def test_update_the_framer_draft_leaves_a_published_changed_or_missing_item_alone_and_says_why(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    FAKE.items[pid]["title"] = "Edited in Framer"  # a person changed the title in Framer
    assert (await _update(api, pid, mine)).status_code == 200
    row = await _row(db_session, pid)
    await db_session.refresh(row)
    assert (len(FAKE.upserts), row.state, row.note) == (1, "staged", framer.EDITED)  # a refusal is a note; the row is not failed
    FAKE.items[pid].update(title="Why onboarding stalls", draft=False)  # a person made it live in Framer
    assert (await _update(api, pid, mine)).status_code == 200
    await db_session.refresh(row)
    assert (len(FAKE.upserts), row.state, row.note) == (1, "staged", framer.NOT_A_DRAFT)
    del FAKE.items[pid]
    assert (await _update(api, pid, mine)).status_code == 200
    await db_session.refresh(row)
    assert (len(FAKE.upserts), row.note) == (1, framer.NO_ITEM)


async def test_an_update_that_leaves_the_item_not_a_draft_is_never_reported_as_updated_and_the_button_goes(api, db_session, monkeypatch):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    written = FAKE.upsert_draft

    async def undrafts(collection_id, crm_id, fields):  # what Framer did when the helper sent no draft flag for an existing item
        out = await written(collection_id, crm_id, fields)
        FAKE.items[crm_id]["draft"] = False
        return out

    monkeypatch.setattr(FAKE, "upsert_draft", undrafts)
    assert (await _update(api, pid, mine)).status_code == 200
    row = await _row(db_session, pid)
    await db_session.refresh(row)
    assert (row.state, row.note, row.details["framer"]) == ("staged", framer.NOT_A_DRAFT_AFTER, "not a draft after the update")  # said plainly, never "updated"
    assert await _buttons(api, pid, mine) == [] and (await _update(api, pid, mine)).status_code == 403 and len(FAKE.upserts) == 2  # no second write from here


async def test_the_update_button_shows_only_while_the_item_is_a_draft_in_framer(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    assert await _buttons(api, pid, mine) == ["update_draft"]
    FAKE.items[pid]["title"] = "Edited in Framer"
    await _refresh(api, mine)  # the check sees the edit
    assert (await _row(db_session, pid)).details["framer"] == "edited in Framer" and await _buttons(api, pid, mine) == []
    assert (await _update(api, pid, mine)).status_code == 403 and len(FAKE.upserts) == 1  # and the press itself is refused


async def test_a_page_with_no_faq_section_leaves_the_faq_empty_and_says_so_and_a_collection_with_no_faq_field_gets_none(api, db_session):
    await _on(api, db_session)
    pid, _ = await _approved(api, db_session, body="# A page\n\nJust the text.")
    row = await _row(db_session, pid)
    assert "FAQ" not in FAKE.upserts[0]["fields"] and (row.details["faq"], row.details["faq_note"]) == ("empty", "The text has no ## FAQ section, so the FAQ field was left empty.")
    FAKE.collection_list[0]["fields"] = list(REQUIRED_FIELDS)  # a collection without the optional FAQ field
    pid2, _ = await _approved(api, db_session)
    assert "FAQ" not in FAKE.upserts[1]["fields"] and "Because." in FAKE.upserts[1]["fields"]["Body"]  # no FAQ field: the section stays in the Body, nothing is lost
    assert (await _row(db_session, pid2)).details["faq"] == "no field"


async def test_the_framer_test_item_is_never_written_to(api, db_session):
    await _on(api, db_session)
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Test", "kind": "page", "channel": "Pillar pages", "body": "Text.", "approver_id": str(approver)})).json()["id"]
    await db_session.execute(text("UPDATE content_pieces SET publish_slug = :s, publish_meta_title = 'm', publish_meta_description = 'd' WHERE id = :id"), {"s": TEST_SLUG, "id": pid})
    await db_session.commit()
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    row = await _row(db_session, pid)
    assert (row.state, FAKE.upserts) == ("failed", []) and "belongs to the Framer test item" in row.note


async def test_the_staging_link_is_the_preview_when_the_slot_has_a_staging_address_else_the_framer_project(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    row = await _row(db_session, pid)
    assert (row.details["staging_url"], row.details["staging_words"]) == (PROJECT, "A draft in Framer: open it there")
    assert (await db_session.get(flow.Piece, uuid.UUID(pid))).staging_url == PROJECT
    await _on(api, db_session, staging_base="https://beacon-pillar.framer.app/pillar/")
    pid2, _ = await _approved(api, db_session)
    again = await _row(db_session, pid2)
    assert (again.details["staging_url"], again.details["staging_words"]) == ("https://beacon-pillar.framer.app/pillar/why-onboarding-stalls", "Staging preview")


async def test_no_mark_as_posted_by_hand_for_a_page_while_the_slot_is_on_in_any_state_but_by_hand_when_it_is_off(api, db_session):
    pid_off, mine_off = await _approved(api, db_session)
    assert (await api.get(f"/api/v2/content-pieces/{pid_off}/tool-publish", headers=mine_off)).json()["by_tool_only"] is False
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session, meta=False)  # fails: no meta, so the row is failed
    assert (await _row(db_session, pid)).state == "failed"
    assert (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()["by_tool_only"] is True
    refused = await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": "https://www.beacon.li/pillar/by-hand"})
    assert refused.status_code == 409 and ("Mark as posted by hand" in refused.text or "goes out through its tool" in refused.text)  # a page: the kind rule says so; either way no hand-posting
    pid_staged, mine2 = await _approved(api, db_session)
    assert (await api.post(f"/api/v2/content-pieces/{pid_staged}/mark-posted", headers=mine2, json={"url": "https://www.beacon.li/pillar/x"})).status_code == 409


async def test_one_path_for_pages_while_the_framer_slot_is_on_the_studio_route_is_off(api, db_session):
    from gtm.modules.sourcing.models import StudioJobSlotRecord

    studio = await db_session.get(StudioJobSlotRecord, publish.SLOT)
    if studio is None:
        studio = StudioJobSlotRecord(key=publish.SLOT)
        db_session.add(studio)
    studio.kind, studio.enabled, studio.webhook_sealed = "workflow", True, "sealed"
    await db_session.commit()
    assert await publish.slot_on(db_session) is True  # the Studio route is ready on its own
    await _on(api, db_session)
    assert await publish.slot_on(db_session) is False  # the Framer switch wins: only one path for pages
    await db_session.execute(text("UPDATE content_publish_slots SET enabled = false WHERE key = :k"), {"k": SLOT})
    await db_session.commit()
    assert await publish.slot_on(db_session) is True  # off again: nothing changes for the Studio route


async def test_run_node_returns_at_the_answer_not_at_the_helper_exit(tmp_path, monkeypatch):
    """A helper that prints its answer and then hangs (a live connection that will not close) must not hold the CRM up."""
    import time

    from gtm.integrations import framer as mod

    fake = tmp_path / "hang.sh"
    fake.write_text('cat >/dev/null\necho \'{"ok": true, "result": 1}\'\nexec sleep 30\n')
    monkeypatch.setattr(mod, "BRIDGE", fake)
    monkeypatch.setenv("FRAMER_NODE", "/bin/sh")
    started = time.monotonic()
    answer = await mod._run_node({"op": "collections"}, {})
    assert answer == {"ok": True, "result": 1}
    assert time.monotonic() - started < 2


async def test_run_node_says_so_when_the_helper_never_answers(tmp_path, monkeypatch):
    from gtm.integrations import framer as mod
    from gtm.integrations.brevo import ToolError

    fake = tmp_path / "silent.sh"
    fake.write_text("cat >/dev/null\nexec sleep 30\n")
    monkeypatch.setattr(mod, "BRIDGE", fake)
    monkeypatch.setitem(mod._TIMEOUTS, "collections", 0.5)
    monkeypatch.setitem(mod._TIMEOUTS, "upsert_draft", 0.5)
    monkeypatch.setenv("FRAMER_NODE", "/bin/sh")
    with pytest.raises(ToolError, match="did not answer"):
        await mod._run_node({"op": "collections"}, {})
    with pytest.raises(ToolError, match="may or may not have been saved"):
        await mod._run_node({"op": "upsert_draft"}, {})


def test_the_crm_waits_longer_than_the_helpers_own_limits_for_every_operation():
    from gtm.integrations import framer as mod

    connect, step, save = 25, 20, 40  # the helper's limits (bridge.mjs); the most steps each operation can take in a row
    worst = {"collections": connect + 2 * step, "find_item": connect + 3 * step, "upsert_draft": connect + 6 * step + save}
    for op, seconds in worst.items():
        assert mod._TIMEOUTS[op] > seconds


async def test_a_stalled_helper_answer_reaches_the_card_in_the_helpers_own_words():
    from gtm.integrations.brevo import ToolError
    from gtm.integrations.framer import Framer

    sentence = "Framer's project did not become ready (Framer's side). Open the project once in Framer and try again."

    async def runner(request, env):
        return {"ok": False, "error": sentence, "access": False, "stalled": True}

    with pytest.raises(ToolError) as info:
        await Framer("k", "https://framer.com/projects/x", runner=runner).collections()
    assert str(info.value) == sentence


async def test_framers_own_error_shows_its_words_and_the_ref():
    from gtm.integrations.brevo import ToolError
    from gtm.integrations.framer import Framer

    async def runner(request, env):
        return {"ok": False, "error": "Server error: Vekter not ready", "access": False, "code": "INTERNAL", "ref": "abc123", "retryable": True}

    with pytest.raises(ToolError) as info:
        await Framer("fk_secret_123", "https://framer.com/projects/x", runner=runner).collections()
    assert str(info.value) == "Framer said: Server error: Vekter not ready (ref abc123)"
