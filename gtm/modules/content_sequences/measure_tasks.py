"""S3 Measure, the task: a few days after a piece is posted, one Marketing task asks its person to look at the numbers and write what was learned.

Runs inside the daily content runner (OFF until an admin turns the runner on; nothing new to switch on). It only ever makes its own task rows. It never posts, sends, starts a Studio run,
changes a switch, writes a metric or touches a piece. One task per piece and step: the key makes a second sweep a no-op.

When it is due: the piece's posted_at plus the days of its sequence's Measure step (0 allowed), else the default for its kind (admin-editable, 0 = off). The task goes to the step's person,
else the piece's author, else the asset's owner, else the sequence owner: the first who is an active Marketing user. If nobody is, it must still show somewhere: when its program is one the Marketing plan knows, it stays unassigned with owner role "To assign"
in its payload, which is what the Control panel's "Needs a person" queue reads; when it is not, it goes to the first active Marketing head (else admin), so it is always on someone's list.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import measure
from gtm.modules.content_sequences.run_seq import seq_of
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.identity import ADMIN_ROLES, UserRecord

TASK_SOURCE = "content_measure"
DAYS_KEY = "content_measure_days"  # in the Marketing settings blob: {kind: days}, only the kinds an admin changed
DEFAULT_DAYS = {"post": 7, "founder_post": 7, "newsletter": 7, "article": 14, "page": 14, "comparison_page": 14, "case_study": 14, "listing": 14}
LOOKBACK = timedelta(days=30)  # a task is only made while it is at most this overdue: switching the runner on never floods people with old posts


async def kind_days(session: AsyncSession) -> dict[str, int]:
    """Days after posting per kind: the built-in defaults, with whatever an admin changed. 0 means no Measure task for that kind."""
    stored = ((await load_settings(session)).event_sweeps or {}).get(DAYS_KEY) or {}
    return {kind: int(stored[kind]) if kind in stored else days for kind, days in DEFAULT_DAYS.items()}


def task_key(piece_id: uuid.UUID, step_id: uuid.UUID | None) -> str:
    return f"content_measure:{piece_id}:{step_id or 'default'}"


async def _marketer(session: AsyncSession, user_id: uuid.UUID | None) -> uuid.UUID | None:
    if user_id is None:
        return None
    user = await session.get(UserRecord, user_id)
    return user.id if user is not None and user.is_active and (user.role in workspace.MARKETING_ROLES or user.role in ADMIN_ROLES) else None


async def _admin_fallback(session: AsyncSession) -> uuid.UUID | None:
    """The first active Marketing head, else the first active admin: generic, no name rule."""
    for roles in (("marketing_head",), tuple(ADMIN_ROLES)):
        found = await session.scalar(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.role.in_(roles)).order_by(UserRecord.id).limit(1))
        if found:
            return found
    return None


async def _on_plan_queue(session: AsyncSession, program: str | None) -> bool:
    """True when the Control panel's "Needs a person" queue would list a task of this program (it reads tasks whose program matches a motion)."""
    if not program:
        return False
    return await session.scalar(select(MotionRecord.id).where((MotionRecord.program_value == program) | (MotionRecord.key == program)).limit(1)) is not None


def _card_text(piece: Piece, card: measure.MeasureCard) -> str:
    lines = [f"Look at how \"{piece.title}\" did and write one line on what we learned.", ""]
    if card.state != "ready":
        lines.append(card.message or "No numbers yet.")
    else:
        lines += [f"{m.label}: {m.value.normalize():f}" if m.value is not None else f"{m.label}: {m.note}" for m in card.metrics]
        lines += ["", "Site totals, for context:"] + [f"{s.label}: {s.value.normalize():f}" if s.value is not None else f"{s.label}: {s.note}" for s in card.site]
    lines += ["", "This is a snapshot from when the task was made; the Measure card on the piece (Review and send) shows the latest."]
    return "\n".join(lines)[:4900]


async def _step_of(session: AsyncSession, piece: Piece) -> tuple[Step | None, Sequence | None]:
    """The Measure step of the sequence run that started this piece, if it came from one."""
    runs = (await session.scalars(select(Run).where(Run.piece_id == piece.id))).all()
    if not runs:
        runs = [r for r in (await session.scalars(select(Run).where(Run.created_at >= piece.created_at))).all() if str(piece.id) in [str(i) for i in r.agent_piece_ids or []]]
    for run in runs:
        step = (await session.scalars(select(Step).where(Step.sequence_id == run.sequence_id, Step.kind == "measure").order_by(Step.position).limit(1))).first()
        if step is not None:
            return step, await seq_of(session, run)
    seq = await seq_of(session, runs[0]) if runs else None
    return None, seq


async def make_measure_tasks(session: AsyncSession, now: datetime) -> int:
    """Make the Measure task of every posted piece whose day has come and that has none yet. Returns how many were made; the caller commits."""
    days = await kind_days(session)
    made = 0
    posted = (await session.scalars(select(Piece).where(Piece.status == "posted", Piece.posted_at.is_not(None), Piece.posted_at >= now - timedelta(days=400)))).all()
    for piece in posted:
        step, seq = await _step_of(session, piece)
        n = step.offset_days if step is not None else days.get(piece.kind, 0)
        if step is None and not n:
            continue  # off for this kind (no step, default 0)
        due = piece.posted_at + timedelta(days=n)
        if due > now or due < now - LOOKBACK:
            continue
        key = task_key(piece.id, step.id if step else None)
        if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key)) is not None:
            continue
        asset = await session.get(AssetRecord, piece.asset_id) if piece.asset_id else None
        who = None
        for candidate in (step.user_id if step else None, piece.author_id, asset.owner_id if asset else None, seq.owner_id if seq else None):
            who = await _marketer(session, candidate)
            if who:
                break
        payload = None
        if who is None:
            if await _on_plan_queue(session, piece.program):
                payload = {"program": piece.program, "channel": piece.channel, "owner_role": "to_assign", "source": TASK_SOURCE}
            else:
                who = await _admin_fallback(session)
        task_id = uuid.uuid4()
        await session.execute(tasks.insert().values(
            id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Measure: {piece.title} (posted {piece.posted_at.date().isoformat()})"[:500],
            description=_card_text(piece, await measure.measure_card(session, piece)) + ("" if who else "\n\nNobody active owns this piece: an admin hands this task to someone."), status="open", priority="medium",
            source=TASK_SOURCE, system_key=key, due_at=due, assigned_to_id=who, created_by_id=seq.owner_id if seq else None, program=piece.program, channel=piece.channel, created_at=now, updated_at=now, action_payload=payload,
            workspace=workspace.MARKETING))  # fmt: skip
        made += 1
    return made
