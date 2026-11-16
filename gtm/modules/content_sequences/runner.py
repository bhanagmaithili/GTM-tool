"""The daily runner for approved content sequences: one run per sequence per period, its step tasks, and a manual content piece. OFF until an admin turns it on.

It only ever makes Marketing tasks and a draft content piece for people to work on. It never posts, publishes or sends anything, and it is safe to run twice: a run
is unique per (sequence, period) and each step's task is keyed on the run and the step.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content_sequences import service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

SETTING_KEY = "content_sequences_runner_on"
STEP_TITLES = {"theme_request": "Give the theme for", "agent": "Draft", "review": "Review", "approve": "Approve", "publish": "Publish and mark as posted:"}


async def runner_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(SETTING_KEY))


def step_title(seq: Sequence, kind: str, label: str | None, period: date) -> str:
    return f"{seq.name}: {label}"[:500] if label else f"{STEP_TITLES.get(kind, kind)} {seq.name} ({period.isoformat()})"[:500]


async def _make_run(session: AsyncSession, seq: Sequence, period: date, now: datetime) -> bool:
    """Make the run for this period; False when it already exists (the unique key makes a second sweep a no-op)."""
    steps = await service.steps_of(session, seq.id)
    run_id = uuid.uuid4()
    won = await session.execute(insert(Run).values(id=run_id, sequence_id=seq.id, period_start=period, created_at=now).on_conflict_do_nothing(constraint="uq_content_run_period").returning(Run.id))
    if won.scalar_one_or_none() is None:
        return False
    drafter = next((st.user_id for st in steps if st.kind == "agent" and st.user_id), None) or seq.owner_id
    piece_id = None
    if any(st.kind in ("review", "approve", "publish") for st in steps):
        piece_id = uuid.uuid4()
        session.add(ContentPieceRecord(id=piece_id, kind=seq.piece_kind, title=f"{seq.name} ({period.isoformat()})"[:300], channel=seq.channel, program=seq.program, body="", status="draft",
                                       author_id=drafter, owner_id=drafter, approver_id=seq.approver_id, created_by_id=seq.owner_id, created_at=now, updated_at=now))  # fmt: skip
        await session.flush()
        session.add(ContentPieceEventRecord(piece_id=piece_id, kind="created", by_id=None, body=f"Started by the sequence {seq.name}", created_at=now))
        await session.execute(Run.__table__.update().where(Run.id == run_id).values(piece_id=piece_id))
    for st in steps:
        if st.kind not in service.S1_KINDS:
            continue
        task_id = uuid.uuid4()
        await session.execute(tasks.insert().values(
            id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=step_title(seq, st.kind, st.label, period), status="open", priority="medium", source=service.TASK_SOURCE,
            system_key=service.task_key(run_id, st.id), due_at=datetime.combine(period, time()) + timedelta(days=st.offset_days),
            assigned_to_id=st.user_id or seq.owner_id, created_by_id=seq.owner_id, program=seq.program, channel=seq.channel, approver_id=seq.approver_id if st.kind == "approve" else None,
            created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip
    return True


async def sweep(session: AsyncSession, today: date) -> int:
    """Make the run for each approved sequence's latest started period. Returns how many runs were made; the caller's commit keeps them."""
    if not await runner_on(session):
        return 0
    now, made = utc_now_naive(), 0
    for seq in (await session.scalars(select(Sequence).where(Sequence.status == "approved"))).all():
        period = service.latest_period(seq, today)
        if period is None:
            continue
        made += await _make_run(session, seq, period, now)
    await session.commit()
    return made
