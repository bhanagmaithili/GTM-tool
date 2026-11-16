"""S3 Measure task: one task per posted piece when its day comes (default days per kind, or a sequence's Measure step), for the author, only while the runner is on, and it only makes its own row."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text

from gtm.modules.content_sequences import measure_tasks, runner
from gtm.modules.marketing_plan import unassigned
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from gtm.modules.tasks.repo import tasks
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_measure import BASE, _posted
from tests.gtm.test_gtm_content_sequences import BASE as SEQ_BASE
from tests.gtm.test_gtm_content_sequences import MARKETING, _marketer, _sequence


async def _measure_tasks(session):
    return (await session.execute(select(tasks.c.assigned_to_id, tasks.c.due_at, tasks.c.title, tasks.c.description, tasks.c.workspace).where(tasks.c.source == measure_tasks.TASK_SOURCE))).all()


async def _turn_runner_on(api, db_session):
    admin = await make_user(db_session, role="admin")
    assert (await api.put(f"{SEQ_BASE}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"runner_on": True})).status_code == 200


async def test_a_posted_piece_gets_one_measure_task_for_its_author_when_its_day_comes(api, db_session):
    pid, done, mine = await _posted(api, db_session)  # a post, posted by hand: no sequence
    posted_at = datetime.fromisoformat(done["posted_at"])
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=6)) == 0, "not due yet (7 days for a post)"
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=8)) == 1
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=9)) == 0, "once per piece"
    await db_session.commit()
    (row,) = await _measure_tasks(db_session)
    assert row.workspace == workspace.MARKETING and row.due_at == posted_at + timedelta(days=7)
    assert row.title.startswith("Measure: Encore launch post (posted ") and "No data yet" in row.description  # nothing uploaded: not zero
    author = (await api.get(f"{BASE}/{pid}", headers=mine)).json()["author"]["id"]
    assert str(row.assigned_to_id) == author


async def test_an_article_waits_fourteen_days(api, db_session):
    _, done, _ = await _posted(api, db_session, kind="article", url="https://beacon.li/blog/measure-2")
    posted_at = datetime.fromisoformat(done["posted_at"])
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=8)) == 0
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=15)) == 1


async def test_an_old_post_does_not_flood_people_when_the_runner_is_switched_on(api, db_session):
    _, done, _ = await _posted(api, db_session)
    assert await measure_tasks.make_measure_tasks(db_session, datetime.fromisoformat(done["posted_at"]) + timedelta(days=90)) == 0


async def test_the_runner_makes_it_only_while_on_and_a_sequence_measure_step_sets_its_own_days_and_person(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    measurer, _ = await _marketer(db_session)
    sid = (await _sequence(api, mine, approver))["id"]
    steps = [{"kind": "agent", "offset_days": 0}, {"kind": "publish", "offset_days": 1}, {"kind": "measure", "offset_days": 0, "user_id": str(measurer)}]
    assert (await api.put(f"{SEQ_BASE}/{sid}/steps", headers=mine, json=steps)).status_code == 200
    two = await api.put(f"{SEQ_BASE}/{sid}/steps", headers=mine, json=[*steps, {"kind": "measure"}])
    assert two.status_code == 422
    await api.post(f"{SEQ_BASE}/{sid}/submit", headers=mine)
    await api.post(f"{SEQ_BASE}/{sid}/approve", headers=theirs)
    await _turn_runner_on(api, db_session)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    piece = (await db_session.execute(text("SELECT id FROM content_pieces ORDER BY created_at DESC LIMIT 1"))).scalar()
    await db_session.execute(text("UPDATE content_pieces SET status='posted', posted_at=:t WHERE id=:id"), {"t": utc_now_naive() - timedelta(minutes=1), "id": piece})
    await db_session.commit()
    assert await _measure_tasks(db_session) == []
    await runner.sweep(db_session, date(2026, 11, 19))
    await runner.sweep(db_session, date(2026, 11, 20))
    (row,) = await _measure_tasks(db_session)
    assert row.assigned_to_id == measurer  # the step's person, due 0 days after posting


async def test_the_runner_off_makes_no_measure_task(api, db_session):
    _, done, _ = await _posted(api, db_session)
    await db_session.execute(text("UPDATE content_pieces SET posted_at = posted_at - interval '10 days'"))
    await db_session.commit()
    assert await runner.sweep(db_session, date(2026, 11, 20)) == 0
    assert await _measure_tasks(db_session) == []


async def _author_inactive(api, db_session, pid, mine):
    author = uuid.UUID((await api.get(f"{BASE}/{pid}", headers=mine)).json()["author"]["id"])
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": author})
    await db_session.commit()


async def test_with_no_active_owner_and_a_known_program_the_task_is_unassigned_and_on_the_needs_a_person_queue_and_nothing_else_is_written(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    db_session.add(MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1, program_value="be-found"))
    await db_session.execute(text("UPDATE content_pieces SET program='be-found', channel='LinkedIn' WHERE id=:i"), {"i": pid})
    await _author_inactive(api, db_session, pid, mine)
    before = [await db_session.scalar(select(func.count()).select_from(AssetMetric.__table__)), (await db_session.execute(text("SELECT status, posted_at FROM content_pieces WHERE id=:i"), {"i": pid})).one()]
    assert await measure_tasks.make_measure_tasks(db_session, datetime.fromisoformat(done["posted_at"]) + timedelta(days=8)) == 1
    await db_session.commit()
    (row,) = await _measure_tasks(db_session)
    assert row.assigned_to_id is None and "an admin hands this task to someone" in row.description
    (waiting,) = [r for r in await unassigned.queue(db_session) if r.title.startswith("Measure: ")]
    assert (waiting.motion_key, waiting.role, waiting.side) == ("be-found", "to_assign", "owner")
    after = [await db_session.scalar(select(func.count()).select_from(AssetMetric.__table__)), (await db_session.execute(text("SELECT status, posted_at FROM content_pieces WHERE id=:i"), {"i": pid})).one()]
    assert before == after


async def test_with_no_active_owner_and_no_known_program_the_task_goes_to_a_marketing_head_so_it_is_never_nobodys(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    await _author_inactive(api, db_session, pid, mine)
    assert await measure_tasks.make_measure_tasks(db_session, datetime.fromisoformat(done["posted_at"]) + timedelta(days=8)) == 1
    await db_session.commit()
    (row,) = await _measure_tasks(db_session)
    assert row.assigned_to_id is not None
    assert [r for r in await unassigned.queue(db_session) if r.title.startswith("Measure: ")] == []


async def test_a_measure_task_with_an_owner_is_not_on_the_needs_a_person_queue(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    db_session.add(MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1, program_value="be-found"))
    await db_session.execute(text("UPDATE content_pieces SET program='be-found' WHERE id=:i"), {"i": pid})
    await db_session.commit()
    assert await measure_tasks.make_measure_tasks(db_session, datetime.fromisoformat(done["posted_at"]) + timedelta(days=8)) == 1
    await db_session.commit()
    (row,) = await _measure_tasks(db_session)
    assert row.assigned_to_id is not None
    assert [r for r in await unassigned.queue(db_session) if r.title.startswith("Measure: ")] == []


async def test_nobody_outside_marketing_can_put_a_measure_step_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    sid = (await _sequence(api, mine, approver))["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.put(f"{SEQ_BASE}/{sid}/steps", headers=headers, json=[{"kind": "measure"}])).status_code == 403


async def test_an_admin_changes_the_days_per_kind_and_it_moves_new_tasks_only(api, db_session):
    _, mine = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    admin_h = {**bearer(token_for(admin, "admin")), **MARKETING}
    url = f"{SEQ_BASE}/measure-days"
    first = {k["kind"]: k for k in (await api.get(url, headers=mine)).json()["kinds"]}
    assert (first["post"]["days"], first["article"]["days"], first["article"]["changed"]) == (7, 14, False)
    assert (await api.put(url, headers=mine, json={"days": {"article": 10}})).status_code == 403  # admins only
    assert (await api.put(url, headers=admin_h, json={"days": {"article": 400}})).status_code == 422
    assert (await api.put(url, headers=admin_h, json={"days": {"video": 3}})).status_code == 422
    changed = {k["kind"]: k for k in (await api.put(url, headers=admin_h, json={"days": {"article": 10, "post": 0}})).json()["kinds"]}
    assert (changed["article"]["days"], changed["article"]["changed"], changed["post"]["days"]) == (10, True, 0)
    _, done, _ = await _posted(api, db_session, kind="article", url="https://beacon.li/blog/measure-3")
    posted_at = datetime.fromisoformat(done["posted_at"])
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=11)) == 1
    await db_session.commit()
    (row,) = await _measure_tasks(db_session)
    assert row.due_at == posted_at + timedelta(days=10)
    await api.put(url, headers=admin_h, json={"days": {"article": 14}})  # back to the built-in default: not stored as a change
    assert {k["kind"]: k["changed"] for k in (await api.get(url, headers=mine)).json()["kinds"]}["article"] is False
    await _posted(api, db_session, url="https://www.linkedin.com/posts/measure-off")
    assert await measure_tasks.make_measure_tasks(db_session, utc_now_naive() + timedelta(days=30)) == 0, "0 days turns the Measure task off for that kind"


async def test_nobody_outside_marketing_reads_or_sets_the_days_in_any_workspace(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.get(f"{SEQ_BASE}/measure-days", headers=headers)).status_code == 403
            assert (await api.put(f"{SEQ_BASE}/measure-days", headers=headers, json={"days": {"post": 1}})).status_code == 403
