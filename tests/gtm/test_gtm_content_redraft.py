"""Redraft this period: a second paid pipeline draft for a run already Drafted, replacing the draft in the SAME piece while it is still a draft; the old one stays in History. Refused (plain words,
nothing queued) while the piece is in review or approved, while a run is in flight, or without a theme; one press makes one paid run. Studio is never called: runs are queued and finished by hand."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content_sequences import agent, redraft, runner
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import BASE, MARKETING, _marketer, _on, _setup, _slots, _the_run

NOW = datetime(2026, 11, 18, 9)


def _out(body: str, title: str = "") -> str:
    return json.dumps({"status": "succeeded", "draft": {"title": title, "body": body}, "check": ["facts ok"]})  # the agent answer carries its Checker read: a pipeline draft cannot be sent for review before the Checker has read it


async def _drafted(api, db_session):
    """An approved sequence whose agent drafted this period: one piece, waiting on its approver (in review). Returns what the tests need."""
    sid, owner, mine, theirs, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Encore recap"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).status_code == 200
    first = (await db_session.scalars(select(StudioRunRecord))).one()
    await agent.finish(db_session, first, status="succeeded", output=_out("The first draft.", "Encore"), error=None, now=NOW)
    run = await _the_run(api, mine, sid)
    piece = await db_session.get(ContentPieceRecord, uuid.UUID(run["piece_id"]))
    return run, piece, mine, theirs, admin, sid


async def _studio_runs(db_session):
    return (await db_session.scalars(select(StudioRunRecord).order_by(StudioRunRecord.queued_at))).all()


async def _history(db_session, piece_id):
    return (await db_session.scalars(select(ContentPieceEventRecord.body).where(ContentPieceEventRecord.piece_id == piece_id))).all()


async def test_a_piece_in_review_is_never_redrafted_and_no_second_run_is_queued(api, db_session):
    run, piece, mine, _, admin, _ = await _drafted(api, db_session)
    assert piece.status == "draft"  # with its author first
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/submit", headers=mine)).json()["status"] == "in_review"
    refused = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert refused.status_code == 409 and "in review" in refused.text and "overwrite" in refused.text
    assert (await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=admin)).status_code == 409  # an admin neither
    assert len(await _studio_runs(db_session)) == 1


async def test_an_approved_piece_is_never_redrafted(api, db_session):
    run, piece, mine, theirs, _, _ = await _drafted(api, db_session)
    await api.post(f"/api/v2/content-pieces/{piece.id}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/approve", headers=theirs)).status_code == 200
    refused = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert refused.status_code == 409 and "approved" in refused.text
    assert [r.request["stage"] for r in await _studio_runs(db_session)] == ["draft", "package"]  # only the package call the approval made


async def test_one_press_makes_one_paid_run_and_the_new_draft_replaces_the_old_in_the_same_piece(api, db_session):
    run, piece, mine, _, _, sid = await _drafted(api, db_session)
    piece_id = piece.id  # read before the requests commit and expire the row
    piece.status = "draft"  # an author-first channel keeps the draft with its author
    await db_session.flush()

    started = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert started.status_code == 200 and started.json()["agent_state"] == "queued" and "second paid" in started.json()["agent_message"]
    again = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert again.status_code == 409 and "right now" in again.text
    runs = await _studio_runs(db_session)
    assert len(runs) == 2 and runs[1].request["redraft"] is True and runs[1].request["piece_id"] == str(piece_id)  # a second press queued nothing

    await agent.finish(db_session, runs[1], status="succeeded", output=_out("The second draft.", "Encore, again"), error=None, now=NOW.replace(hour=10))
    await agent.finish(db_session, runs[1], status="succeeded", output=_out("A third."), error=None, now=NOW.replace(hour=11))  # once only
    after = await _the_run(api, mine, sid)
    assert after["piece_id"] == run["piece_id"] and after["agent_state"] == "drafted" and "replaced the old one" in after["agent_message"]
    await db_session.refresh(piece)
    assert (piece.status, piece.title, piece.body) == ("draft", "Encore, again", "The second draft.")  # the same piece, still with its author
    history = await _history(db_session, piece_id)
    assert any(h.startswith(redraft.PREVIOUS) and "The first draft." in h for h in history)  # the old draft is kept
    assert not any("A third." in h for h in history)


async def test_a_redraft_that_arrives_after_the_piece_went_to_review_is_kept_in_history_not_applied(api, db_session):
    run, piece, mine, _, _, sid = await _drafted(api, db_session)
    piece.status = "draft"
    await db_session.flush()
    await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    second = (await _studio_runs(db_session))[1]
    piece.status = "in_review"  # the author sent it for review while the redraft was running
    await db_session.flush()
    await agent.finish(db_session, second, status="succeeded", output=_out("Too late."), error=None, now=NOW.replace(hour=10))
    await db_session.refresh(piece)
    assert piece.body == "The first draft." and piece.status == "in_review"
    assert any("not applied" in h and "Too late." in h for h in await _history(db_session, piece.id))
    assert (await _the_run(api, mine, sid))["agent_state"] == "drafted"


async def test_a_failed_redraft_leaves_the_first_draft_and_makes_no_task_for_a_person(api, db_session):
    run, piece, mine, _, admin, sid = await _drafted(api, db_session)
    piece.status = "draft"
    await db_session.flush()
    assert (await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=admin)).status_code == 200  # an admin may
    second = (await _studio_runs(db_session))[1]
    await agent.finish(db_session, second, status="failed", output=None, error="Studio timed out", now=NOW.replace(hour=10))
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "drafted" and "Studio timed out" in after["agent_message"] and "first draft is still here" in after["agent_message"]
    await db_session.refresh(piece)
    assert piece.body == "The first draft."
    items = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert not any("Draft the post" in t["title"] for t in items)


async def test_a_run_the_agent_has_not_drafted_yet_and_a_run_without_a_theme_are_refused(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    refused = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert refused.status_code == 409 and "no agent draft" in refused.text
    assert await _studio_runs(db_session) == []


@pytest.mark.parametrize("role", ["ae", "sdr", "partnerships", "viewer"])
async def test_other_workspaces_get_403_and_a_marketer_who_does_not_own_the_sequence_gets_403(api, db_session, role):
    run, piece, mine, _, _, _ = await _drafted(api, db_session)
    piece.status = "draft"
    await db_session.flush()
    outsider = await make_user(db_session, role=role)
    assert (await api.post(f"{BASE}/runs/{run['id']}/redraft", headers={**bearer(token_for(outsider, role)), **MARKETING})).status_code == 403
    _, stranger = await _marketer(db_session)  # marketing, but not its owner, creator or an admin
    assert (await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=stranger)).status_code == 403
    assert len(await _studio_runs(db_session)) == 1



async def test_a_piece_sent_back_for_changes_can_be_redrafted_and_the_new_draft_lands_with_the_piece_still_sent_back(api, db_session):
    run, piece, mine, _, _, sid = await _drafted(api, db_session)
    piece.status = "sent_back"  # what Send back in Review and send leaves
    await db_session.flush()
    started = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert started.status_code == 200 and started.json()["agent_state"] == "queued"
    second = (await _studio_runs(db_session))[1]
    await agent.finish(db_session, second, status="succeeded", output=_out("The second draft.", "Encore, again"), error=None, now=NOW.replace(hour=10))
    assert "replaced the old one" in (await _the_run(api, mine, sid))["agent_message"]  # the request commits what landed
    await db_session.refresh(piece)
    assert (piece.status, piece.title, piece.body) == ("sent_back", "Encore, again", "The second draft.")
    assert any(h.startswith(redraft.PREVIOUS) and "The first draft." in h for h in await _history(db_session, piece.id))


async def test_a_piece_in_review_still_says_in_review_and_a_sent_back_one_is_named_plainly(api, db_session):
    run, piece, mine, _, _, _ = await _drafted(api, db_session)
    assert redraft.WHERE["sent_back"] == "sent back for changes"
    piece.status = "in_review"
    await db_session.flush()
    refused = await api.post(f"{BASE}/runs/{run['id']}/redraft", headers=mine)
    assert refused.status_code == 409 and "in review" in refused.text
