"""How campaigns are going across many accounts, in SQL, for the list's filter, sort and counts (spec 37). It reads a run as pace.py does: everyone's open campaign, else their latest."""
from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, String, and_, case, column, distinct, func, not_, or_, select, table, true
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql.selectable import Subquery

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.outreach.linkedin_rules import WAITING_ACCEPT
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.rules import stopped_for_good
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.vocabulary import MANUAL_TASK, OPEN_ENROLLMENT, OPEN_RUN
from gtm.modules.timeline.pace import TASK_OVER

_tasks = table("tasks", column("enrollment_id", UUID(as_uuid=True)), column("step_id", UUID(as_uuid=True)), column("status", String), column("source", String))
_r, _e, _s, _p, _a = RunRecord, EnrollmentRecord, StepRecord, ProspectRecord, AccountRecord
# Someone who's to get no more outreach, or whose account is parked, isn't waiting on anyone, whatever their campaign still has open.
_stopped = or_(stopped_for_good(_p), func.lower(func.coalesce(_a.account_status, "")).in_(INACTIVE_STATUSES))
_on_its_task = and_(_tasks.c.enrollment_id == _r.enrollment_id, _tasks.c.step_id == _r.step_id, _tasks.c.source == "cadence")
_manual = _r.outcome == MANUAL_TASK
_done = or_(_r.status.in_(("sent", "done")), and_(_manual, _tasks.c.status == "completed"))
_to_do = or_(_r.status.in_(OPEN_RUN), and_(_manual, _tasks.c.status.not_in(TASK_OVER)))
# Set aside: skipped or cancelled, so it won't happen. A message waiting for an acceptance still may.
_where_it_stands = case((_done, "done"), (_to_do, "to_do"), (_r.outcome == WAITING_ACCEPT, "waiting_on_them"), else_="set_aside")


def _only_in(company_ids: Sequence[uuid.UUID] | None):
    """Enrollments of people on these accounts, so a page of 50 doesn't make the database work out every campaign there is. None: all of them."""
    return _e.contact_id.in_(select(_p.id).where(_p.company_id.in_(company_ids))) if company_ids is not None else true()


def _latest(company_ids: Sequence[uuid.UUID] | None = None) -> Subquery:
    running = _e.status.in_(OPEN_ENROLLMENT)
    return select(_e.id, _e.contact_id, _e.version_id, _e.status).where(_only_in(company_ids)).distinct(_e.contact_id).order_by(_e.contact_id, running.desc(), _e.enrolled_at.desc()).subquery("latest_campaign")


def _runs_by_campaign(cutoff: datetime, company_ids: Sequence[uuid.UUID] | None = None) -> Subquery:
    run = distinct(_r.id)
    return (
        select(
            _r.enrollment_id.label("enrollment_id"),
            func.count(run).filter(_where_it_stands == "done").label("done"),
            func.count(run).filter(_where_it_stands == "set_aside").label("set_aside"),
            func.count(run).filter(_where_it_stands == "to_do", _r.due_at < cutoff).label("late"),
        )
        .select_from(_r).outerjoin(_tasks, _on_its_task)
        .where(_r.enrollment_id.in_(select(_e.id).where(_only_in(company_ids))) if company_ids is not None else true())
        .group_by(_r.enrollment_id).subquery("campaign_runs")
    )  # fmt: skip


def account_rollup(cutoff: datetime, company_ids: Sequence[uuid.UUID] | None = None) -> Select:
    """One row per account with anyone in a campaign: company_id, total, done, late, status. What's ended only counts what happened, as the rest never will.
    Given company_ids, only those accounts are worked out (the same rows, far less to read)."""
    latest, runs = _latest(company_ids), _runs_by_campaign(cutoff, company_ids)
    steps = select(_s.version_id.label("version_id"), func.count().label("steps")).group_by(_s.version_id).subquery("version_steps")
    running = and_(latest.c.status.in_(OPEN_ENROLLMENT), not_(_stopped))
    done = func.coalesce(runs.c.done, 0)
    total = case((running, func.greatest(func.coalesce(steps.c.steps, 0) - func.coalesce(runs.c.set_aside, 0), done)), else_=done)
    # A paused campaign isn't late: someone chose to hold it.
    late = case((and_(latest.c.status == "active", not_(_stopped)), func.coalesce(runs.c.late, 0)), else_=0)
    grouped = (
        select(_p.company_id.label("company_id"), func.count().filter(running).label("running"), func.sum(total).label("total"), func.sum(done).label("done"), func.sum(late).label("late"))
        .select_from(latest.join(_p, _p.id == latest.c.contact_id).join(_a, _a.id == _p.company_id).outerjoin(runs, runs.c.enrollment_id == latest.c.id).outerjoin(steps, steps.c.version_id == latest.c.version_id))
        # Stopped before anything went, they were never really in it.
        .where(latest.c.status != "removed", or_(not_(_stopped), done > 0))
        .group_by(_p.company_id).subquery("account_campaigns")
    )  # fmt: skip
    status = case((grouped.c.late > 0, "late"), (grouped.c.running == 0, "finished"), (grouped.c.done == 0, "not_started"), else_="on_time")
    return select(grouped.c.company_id, grouped.c.total, grouped.c.done, grouped.c.late, status.label("status"))


def late_runs(cutoff: datetime, company_ids: Sequence[uuid.UUID] | None = None) -> Select:
    """Each step that's late: contact_id, company_id, kind, due_at. A run has one row, however many tasks it has."""
    latest = _latest(company_ids)
    return (
        select(latest.c.contact_id, _p.company_id, _r.kind, _r.due_at).distinct(_r.id)
        .select_from(latest.join(_r, _r.enrollment_id == latest.c.id).join(_p, _p.id == latest.c.contact_id).join(_a, _a.id == _p.company_id).outerjoin(_tasks, _on_its_task))
        .where(latest.c.status == "active", _to_do, _r.due_at < cutoff, not_(_stopped))
        .order_by(_r.id)
    )  # fmt: skip


def late_people(cutoff: datetime) -> Select:
    late = late_runs(cutoff).subquery()
    return select(late.c.contact_id)
