"""Slots from a new-flow channel's own setup (Marketing S2), not from an approved sequence.

Two seams (nothing here sends, posts or pays):
  * ``template_steps``: the channel's typed template steps (CP1's ``setup["template"]``).
  * ``is_ready``: the channel is set up and approved (S4's ``channel_ready``; returns (ok, reason)).
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.content_sequences.run_template import ChannelSettings
from gtm.modules.marketing_plan import channel_template
from gtm.modules.marketing_plan.models import ChannelRecord


async def template_steps(session: AsyncSession, channel: str) -> list[Step] | None:
    """The channel's own steps (CP1's ``setup["template"]``) as unsaved Step rows, in order, switched-off steps left out, or None when the channel has no saved template or no step is on."""
    row = await flag.channel_of(session, channel)
    template = channel_template.template_of(row.setup) if row is not None else None
    steps = [t for t in template.steps if getattr(t, "enabled", True)] if template is not None else []
    if template is None or not steps:
        return None
    first_approver = template.approver_ids[0] if template.approver_ids else None
    return [
        Step(
            id=uuid.uuid4(),
            sequence_id=None,
            position=i,
            kind=t.kind,
            label=t.label,
            user_id=t.person_id or template.owner_id,
            offset_days=t.offset_days,
            channel=None,
            approver_id=(t.approver_id or first_approver) if t.kind == "approve" else None,
            agent="pipeline" if t.kind == "agent" else None,  # the slot key the draft step runs on; WHICH agent drafts (the stub or a Studio agent) is read from the channel template by agent_binding (the hard guard)
        )
        for i, t in enumerate(steps)
    ]


async def template_timing(session: AsyncSession, channel: str) -> list[dict] | None:
    """G1: per step of the slot (same order and same enabled-steps filter as ``template_steps``), the template's own timing: {kind, starts, due, start_days}. Stored on the run as brief["timing"] for M4's retime; nothing is computed here."""
    row = await flag.channel_of(session, channel)
    template = channel_template.template_of(row.setup) if row is not None else None
    steps = [t for t in template.steps if getattr(t, "enabled", True)] if template is not None else []
    if not steps:
        return None
    return [
        {
            "kind": t.kind,
            "starts": getattr(t, "starts", None) or "slot",
            "due": getattr(t, "due", None),
            "start_days": getattr(t, "start_days", None),
        }
        for t in steps
    ]


async def is_ready(session: AsyncSession, channel: ChannelRecord) -> tuple[bool, str]:
    """(ok, reason) from S4's gate, ``gtm.modules.marketing_plan.channel_ready.channel_ready(session, channel)`` (a new-flow channel needs a complete setup and an approval).
    Until that module is on this branch's base the channel counts as NOT ready, so nothing is made."""
    try:
        from gtm.modules.marketing_plan.channel_ready import channel_ready  # noqa: PLC0415
    except ImportError:
        return False, "The channel approval gate is not available yet, so no slots are made."
    ok, reason = await channel_ready(session, channel)
    return bool(ok), reason or ""


async def settings_of(session: AsyncSession, channel_key: str) -> ChannelSettings | None:
    """Owner, approvers, persona, motion, piece kind and rhythm from the channel's saved template (CP1's ``channel_template.template_of``), or None while the channel has none. Reads the channel record only; never the Sequence table."""
    try:
        from gtm.modules.marketing_plan.channel_template import template_of  # noqa: PLC0415
    except ImportError:  # CP1's module is not on this base yet
        return None
    row = await flag.channel_of(session, channel_key)
    t = template_of(row.setup) if row is not None else None
    if t is None:
        return None
    return ChannelSettings(
        owner_id=t.owner_id,
        approver_ids=tuple(t.approver_ids),
        persona=t.persona,
        motion=channel_template.effective_motion(t.motion),  # an older text with no sales motion reads as the default M1, so the Brief agent always gets an M token
        piece_kind=t.piece_kind,
        rhythm=t.rhythm,
        interval_days=t.interval_days,
    )
