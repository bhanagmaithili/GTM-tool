"""Marketing My day read model (X-11): one row per item, the piece wins for review/approve/publish and staged pages, the task wins for events/measure/audit/leads,
open tasks are never closed or deleted, groups follow the person's time zone, undated items are listed last as 'no_date', a past-due task at needs_approval is overdue, counts equal the list, the Team data carries approvals waiting on a person and the stale approvals."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.events import checklist
from gtm.modules.myday import marketing_items as items
from gtm.modules.myday.marketing_keys import source_of
from gtm.modules.myday.marketing_team import stale_approvals
from gtm.platform import workspace
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, new_event

# Tuesday 17 Nov 2026, noon UTC (17:30 in India, 07:00 in New York); the week ends Sunday 22 Nov.
NOW_UTC = datetime(2026, 11, 17, 12, 0)


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


async def _task(session, owner, title, due, *, key=None, source="manual", status="open", entity="marketing", entity_id=None, payload=None, **cols):
    tid = uuid.uuid4()
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, system_key, due_at, assigned_to_id, created_by_id, action_payload, created_at, updated_at, workspace) "
        "VALUES (:id, :et, :eid, 'manual', :t, :s, 'medium', :src, :k, :due, :o, :o, CAST(:p AS jsonb), :n, :n, 'marketing')"),
        {"id": tid, "et": entity, "eid": entity_id or tid, "t": title, "s": status, "src": source, "k": key, "due": due, "o": owner, "p": __import__("json").dumps(payload or {}), "n": NOW_UTC})
    return tid


async def _piece(session, owner, title="A post", status="in_review", **cols):
    piece = Piece(id=uuid.uuid4(), kind="post", title=title, status=status, owner_id=owner, author_id=owner, approver_id=cols.pop("approver_id", None), created_at=NOW_UTC, updated_at=NOW_UTC, **cols)
    session.add(piece)
    await session.flush()
    return piece


async def _run_with_steps(session, owner, piece):
    seq = Sequence(id=uuid.uuid4(), name="Weekly post", start_date=date(2026, 11, 1), status="approved", owner_id=owner)
    session.add(seq)
    await session.flush()
    review, theme = Step(id=uuid.uuid4(), sequence_id=seq.id, position=1, kind="review"), Step(id=uuid.uuid4(), sequence_id=seq.id, position=0, kind="theme_request")
    session.add_all([review, theme])
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16), piece_id=piece.id)
    session.add(run)
    await session.flush()
    return f"content_run:{run.id}:{review.id}", f"content_run:{run.id}:{theme.id}"


def _rows(out):
    return {(i.source_kind, i.title): i for i in out}


async def test_review_task_and_its_piece_are_one_row_and_the_task_stays_open(db_session):
    me = await make_user(db_session, role="marketing")
    piece = await _piece(db_session, me, "Launch post")
    review_key, theme_key = await _run_with_steps(db_session, me, piece)
    review = await _task(db_session, me, "Review the post", NOW_UTC + timedelta(days=1), key=review_key, source="content_sequence")
    await _task(db_session, me, "Send the theme", NOW_UTC - timedelta(days=1), key=theme_key, source="content_sequence")
    out = await items.my_items(db_session, me, "UTC", NOW_UTC)
    assert [(i.source_kind, i.title, i.group) for i in out] == [("content_step", "Choose the theme: Send the theme", "overdue"), ("review_piece", "In review with the approver: Launch post", "this_week")]  # the theme task has no piece action
    row = out[1]
    assert (row.key, row.tag, row.open_as, row.task_id) == (f"piece:{piece.id}", "review", "piece", None) and row.due_on == date(2026, 11, 18)  # the hidden task lends its date
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :i"), {"i": review})).scalar_one() == "open"


async def test_a_piece_nobody_in_the_list_owns_leaves_the_task_visible(db_session):
    me, other = await make_user(db_session, role="marketing"), await make_user(db_session, role="marketing")
    piece = await _piece(db_session, other, "Theirs")
    review_key, _ = await _run_with_steps(db_session, other, piece)
    await _task(db_session, me, "Review it", NOW_UTC, key=review_key)
    assert [i.title for i in await items.my_items(db_session, me, "UTC", NOW_UTC)] == ["Review it"]


async def test_approver_sees_the_piece_waiting_for_approval(db_session):
    author, approver = await make_user(db_session, role="marketing"), await make_user(db_session, role="marketing_head")
    piece = await _piece(db_session, author, "Needs a yes", approver_id=approver)
    assert [i.title for i in await items.my_items(db_session, approver, "UTC", NOW_UTC)] == ["Approve: Needs a yes"]
    assert [i.source_id for i in await items.my_items(db_session, author, "UTC", NOW_UTC)] == [str(piece.id)]  # the one row, not two


async def test_staged_pages_are_one_row_for_the_website_owner_and_leave_when_live(db_session):
    if not hasattr(Piece, "publish_state"):
        pytest.skip("publish_state lands with claude/mkt-staged-card-v2")
    me, author = await make_user(db_session, role="marketing"), await make_user(db_session, role="marketing")
    one = await _piece(db_session, author, "Pricing page", status="approved", publish_state="staged")
    two = await _piece(db_session, author, "About page", status="approved", publish_state="edited")
    await _task(db_session, me, "Deploy in Framer: Pricing page", NOW_UTC, key=f"content_staged:{one.id}:k1", source="content_staged")

    async def owner(_session):
        return me

    out = await items.my_items(db_session, me, "UTC", NOW_UTC, website_owner=owner)
    assert [(i.title, i.tag, i.open_as, i.source_kind) for i in out] == [("Ready to go live in Framer (2 pages)", "review", "piece", "staged_page")]
    assert await items.my_items(db_session, author, "UTC", NOW_UTC, website_owner=owner) == []  # a holder is named: not the author
    one.publish_state = two.publish_state = "live"
    await db_session.flush()
    assert [i.title for i in await items.my_items(db_session, me, "UTC", NOW_UTC, website_owner=owner)] == ["Deploy in Framer: Pricing page"]  # the task is back in view, never deleted


async def test_the_task_wins_for_events_measure_audit_and_lead(db_session):
    me = await make_user(db_session, role="marketing")
    event = await new_event(db_session, me, name="London Summit")
    due = NOW_UTC + timedelta(hours=2)
    await _task(db_session, me, "London Summit: Book the booth", due, key="event_logistics:booth:" + str(uuid.uuid4()), source="events", entity="event", entity_id=event.id)
    await _task(db_session, me, "Measure the post", due, key=f"content_measure:{uuid.uuid4()}:default", source="content_measure")
    finding = uuid.uuid4()
    await _task(db_session, me, "Audit: slow page", due, source="audit_finding", payload={"finding_id": str(finding)})
    await _task(db_session, me, "Reply to newsletter", due, key="reply:abc", source="marketing_signal")
    await _task(db_session, me, "Plain task", due)
    got = {i.tag: i for i in await items.my_items(db_session, me, "UTC", NOW_UTC)}
    assert set(got) == {"london_event", "measure", "audit_finding", "lead", "task"}
    assert (got["london_event"].event_name, got["london_event"].open_as, got["london_event"].open_id, got["london_event"].title) == ("London Summit", "event", str(event.id), "Book the booth")
    assert (got["audit_finding"].open_as, got["audit_finding"].open_id) == ("finding", str(finding))
    assert all(i.task_id for i in got.values()) and all(i.group == "today" for i in got.values())


async def test_an_event_item_and_its_task_are_one_row_and_an_item_without_a_task_is_listed(db_session):
    me = await make_user(db_session, role="marketing")
    event = await new_event(db_session, me, name="Paris Expo")
    with_task = await checklist.add(db_session, event, stage="Confirmed", label="Artwork", group=None, required=False, owner_id=me, due_date=date(2026, 11, 17), now=NOW)
    lone = await checklist.add(db_session, event, stage="Confirmed", label="Lanyards", group=None, required=False, owner_id=me, due_date=date(2026, 11, 20), now=NOW)
    undated = await checklist.add(db_session, event, stage="Confirmed", label="Undated", group=None, required=False, owner_id=me, due_date=None, now=NOW)
    await _task(db_session, me, "Paris Expo: Artwork", NOW_UTC, key=checklist.task_key(with_task.id), source="events", entity="event", entity_id=event.id)
    out = await items.my_items(db_session, me, "UTC", NOW_UTC)
    assert [(i.title, i.key.split(":")[0], i.source_id) for i in out] == [("Artwork", "task", str(with_task.id)), ("Lanyards", "event_item", str(lone.id)), ("Undated", "event_item", str(undated.id))]
    assert out[-1].group == "no_date" and out[-1].due_on is None
    assert {i.tag for i in out} == {"london_event"} and {i.event_name for i in out} == {"Paris Expo"}
    assert len({(i.source_kind, i.source_id) for i in out}) == len(out)


async def test_groups_follow_the_persons_time_zone_and_undated_items_are_listed_last(db_session):
    me = await make_user(db_session, role="marketing")
    for title, due in (("Yesterday", NOW_UTC - timedelta(days=1)), ("Tonight", NOW_UTC + timedelta(hours=3)), ("Sunday", datetime(2026, 11, 22, 12)), ("Monday", datetime(2026, 11, 23, 12)), ("Nodate", None)):
        await _task(db_session, me, title, due)
    await _task(db_session, me, "Closed", NOW_UTC, status="completed")
    got = lambda out: {i.title: i.group for i in out}  # noqa: E731
    assert got(await items.my_items(db_session, me, "UTC", NOW_UTC)) == {"Yesterday": "overdue", "Tonight": "today", "Sunday": "this_week", "Monday": "later", "Nodate": "no_date"}
    assert [i.title for i in await items.my_items(db_session, me, "UTC", NOW_UTC)][-1] == "Nodate"  # the No date group is last
    # 20:00 UTC is already Wednesday 18 Nov 09:00 in Auckland (NZDT): Tuesday 15:00 UTC is 04:00 Wednesday (today), Sunday 12:00 UTC is Monday 01:00 (next week).
    auckland = got(await items.my_items(db_session, me, "Pacific/Auckland", datetime(2026, 11, 17, 20, 0)))
    assert auckland == {"Yesterday": "overdue", "Tonight": "today", "Sunday": "later", "Monday": "later", "Nodate": "no_date"}
    assert (await items.done_items(db_session, me, "UTC", NOW_UTC))[0].title == "Closed"


async def test_team_load_counts_all_open_overdue_with_no_program_filter(db_session):
    a, b = await make_user(db_session, role="marketing", name="Asha"), await make_user(db_session, role="marketing", name="Bo")
    await _task(db_session, a, "Old", NOW_UTC - timedelta(days=90))  # no program, long past: still counted
    await _task(db_session, a, "Soon", NOW_UTC + timedelta(days=1))
    await _task(db_session, a, "Undated", None)
    await _task(db_session, b, "Parked", NOW_UTC, status="needs_approval")
    rows = {r.name: r for r in await items.team_load(db_session, NOW_UTC)}
    assert (rows["Asha"].open, rows["Asha"].overdue, rows["Asha"].waiting_approval) == (3, 1, 0)
    assert (rows["Bo"].open, rows["Bo"].overdue, rows["Bo"].waiting_approval) == (0, 0, 1)


async def test_an_event_task_with_no_due_date_does_not_disappear_and_a_past_due_task_at_needs_approval_is_overdue(db_session):
    me = await make_user(db_session, role="marketing")
    event = await new_event(db_session, me, name="Berlin Day")
    await _task(db_session, me, "Berlin Day: Badges", None, key="event_item:" + str(uuid.uuid4()), source="events", entity="event", entity_id=event.id)
    await _task(db_session, me, "Parked and late", NOW_UTC - timedelta(days=2), status="needs_approval")
    await _task(db_session, me, "Parked, next week", NOW_UTC + timedelta(days=9), status="needs_approval")
    got = {i.title: i for i in await items.my_items(db_session, me, "UTC", NOW_UTC)}
    assert got["Badges"].group == "no_date" and got["Badges"].tag == "london_event"
    assert got["Parked and late"].group == "overdue" and got["Parked and late"].status == "needs_approval"
    assert got["Parked, next week"].group == "later"


async def test_team_load_counts_approvals_waiting_on_a_person_and_stale_approvals_list_the_old_ones(db_session):
    asha, boss = await make_user(db_session, role="marketing", name="Asha"), await make_user(db_session, role="marketing_head", name="Raghav")
    old = NOW_UTC - timedelta(days=3)
    piece = await _piece(db_session, asha, "Old post", approver_id=boss)
    piece.updated_at = old
    fresh = await _piece(db_session, asha, "Fresh post", approver_id=boss)
    parked = await _task(db_session, asha, "Parked brief", None, status="needs_approval")
    await db_session.execute(text("UPDATE tasks SET approver_id = :b, updated_at = :u WHERE id = :t"), {"b": boss, "u": old, "t": parked})
    rows = {r.name: r for r in await items.team_load(db_session, NOW_UTC)}
    assert rows["Raghav"].approvals_waiting == 3 and rows["Asha"].approvals_waiting == 0
    assert rows["Asha"].waiting_approval == 1  # the person's OWN task at needs_approval stays its own column
    stale = await stale_approvals(db_session, NOW_UTC)
    assert {(a.title, a.owner_name, a.approver_name, a.open_as) for a in stale} == {("Old post", "Asha", "Raghav", "piece"), ("Parked brief", "Asha", "Raghav", "task")}
    assert str(fresh.id) not in {a.open_id for a in stale} and all(a.waiting_since < NOW_UTC - timedelta(days=2) for a in stale)


def test_source_is_read_from_the_system_key_like_the_migration_backfill():
    class Row:
        id, source, entity_type, action_payload, source_kind, source_id = uuid.uuid4(), "manual", "marketing", None, None, None
        system_key = "content_staged:P1:k"

    assert source_of(Row) == ("staged_page", "P1")
    Row.system_key = "event_item:I1"
    assert source_of(Row) == ("event_item", "I1")
    Row.system_key, Row.source_kind, Row.source_id = None, "review_piece", "P9"
    assert source_of(Row) == ("review_piece", "P9")
    Row.source_kind = Row.source_id = None
    assert source_of(Row) == ("task", str(Row.id))


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # these tests predate the new-flow-only My day (P1)
