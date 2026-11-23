"""Acceptance across the whole Marketing My day + Review & send fix stack (branches A4, 0, B, A, C): one scenario per promise, through the real endpoints."""
from __future__ import annotations

import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select, text

from gtm.modules.content import bell, queues
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord, ContentStepRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.myday import marketing_items as items
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_theme_block import BASE, _waiting
from tests.gtm.test_gtm_marketing_my_day_fixes import NOW, _person, _task

PIECES, DAY = "/api/v2/content-pieces", "/api/v2/marketing/my-day"
NOT_MARKETING = ("ae", "sdr", "partner_manager")


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


async def _piece(session, owner, title, status="in_review", approver=None):
    piece = Piece(id=uuid.uuid4(), kind="post", title=title, body="Text", status=status, owner_id=owner, author_id=owner, approver_id=approver, created_at=NOW, updated_at=NOW)
    session.add(piece)
    await session.flush()
    return piece


async def _make(api, headers, approver, **extra):
    made = await api.post(PIECES, headers=headers, json={"title": "Encore launch post", "kind": "post", "body": "We are at **Encore**.", "approver_id": str(approver), "channel": "LinkedIn company page", **extra})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _pillar_pair(db_session, harika, vinay, *, title="Pillar page", status="approved"):
    """Harika owns the piece, Vinay's make-live step publishes it (the Sanity case)."""
    piece = await _piece(db_session, harika, title, status=status)
    seq = ContentSequenceRecord(name="Pillar pages", channel="Pillar pages", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=harika)
    db_session.add(seq)
    await db_session.flush()
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=1, kind="publish", user_id=vinay), ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=piece.id)])
    await db_session.flush()
    return piece


async def test_raghav_tile_four_equals_to_approve_rows_equals_review_load_waiting_for_you(api, db_session):
    raghav, headers = await _person(db_session, "marketing_head", "Raghav")
    harika, _ = await _person(db_session, name="Harika")
    for title in ("One", "Two", "Three"):
        await _piece(db_session, harika, title, approver=raghav)
    await _piece(db_session, harika, "[TEST] hidden", approver=raghav)
    tile = (await api.get(f"{DAY}?tz=UTC", headers=headers)).json()["counts"]["to_approve"]
    rows = (await api.get(PIECES, headers=headers, params={"scope": "approving"})).json()
    counts = (await api.get(f"{PIECES}/counts", headers=headers)).json()
    load = (await api.get("/api/v2/content-sequences/review-load", headers=headers)).json()
    assert tile == len(rows) == counts["approving"] == await queues.to_approve_count(db_session, raghav) == 3
    assert tile == sum(r["in_review_mine"] for r in load["rows"])


async def test_harikas_sequences_take_action_opens_the_theme_block_and_the_paid_run_needs_the_confirm(api, db_session):
    sid, mine, _, _, run, task_id, ideas = await _waiting(api, db_session)
    action = next(r for r in (await api.get(f"{BASE}/rows", headers=mine)).json()["rows"] if r["id"] == sid)["action"]
    assert action["target"] == "task" and action["task_id"] == str(task_id)
    view = (await api.get(f"{BASE}/theme-tasks/{action['task_id']}", headers=mine)).json()
    assert view["applies"] and view["ideas"] and view["channel_name"] == "LinkedIn company page"
    refused = await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json={"backlog_item_id": str(ideas[0].id)})
    assert refused.status_code == 422 and "paid Studio run" in refused.text
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # nothing queued, nothing paid, until she confirms


async def test_a_decision_task_without_a_payload_warns_instead_of_hiding_the_block(api, db_session):
    me, headers = await _person(db_session)
    tid = await _task(db_session, me, "Decide HighRadius naming", NOW)
    view = (await api.get(f"{DAY}/tasks/{tid}/decision", headers=headers)).json()
    assert view["is_decision"] is True and view["options"] == [] and view["decided"] is None


async def test_every_review_and_send_tab_count_equals_its_rows_for_harika_vinay_and_raghav(api, db_session):
    harika, hh = await _person(db_session, name="Harika")
    vinay, vh = await _person(db_session, name="Vinay")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    await _pillar_pair(db_session, harika, vinay)
    await _piece(db_session, vinay, "Review sites", status="approved")
    await _piece(db_session, harika, "In review", approver=raghav)
    await _piece(db_session, harika, "Draft", status="draft")
    await _piece(db_session, harika, "[TEST] never", approver=raghav)
    keys = {"mine": "waiting_on_me", "approving": "approving", "ready": "ready_to_make_live", "authored": "my_drafts", "all": "all"}
    for headers in (hh, vh, rh):
        counts = (await api.get(f"{PIECES}/counts", headers=headers)).json()
        for scope, key in keys.items():
            rows = (await api.get(PIECES, headers=headers, params={"scope": scope})).json()
            assert counts[key] == len(rows), (scope, key)
            assert all("[TEST]" not in r["title"] for r in rows)


