"""Slots from a new-flow channel's own setup (Marketing S2), not from an approved sequence.

Two seams, both STUBS until the other tracks land (nothing here sends, posts or pays):
  * ``template_steps``: the channel's typed template steps (CP1's channel-template shape). Returns None while a channel has no template, so ``create_ahead`` keeps using the approved-sequence path.
  * ``is_ready``: the channel is set up and approved (S4's ``channel_ready``; returns (ok, reason)).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.content_sequences.run_template import ChannelSettings
from gtm.modules.marketing_plan.models import ChannelRecord


async def template_steps(session: AsyncSession, channel: str) -> list[Step] | None:
    """The channel's own steps as unsaved Step rows, or None when the channel has no template yet (stub: always None until CP1 lands)."""
    return None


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
    return ChannelSettings(owner_id=t.owner_id, approver_ids=tuple(t.approver_ids), persona=t.persona, motion=t.motion, piece_kind=t.piece_kind, rhythm=t.rhythm, interval_days=t.interval_days)
