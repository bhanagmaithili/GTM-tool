"""Slots from a new-flow channel's own setup (Marketing S2), not from an approved sequence.

Two seams, both STUBS until the other tracks land (nothing here sends, posts or pays):
  * ``template_steps``: the channel's typed template steps (CP1's channel-template shape). Returns None while a channel has no template, so ``create_ahead`` keeps using the approved-sequence path.
  * ``is_ready``: the channel is set up and approved (S4's ``channel_ready``; returns (ok, reason)).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentStepRecord as Step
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