async def test_vinays_ready_to_make_live_is_two_and_harikas_is_zero_for_the_pillar_pair(api, db_session):
    harika, hh = await _person(db_session, name="Harika")
    vinay, vh = await _person(db_session, name="Vinay")
    await _pillar_pair(db_session, harika, vinay)
    await _piece(db_session, vinay, "Review sites", status="approved")
    assert (await api.get(f"{PIECES}/counts", headers=vh)).json()["ready_to_make_live"] == 2
    assert {r["title"] for r in (await api.get(PIECES, headers=vh, params={"scope": "ready"})).json()} == {"Review sites", "Pillar page"}
    assert (await api.get(f"{PIECES}/counts", headers=hh)).json()["ready_to_make_live"] == 0
    assert (await api.get(PIECES, headers=hh, params={"scope": "ready"})).json() == []
    mine = [i["title"] for i in (await api.get(f"{DAY}?tz=UTC", headers=hh)).json()["items"]]  # My day follows the same publisher: Vinay gets the Make live rows, Harika none
    his = [i["title"] for i in (await api.get(f"{DAY}?tz=UTC", headers=vh)).json()["items"]]
    assert "Make live: Pillar page" in his and "Make live: Review sites" in his and not [t for t in mine if t.startswith("Make live")]


async def test_an_empty_draft_cannot_be_sent_for_review(api, db_session):
    harika, hh = await _person(db_session, name="Harika")
    raghav, _ = await _person(db_session, "marketing_head", "Raghav")
    empty = await _make(api, hh, raghav, body="  ")
    refused = await api.post(f"{PIECES}/{empty}/submit", headers=hh)
    assert refused.status_code == 422 and "No draft yet" in refused.text


async def _failed_checker_in_review(api, db_session):
    harika, hh = await _person(db_session, name="Harika")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    pid = await _make(api, hh, raghav)
    await api.post(f"{PIECES}/{pid}/submit", headers=hh)
    piece = await db_session.get(Piece, uuid.UUID(pid))
    piece.check_verdict, piece.check_issues = "fail", [{"rule": "C7", "excerpt": "", "severity": "high", "fix": "Cut the claim"}]
    await db_session.flush()
    return pid, hh, rh


async def test_approving_a_failed_checker_piece_needs_a_reason(api, db_session):
    pid, _, rh = await _failed_checker_in_review(api, db_session)
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=rh)).status_code == 422
    done = await api.post(f"{PIECES}/{pid}/approve", headers=rh, json={"reason": "In the contract"})
    assert done.status_code == 200 and done.json()["accepted_fail"]["reason"] == "In the contract"


async def test_approve_by_link_also_needs_the_reason_and_the_refusal_does_not_use_the_link_up(api, db_session):
    admin = await make_user(db_session, role="admin")
    await api.put(f"{PIECES}/settings", headers={**bearer(token_for(admin, "admin")), workspace.HEADER: "marketing"}, json={"email_link_approval": True})
    pid, hh, rh = await _failed_checker_in_review(api, db_session)
    token = (await api.post(f"{PIECES}/{pid}/approval-link", headers=hh)).json()["url"].split("approve=")[1]
    by = f"{PIECES}/approve-by-link"
    refused = await api.post(by, headers=rh, json={"token": token})
    assert refused.status_code == 422 and "Why accept the fail" in refused.text
    assert (await api.post(by, headers=rh, json={"token": token, "reason": " "})).status_code == 422
    done = await api.post(by, headers=rh, json={"token": token, "reason": "Customer signed it off"})  # the link is still good
    assert done.status_code == 200 and done.json()["status"] == "approved" and done.json()["accepted_fail"]["reason"] == "Customer signed it off"


async def test_a_newsletter_posted_without_a_url_or_a_choice_is_refused_and_no_link_starts_no_measure(api, db_session):
    harika, hh = await _person(db_session, name="Harika")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    pid = await _make(api, hh, raghav, kind="newsletter", title="November newsletter", channel="Newsletter")
    await api.post(f"{PIECES}/{pid}/submit", headers=hh)
    await api.post(f"{PIECES}/{pid}/approve", headers=rh)
    url = f"{PIECES}/{pid}/mark-posted"
    assert (await api.post(url, headers=hh, json={})).status_code == 422
    done = (await api.post(url, headers=hh, json={"how": "no_link"})).json()
    assert (done["status"], done["posted_url"], done["posted_at"], done["posted_how"]) == ("posted", None, None, "no_link")  # the measure counts from posted_at: nothing starts


async def test_test_titled_pieces_and_tasks_appear_nowhere(api, db_session):
    me, headers = await _person(db_session, name="Harika")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    for title in ("[TEST] task", "TEST-VERIFY check"):
        await _task(db_session, me, title, NOW)
    await _piece(db_session, me, "[TEST] piece", approver=raghav)
    await _piece(db_session, me, "TEST draft", status="draft")
    shown = [i["title"] for i in (await api.get(f"{DAY}?tz=UTC", headers=headers)).json()["items"]]
    assert not [t for t in shown if "TEST" in t]
    assert (await api.get(f"{DAY}?tz=UTC", headers=rh)).json()["counts"]["to_approve"] == 0
    assert (await api.get(f"{PIECES}/counts", headers=rh)).json()["all"] == 0
    assert (await api.get(f"{PIECES}/counts", headers=headers)).json()["all"] == 0


