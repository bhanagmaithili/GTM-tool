"""'Waiting for approval' on the Control panel is My day's definition: tasks parked at needs_approval plus Review & send pieces in review (and nothing else), under one label."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.myday.marketing_team import stale_approvals, team_load
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import URLS, _person, _plan
from tests.gtm.test_gtm_marketing_control_overdue import _row

OVERVIEW = URLS[0]


async def _with_approver(session, task_id, approver):
    await session.execute(text("UPDATE tasks SET approver_id = :a WHERE id = :t"), {"a": approver, "t": task_id})


async def test_the_panel_counts_what_my_day_counts_parked_tasks_and_pieces_in_review_not_completed_tasks_with_an_approver(api, db_session):
    _, headers = await _person(db_session, "ceo", name="Rakesh")
    owner, _ = await _person(db_session, "marketing", name="Harika")
    boss, _ = await _person(db_session, "marketing_head", name="Raghav")
    await _plan(db_session, owner)
    now = utc_now_naive()
    parked = await _row(db_session, owner, "Parked, filed", now + timedelta(days=3), status="needs_approval", program="be-found")
    parked_loose = await _row(db_session, owner, "Parked, no program", None, status="needs_approval")
    old_rule = await _row(db_session, owner, "Done, approver never approved", now - timedelta(days=1), status="completed", program="be-found")  # what the panel used to count
    for t in (parked, parked_loose, old_rule):
        await _with_approver(db_session, uuid.UUID(t), boss)
    review = ContentPieceRecord(kind="page", title="Pricing page", channel="Pillar pages (5)", program="A Be found", status="in_review", owner_id=boss, author_id=owner, approver_id=boss)
    draft = ContentPieceRecord(kind="page", title="Still a draft", channel="Pillar pages (5)", program="be-found", status="draft", owner_id=owner, author_id=owner)
    db_session.add_all([review, draft])
    await db_session.commit()

    panel = (await api.get(OVERVIEW + "?period=week", headers=headers)).json()["needs_approval"]
    assert {(r["title"], r["status_label"], r["motion_key"]) for r in panel} == {("Parked, filed", "Waiting for approval", "be-found"), ("Parked, no program", "Waiting for approval", None),
                                                                              ("Pricing page", "Waiting for approval", "be-found")}  # 'A Be found' is motion be-found; the done task and the draft are not waiting

    workspace.scope(db_session, workspace.MARKETING)
    try:
        everything = await stale_approvals(db_session, now + timedelta(days=3650))  # My day's own list, with no age limit
        on_people = sum(r.approvals_waiting for r in await team_load(db_session, now))
    finally:
        workspace.scope(db_session, workspace.SALES)
    assert len(panel) == len(everything) == on_people == 3
    assert {r["title"] for r in panel} == {a.title for a in everything}


async def test_the_friday_summary_lists_a_piece_in_review_as_waiting_too(api, db_session):
    _, headers = await _person(db_session, "ceo", name="Rakesh")
    owner, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, owner)
    db_session.add(ContentPieceRecord(kind="page", title="Pricing page", channel="Pillar pages (5)", program="A Be found", status="in_review", owner_id=owner, author_id=owner))
    await db_session.commit()
    summary = (await api.get(f"/api/v2/marketing/control/friday-summary?period=week", headers=headers))
    assert summary.status_code == 200, summary.text
    assert [w["title"] for m in summary.json()["motions"] if m["motion_key"] == "be-found" for w in m["waiting"]] == ["Pricing page"]
