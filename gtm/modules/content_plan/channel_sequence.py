"""A sequence-like view of a new-flow channel, for a run that has no Sequence (new content flow, slice 2).

Everything that drafts, builds, reviews or finishes a run (agent.py, the Brief agent inputs, piece creation, approvals) reads a few attributes off a ``Sequence``. A channel-keyed slot run has none, so
``of_run`` builds an UNSAVED ``ContentSequenceRecord`` from the channel's own template (CP1's ChannelTemplate in ``mp_channel.setup["template"]``) and its sign-off, carrying exactly the attributes the call sites
read. It is never added to the session, never flushed, never written: a plain in-memory object, so every existing call site works unchanged and nothing about it can reach the Sequence table. ``id`` is the
CHANNEL's id (stable, and it matches no row in content_sequences or content_sequence_steps). Reads the channel record and its motion only.

Attributes it cannot fill from the template, left None/default: ``created_by_id`` (None), ``approver_role``/``second_approver_role`` (the template names people; the channel's own approver role is used only when the template names
no approver), ``program`` is the channel's motion's program value (so the old channel lookup by program and name still finds the channel).
"""
from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord
from gtm.modules.marketing_plan import channel_template, channel_types
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord

ANSWER_KIND = "article"  # an AI answers piece is an article by kind whatever the saved template says (a template saved before this said "post": a 2 600 character answer then failed as a 1 300 character post, on the Post approval chain): the format, the limits and the chain follow the channel TYPE
_NONE = type("NoEntry", (), {"type": None})()


async def of_run(session: AsyncSession, run: Run) -> ContentSequenceRecord | None:
    """The sequence-like view for a run with no sequence, or None when its channel (or the channel's template) is not there: the callers then stop with their usual "gone" message, never a half-built object."""
    row: ChannelRecord | None = await flag.channel_of(session, run.channel_key) if run.channel_key else None
    template = channel_template.template_of(row.setup) if row is not None else None
    if row is None or template is None:
        return None
    motion = await session.scalar(select(MotionRecord).where(MotionRecord.id == row.motion_id))
    approval = channel_template.approval_of(row.setup)
    approvers = list(template.approver_ids)
    now = datetime.now(UTC).replace(tzinfo=None)
    return ContentSequenceRecord(  # the content record has no workspace column (it is Marketing's by table); the name is not the Sales Sequence the workspace guard watches
        id=row.id, name=row.name, channel=row.name, program=(motion.program_value or motion.key) if motion is not None else None,
        theme_request=template.theme_request, persona=template.persona, motion=channel_template.effective_motion(template.motion), piece_kind=ANSWER_KIND if (channel_types.entry_of(row.name) or _NONE).type == "ai_answers" else template.piece_kind, rhythm=template.rhythm, interval_days=template.interval_days,
        start_date=run.period_start if isinstance(run.period_start, date) else date.today(), status="approved",
        owner_id=template.owner_id or row.owner_user_id, approver_id=approvers[0] if approvers else row.approver_user_id,
        approver_role=None if approvers or row.approver_user_id else row.approver_role, second_approver_id=approvers[1] if len(approvers) > 1 else None, second_approver_role=None,
        approval_stage=0, approved_at=approval.approved_at, approved_by_id=approval.approved_by.id if approval.approved_by else None, created_by_id=None, created_at=now, updated_at=now,
    )