async def test_the_four_bell_kinds_reach_the_right_marketing_person_and_nobody_in_sales_or_partners(api, db_session):
    harika, hh = await _person(db_session, name="Harika")
    vinay, vh = await _person(db_session, name="Vinay")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    sales = {role: await make_user(db_session, role=role) for role in NOT_MARKETING}
    pid = await _make(api, hh, raghav)
    await api.post(f"{PIECES}/{pid}/submit", headers=hh)
    await api.post(f"{PIECES}/{pid}/send-back", headers=rh, json={"body": "Fix the date."})
    await api.post(f"{PIECES}/{pid}/submit", headers=hh)
    piece = await _pillar_pair(db_session, harika, vinay, title="Pillar", status="in_review")
    piece.approver_id = raghav
    await db_session.flush()
    await api.post(f"{PIECES}/{piece.id}/approve", headers=rh)
    task = await _task(db_session, harika, "Give the theme", NOW)
    await bell.notify_theme_needed(db_session, type("T", (), {"id": task, "assigned_to_id": harika, "channel": "Newsletter"})())

    async def kinds(user):
        return sorted((await db_session.execute(text("SELECT type FROM notifications WHERE user_id=:u AND dismissed_at IS NULL"), {"u": user})).scalars().all())

    assert await kinds(raghav) == ["piece_to_review"]  # the first piece waits on him again; the Pillar one was approved
    assert await kinds(vinay) == ["piece_approved_make_live"]  # the publisher, not the owner
    assert await kinds(harika) == ["theme_needed"]
    for user in sales.values():
        assert await kinds(user) == []


async def test_sales_and_partners_see_the_same_counts_after_marketing_activity(api, db_session):
    people = {role: await make_user(db_session, role=role) for role in NOT_MARKETING}
    heads = {role: bearer(token_for(user, role)) for role, user in people.items()}

    async def snapshot():
        return {role: [(await api.get(path, headers=h)).json() for path in ("/api/v2/outreach/review/count", "/api/v2/inbox/counts", "/api/v2/my-day?tz=UTC")] for role, h in heads.items()}

    before = await snapshot()
    harika, hh = await _person(db_session, name="Harika")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    pid = await _make(api, hh, raghav)
    await api.post(f"{PIECES}/{pid}/submit", headers=hh)
    await api.post(f"{PIECES}/{pid}/approve", headers=rh)
    await _task(db_session, harika, "Marketing task", datetime(2026, 11, 18))
    assert await snapshot() == before


async def test_an_author_first_agent_draft_reads_edit_the_draft_with_our_reason_and_counts_only_where_a_draft_counts(api, db_session):
    """Author-first (train 492) x this stack: the agent's draft is a status-draft piece with its author, so it is Waiting on me and in My drafts, and never in To approve (tile 4) or Ready to make live."""
    harika, hh = await _person(db_session, name="Harika")
    raghav, rh = await _person(db_session, "marketing_head", "Raghav")
    agent = await _piece(db_session, harika, "Encore recap", status="draft")
    db_session.add(PieceEvent(piece_id=agent.id, kind="comment", by_id=None, body="Drafted by the agent for Encore.", created_at=NOW))
    own = await _piece(db_session, harika, "Own draft", status="draft")  # a draft the author wrote: no agent event
    handoff = await _piece(db_session, harika, "Hand-off", approver=harika)  # the piece is with its approver (owner = approver while in review)
    await db_session.flush()
    rows = {i.source_id: i for i in await items.my_items(db_session, harika, "UTC", NOW)}
    a = rows[str(agent.id)]
    assert a.title == "Read and edit the agent's draft: Encore recap" and a.link == f"/marketing/pieces?tab=review&piece={agent.id}"
    assert a.reason.startswith("Post · Draft") and "waiting since" in a.reason  # our reason line sits under author-first's title
    assert rows[str(own.id)].title == "Finish the draft: Own draft" and rows[str(own.id)].link.startswith("/marketing/pieces?tab=review")
    assert rows[str(handoff.id)].title == "Approve: Hand-off" and rows[str(handoff.id)].link.startswith("/marketing/pieces?tab=review")
    counts = (await api.get(f"{PIECES}/counts", headers=hh)).json()
    assert (counts["waiting_on_me"], counts["my_drafts"], counts["ready_to_make_live"]) == (3, 2, 0)
    assert counts["approving"] == 1  # only the hand-off; neither draft is a To approve row
    assert (await api.get(f"{DAY}?tz=UTC", headers=hh)).json()["counts"]["to_approve"] == counts["approving"]
    for scope, want in (("mine", {"Encore recap", "Own draft", "Hand-off"}), ("authored", {"Encore recap", "Own draft"}), ("approving", {"Hand-off"}), ("ready", set())):
        assert {r["title"] for r in (await api.get(PIECES, headers=hh, params={"scope": scope})).json()} == want, scope
    assert (await api.get(f"{PIECES}/counts", headers=rh)).json()["approving"] == 0


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # these tests predate the new-flow-only My day (P1)
