"""Run-1 blockers on the new flow: the Pieces list shows every piece of a new-flow channel in any status (also one made by a slot run whose own channel text does not match); Publish lists every approved piece by destination
(Internal chat space for a share kit, Other for the rest); Mark as posted needs an address (a test address is fine), sets Posted, and posts nothing."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_agent_stub_slot_e2e import _ready

M = {workspace.HEADER: "marketing"}
URL = "/api/v2/content-publish"


async def _landed(db_session):
    _, _, run = await _ready(db_session, None)
    assert await agent.start_due(db_session, date(2026, 12, 8), datetime(2026, 12, 8, 9)) == 1
    await db_session.flush()
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    raghav = await make_user(db_session, role="admin")
    for cap in ("marketing_workspace", "marketing_admin"):
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:i, :c, true)"), {"i": raghav, "c": cap})
    await db_session.commit()
    return piece, {**bearer(token_for(raghav, "admin")), **M}


async def test_pieces_list_shows_a_slot_made_piece_in_any_status_even_when_its_channel_text_does_not_match(db_session, api):
    piece, h = await _landed(db_session)
    for status in ("draft", "in_review", "approved", "posted", "sent_back"):
        piece.status = status
        piece.channel = "Something typed differently"  # the run, not the text, ties it to the new-flow channel
        await db_session.commit()
        rows = (await api.get(f"{URL}/pieces", headers=h)).json()["rows"]
        assert [(r["piece_id"], r["status"]) for r in rows] == [(str(piece.id), status)], status
    assert (await api.get(f"{URL}/{piece.id}/page", headers=h)).json()["open"] is True


async def test_publish_lists_an_approved_share_kit_under_the_chat_space_and_other_pieces_under_other(db_session, api):
    piece, h = await _landed(db_session)
    piece.status, piece.kind, piece.channel = "approved", "share_kit", "Employee share kit"
    await db_session.commit()
    rows = (await api.get(URL, headers=h)).json()["rows"]
    assert [(r["destination"], r["state"], r["can_mark_posted"]) for r in rows] == [("chat", "ready", True)]
    assert "internal chat space" in rows[0]["note"]
    piece.kind, piece.channel = "post", "Blog articles"
    await db_session.commit()
    assert [r["destination"] for r in (await api.get(URL, headers=h)).json()["rows"]] == ["other"]
    assert (await api.get(f"{URL}?destination=chat", headers=h)).json() == {"rows": []}


async def test_mark_as_posted_needs_an_address_sets_posted_and_posts_nothing(db_session, api):
    piece, h = await _landed(db_session)
    piece.status, piece.kind = "approved", "share_kit"
    await db_session.commit()
    mark = f"{URL}/{piece.id}/mark-posted"
    assert (await api.post(mark, headers=h, json={"url": ""})).status_code == 422
    assert (await api.post(mark, headers=h, json={"url": "not an address"})).status_code == 422
    done = await api.post(mark, headers=h, json={"url": "https://chat.example.com/test-post"})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["posted_url"]) == ("posted", "https://chat.example.com/test-post")
    row = (await api.get(URL, headers=h)).json()["rows"][0]
    assert (row["state"], row["post_address"], row["can_mark_posted"]) == ("posted", "https://chat.example.com/test-post", False) and row["posted_at"]
    assert (await api.post(mark, headers=h, json={"url": "https://chat.example.com/again"})).status_code == 409  # only once


async def test_the_door_gives_the_runs_own_steps_and_they_do_not_change_when_the_template_does(db_session, api):
    piece, h = await _landed(db_session)
    door = f"{URL}/{piece.id}/page"
    first = (await api.get(door, headers=h)).json()["steps"]
    assert [s["kind"] for s in first] == ["theme_request", "agent", "review"] and first[0]["label"] == "Brief" and first[1]["label"] == "Draft" and first[1]["person"] == "Owner"
    await db_session.execute(text("UPDATE mp_channel SET setup = jsonb_set(setup, '{template,steps}', '[{\"kind\": \"agent\"}]'::jsonb) WHERE new_flow"))
    await db_session.commit()
    assert (await api.get(door, headers=h)).json()["steps"] == first  # the run's own copy: editing the template later changes nothing for this piece


async def test_a_test_titled_piece_of_a_new_flow_channel_is_shown_and_tagged_on_both_screens(db_session, api):
    piece, h = await _landed(db_session)
    piece.title, piece.status, piece.kind = "TEST share kit Dec 2", "approved", "share_kit"
    await db_session.commit()
    pieces = (await api.get(f"{URL}/pieces", headers=h)).json()["rows"]
    assert [(r["title"], r["is_test"]) for r in pieces] == [("TEST share kit Dec 2", True)]
    publish = (await api.get(URL, headers=h)).json()["rows"]
    assert [(r["title"], r["is_test"], r["destination"]) for r in publish] == [("TEST share kit Dec 2", True, "chat")]
    piece.title = "Share kit Dec 2"
    await db_session.commit()
    assert (await api.get(f"{URL}/pieces", headers=h)).json()["rows"][0]["is_test"] is False


def test_one_rule_a_title_containing_the_word_test_is_a_test_piece():
    from gtm.modules.content_publish.test_title import looks_like_test

    for title in ("TEST share kit Dec 2", "Dec 4 TEST employee share post: what we learned", "[TEST] kit", "a test post", "Test", "Employee-TEST-kit"):
        assert looks_like_test(title), title
    for title in ("Testing the waters", "Contest winners", "The latest launch", "Attestation", "Share kit Dec 2", "", None):
        assert not looks_like_test(title), title


async def test_the_test_tag_follows_that_rule_on_pieces_publish_and_the_piece_page(db_session, api):
    piece, h = await _landed(db_session)
    piece.title, piece.status, piece.kind = "Dec 4 TEST employee share post: what we learned", "approved", "share_kit"  # not a prefix
    await db_session.commit()
    assert [r["is_test"] for r in (await api.get(f"{URL}/pieces", headers=h)).json()["rows"]] == [True]
    assert [r["is_test"] for r in (await api.get(URL, headers=h)).json()["rows"]] == [True]
    assert (await api.get(f"{URL}/{piece.id}/page", headers=h)).json()["is_test"] is True
    piece.title = "Employee share post"
    await db_session.commit()
    assert (await api.get(f"{URL}/{piece.id}/page", headers=h)).json()["is_test"] is False
