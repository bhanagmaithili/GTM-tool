"""The per-motion report and Friday summary, built from the plan's own rows and the Marketing tasks. Read-only: no email, no send."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import edit, items as items_mod, period as period_mod, trail, waiting as waiting_mod
from gtm.modules.marketing_plan.models import MotionRecord, ReportRecord
from gtm.modules.marketing_plan.report_schemas import Escalation, FridaySummary, MotionSummary, OwnerCounts, ReportChange, ReportConfig, ReportWaitingItem
from gtm.modules.marketing_plan.vocabulary import ESCALATE_AFTER_DAYS, REPORT_SECTIONS, VERDICT_LABELS
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive


async def _people(session: AsyncSession) -> dict[uuid.UUID, PersonRef]:
    return {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord))).all()}


async def config(session: AsyncSession, motion: MotionRecord) -> ReportConfig:
    row = await session.scalar(select(ReportRecord).where(ReportRecord.motion_id == motion.id))
    people = await _people(session)
    sections = list(row.sections) if row else list(REPORT_SECTIONS)
    ids = [uuid.UUID(i) for i in (row.recipients if row else [])]
    return ReportConfig(motion_key=motion.key, sections=sections, section_labels=REPORT_SECTIONS, recipients=[people[i] for i in ids if i in people],
                        updated_by=people.get(row.updated_by_id) if row and row.updated_by_id else None, updated_at=row.updated_at if row else None)


async def change(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, body: ReportChange) -> ReportConfig:
    sent = body.model_dump(exclude_unset=True)
    if "sections" in sent and any(s not in REPORT_SECTIONS for s in sent["sections"] or []):
        from gtm.platform.errors import Unprocessable

        raise Unprocessable("That isn't a part a report can hold.")
    await edit.require_users(session, *(sent.get("recipients") or []))
    row = await session.scalar(select(ReportRecord).where(ReportRecord.motion_id == motion.id))
    before = await config(session, motion)
    if row is None:
        row = ReportRecord(motion_id=motion.id, sections=list(REPORT_SECTIONS), recipients=[])
        session.add(row)
    if "sections" in sent:
        row.sections = list(dict.fromkeys(sent["sections"] or []))
    if "recipients" in sent:
        row.recipients = [str(i) for i in dict.fromkeys(sent["recipients"] or [])]
    row.updated_by_id, row.updated_at = actor_id, utc_now_naive()
    await session.flush()
    after = await config(session, motion)
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="motion", record_id=motion.id, action="edit",
                  diffs={"report_sections": (before.sections, after.sections), "report_recipients": ([r.name for r in before.recipients], [r.name for r in after.recipients])})
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"{motion.name}: changed what its report holds or who it is for.")
    return after


def _days(later: datetime, earlier: datetime | None) -> int:
    return max(0, (later - earlier).days) if earlier else 0


async def motion_summary(session: AsyncSession, motion: MotionRecord, everything: list[items_mod.Item], start: datetime, end: datetime, people: dict, sections: list[str]) -> MotionSummary:
    now = utc_now_naive()
    mine = [i for i in everything if i.program == (motion.program_value or motion.key)]
    by_owner: dict[uuid.UUID | None, list[int]] = {}
    for i in mine:
        if i.due_at is None or not (start <= i.due_at < end):
            continue
        row = by_owner.setdefault(i.owner_id, [0, 0, 0])
        row[0 if (i.completed or i.awaiting_approval) else 2 if i.overdue else 1] += 1
    owners = sorted((OwnerCounts(owner=people.get(o) if o else None, done=d, due=u, overdue=v) for o, (d, u, v) in by_owner.items()), key=lambda r: (-r.overdue, r.owner.name if r.owner else ""))
    waiting = [ReportWaitingItem(id=i.id, title=i.title, owner=people.get(i.owner_id) if i.owner_id else None, approver=people.get(i.approver_id) if i.approver_id else None,
                           waited_days=_days(now, i.updated_at)) for i in mine if i.awaiting_approval]
    waiting += [ReportWaitingItem(id=p.id, title=p.title, owner=people.get(p.author_id or p.owner_id) if (p.author_id or p.owner_id) else None, approver=people.get(p.approver_id) if p.approver_id else None,
                                  waited_days=_days(now, p.updated_at)) for p in await waiting_mod.of_motion(session, motion)]  # pieces in review wait too (My day's definition)
    late = [Escalation(id=i.id, title=i.title, owner=people.get(i.owner_id) if i.owner_id else None, days_overdue=_days(now, i.due_at)) for i in mine
            if i.overdue and i.due_at is not None and _days(now, i.due_at) > ESCALATE_AFTER_DAYS]
    return MotionSummary(
        motion_key=motion.key, motion_name=motion.name, verdict=motion.verdict, verdict_label=VERDICT_LABELS.get(motion.verdict or ""), verdict_reason=motion.verdict_reason,
        verdict_due=motion.verdict_set_at is None or now - motion.verdict_set_at > timedelta(days=7),
        owners=owners, waiting=sorted(waiting, key=lambda w: -w.waited_days), escalations=sorted(late, key=lambda e: -e.days_overdue), sections=sections)


async def summary(session: AsyncSession, period: str, motion_key: str | None = None) -> FridaySummary:
    start, end = period_mod.bounds(period, utc_now_naive().date())
    people = await _people(session)
    everything = await items_mod.read(session)
    query = select(MotionRecord).order_by(MotionRecord.sort_order)
    if motion_key:
        query = query.where(MotionRecord.key == motion_key)
    motions = (await session.scalars(query)).all()
    out = []
    for m in motions:
        cfg = await config(session, m)
        out.append(await motion_summary(session, m, everything, start, end, people, cfg.sections))
    return FridaySummary(period_label=period_mod.label(period, start, end), motions=out)
