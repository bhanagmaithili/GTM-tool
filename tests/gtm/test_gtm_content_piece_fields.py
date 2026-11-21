"""Phase 1 track E, slice E2: a piece's own call to action, byline and editor, the channel's required fields said in words, and the new-flow flag read from the piece's channel. Off for every channel until the cutover: a piece on any other channel reads and behaves exactly as before. Marketing only. Real Framer is never called."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.marketing_plan import seed
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_tool_publish_framer import FAKE, SETTINGS, SLOT, _framer, _marketer, _row  # noqa: F401  (the fake Framer and its autouse fixture)

PIECES = "/api/v2/content-pieces"
CHANNEL = "Pillar pages (5)"
LINK = "[our guide](/guides/onboarding)"
TWO_LINKS = f"## Why\n\nSee {LINK} and [pricing](https://www.beacon.li/pricing). Source [S:fact:1].\n"


async def _flow_on(db, **template):
    """Switch the Pillar pages channel onto the new flow and set its Content template (required fields, editor, internal links, Framer collection)."""
    await seed.apply(db, dry_run=False)
    setup = {"sections": {"Content template": template}}
    await db.execute(text("UPDATE mp_channel SET new_flow = true, setup = CAST(:s AS jsonb) WHERE name LIKE 'Pillar pages%'"), {"s": json.dumps(setup)})
    await db.commit()


async def _piece(api, db, body="", **extra):
    author, mine = await _marketer(db)
    approver, theirs = await _marketer(db)
    made = await api.post(PIECES, headers=mine, json={"title": "Why onboarding stalls", "kind": "page", "channel": CHANNEL, "body": body, "approver_id": str(approver), **extra})
    assert made.status_code in (200, 201), made.text
    return made.json(), mine, theirs, author


async def test_a_piece_on_an_ordinary_channel_reads_and_submits_as_before(api, db_session):
    piece, mine, _, _ = await _piece(api, db_session, body="Some words.")
    assert (piece["new_flow"], piece["rich_editor"], piece["required_missing"], piece["cta_text"], piece["cta_route"], piece["editor"]) == (False, True, [], None, None, None)
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200  # no required fields apply


async def test_the_channels_flag_makes_the_piece_new_flow_and_a_channel_off_stays_old(api, db_session):
    await _flow_on(db_session)
    piece, _, _, _ = await _piece(api, db_session, body="x")
    assert piece["new_flow"] is True
    other = (await api.post(PIECES, headers=(await _marketer(db_session))[1], json={"title": "Hi", "kind": "post", "channel": "LinkedIn company page", "body": "x"})).json()
    assert other["new_flow"] is False


async def test_required_fields_are_said_in_words_on_the_read_and_on_send_for_review(api, db_session):
    await _flow_on(db_session, required_fields=["Meta description", "Slug", "Call to action", "Sources"], internal_links="2")
    piece, mine, _, _ = await _piece(api, db_session, body="## Why\n\nJust words.\n")
    fields = {m["field"] for m in piece["required_missing"]}
    assert fields == {"meta_description", "slug", "cta", "sources", "internal_links"}
    sent = await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert sent.status_code == 422 and "meta description" in sent.text.lower() and "call to action" in sent.text.lower() and "2 of our own pages" in sent.text
    await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"body": TWO_LINKS, "cta_text": "Book a demo", "cta_route": "demo_request"})
    await db_session.execute(text("UPDATE content_pieces SET publish_meta_description = 'What stalls it.', publish_slug = 'why' WHERE id = :id"), {"id": piece["id"]})
    await db_session.commit()
    after = (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()
    assert after["required_missing"] == [] and after["cta_text"] == "Book a demo" and after["cta_route"] == "demo_request"
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200


async def test_cta_and_editor_save_clear_and_refuse_a_bad_editor(api, db_session):
    piece, mine, _, _ = await _piece(api, db_session)
    saved = await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"cta_text": " Book a demo ", "cta_route": "https://www.beacon.li/contact-us", "editor": "plain"})
    assert saved.status_code == 200 and (saved.json()["cta_text"], saved.json()["editor"]) == ("Book a demo", "plain")
    cleared = await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"cta_text": "", "cta_route": None, "editor": None})
    assert (cleared.json()["cta_text"], cleared.json()["cta_route"], cleared.json()["editor"]) == (None, None, None)
    assert (await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"editor": "markdown"})).status_code == 422


async def test_the_editor_is_the_pieces_choice_then_the_channels_setting_then_rich(api, db_session):
    await _flow_on(db_session, editor="plain")
    piece, mine, _, _ = await _piece(api, db_session)
    assert piece["rich_editor"] is False  # the channel says plain
    chosen = await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"editor": "rich"})
    assert chosen.json()["rich_editor"] is True  # the piece's own choice wins


async def test_framer_uses_the_pieces_own_call_to_action_and_falls_back_to_the_drafts(api, db_session):
    draft = json.dumps({"h1": "Why onboarding stalls", "answer_first": "It stalls on handovers.", "sections": [{"heading": "Why", "body": "Handovers."}], "cta": {"text": "Request a demo", "route": "demo_request"}})
    links = json.dumps({"demo_request": "https://www.beacon.li/contact-us", "guide": "https://www.beacon.li/guide"})
    _, head = await _marketer(db_session, "admin")
    assert (await api.put(f"{PIECES}/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": {**SETTINGS, "cta_links": links}})).status_code == 200
    plain, mine, theirs, _ = await _piece(api, db_session, body=draft)
    own, mine2, theirs2, _ = await _piece(api, db_session, body=draft, cta_text="Read the guide", cta_route="guide")
    for piece, who, approver in ((plain, mine, theirs), (own, mine2, theirs2)):
        await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'T | Beacon', publish_meta_description = 'D.', publish_slug = :s WHERE id = :id"), {"s": "p-" + piece["id"][:8], "id": piece["id"]})
        await db_session.commit()
        await api.post(f"{PIECES}/{piece['id']}/submit", headers=who)
        assert (await api.post(f"{PIECES}/{piece['id']}/approve", headers=approver)).status_code == 200
    by_id = {u["crm_id"]: u["fields"] for u in FAKE.upserts}
    assert 'href="https://www.beacon.li/contact-us">Request a demo</a>' in by_id[plain["id"]]["Body"]  # the draft's own call to action, as before (Framer gets HTML)
    assert 'href="https://www.beacon.li/guide">Read the guide</a>' in by_id[own["id"]]["Body"] and "Request a demo" not in by_id[own["id"]]["Body"]


async def test_framer_author_is_the_byline_when_set_else_the_author(api, db_session):
    _, head = await _marketer(db_session, "admin")
    await api.put(f"{PIECES}/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": SETTINGS})
    named = await make_user(db_session, role="marketing")
    await db_session.execute(text("UPDATE users SET name = 'Priya Founder' WHERE id = :id"), {"id": named})
    await db_session.commit()
    one, mine, theirs, _ = await _piece(api, db_session, body="# Why\n\nWords.\n", byline_id=str(named))
    two, mine2, theirs2, author2 = await _piece(api, db_session, body="# Why\n\nWords.\n")
    for piece, who, approver in ((one, mine, theirs), (two, mine2, theirs2)):
        await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'T | Beacon', publish_meta_description = 'D.', publish_slug = :s WHERE id = :id"), {"s": "b-" + piece["id"][:8], "id": piece["id"]})
        await db_session.commit()
        await api.post(f"{PIECES}/{piece['id']}/submit", headers=who)
        assert (await api.post(f"{PIECES}/{piece['id']}/approve", headers=approver)).status_code == 200
    by_id = {u["crm_id"]: u["fields"] for u in FAKE.upserts}
    assert by_id[one["id"]]["Author"] == "Priya Founder"
    assert by_id[two["id"]]["Author"] not in ("", "Priya Founder")


async def test_the_channels_framer_collection_is_a_fallback_and_the_slots_own_setting_wins(api, db_session):
    await _flow_on(db_session, framer_collection="Team pillar pages")
    _, head = await _marketer(db_session, "admin")
    FAKE.collection_list = [{"id": "col-team", "name": "Team pillar pages", "fields": FAKE.collection_list[0]["fields"]}, FAKE.collection_list[0]]
    await api.put(f"{PIECES}/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": {"live_page_base": SETTINGS["live_page_base"]}})  # no collection on the slot: the channel's name is used
    piece, mine, theirs, _ = await _piece(api, db_session, body="# Why\n\nWords.\n")
    await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'T | Beacon', publish_meta_description = 'D.', publish_slug = 'team-one' WHERE id = :id"), {"id": piece["id"]})
    await db_session.commit()
    await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert (await api.post(f"{PIECES}/{piece['id']}/approve", headers=theirs)).status_code == 200
    assert FAKE.upserts[-1]["collection"] == "col-team"


async def test_ae_sdr_partnerships_and_viewer_cannot_read_or_change_a_piece_in_any_workspace(api, db_session):
    piece, _, _, _ = await _piece(api, db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, {workspace.HEADER: "marketing"}, {workspace.HEADER: "partner"}):
            head = {**bearer(token_for(user, role)), **headers}
            assert (await api.get(f"{PIECES}/{piece['id']}", headers=head)).status_code == 403, (role, headers)
            assert (await api.patch(f"{PIECES}/{piece['id']}", headers=head, json={"cta_text": "x"})).status_code == 403, (role, headers)
