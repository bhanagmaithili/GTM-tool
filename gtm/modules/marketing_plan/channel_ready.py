"""The gate in front of slot creation for a NEW-FLOW channel (S4): no slots unless the channel's template is complete AND approved by the CEO or a marketing admin.

``channel_ready(session, channel)`` is a small read-only check for slots.py / create_ahead to call before making any slot. An old channel (new_flow off) is always ready: the old sequence approval is untouched.
It reads CP1's one template and ONE approval (channel_template.template_of / approval_of, the sign-off stored in setup["template_approval"]); CP1's save of a changed template flips the approval back to
not approved, so an edit after approval makes the channel not ready again. Nothing here writes, sends, posts or starts a run.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import channel_template
from gtm.modules.marketing_plan.models import ChannelRecord


def gaps(channel: ChannelRecord) -> list[str]:
    """What is still missing from the template, in plain words: owner, approver, persona, motion, a step, the output goal (piece kind and rhythm always have a value)."""
    template = channel_template.template_of(channel.setup)
    if template is None:
        return ["the channel template has not been saved"]
    out: list[str] = []
    if not (template.owner_id or channel.owner_user_id or channel.owner_role):
        out.append("an owner")
    if not (template.approver_ids or channel.approver_user_id or channel.approver_role):
        out.append("an approver")
    if not template.persona:
        out.append("the persona")
    if not template.motion:
        out.append("the motion")
    if not template.steps:
        out.append("at least one step")
    if not (channel.target_per == "once" or (channel.target_count and channel.target_per)):
        out.append("the output goal")
    return out


def check(channel: ChannelRecord) -> tuple[bool, str]:
    """(ready, reason): the reason says in plain words what is missing; empty when ready."""
    if not channel.new_flow:
        return True, ""  # an old channel keeps the old flow and the old sequence approval
    missing = gaps(channel)
    if missing:
        return False, "The setup is not complete: " + ", ".join(missing) + "."
    approval = channel_template.approval_of(channel.setup)
    if approval.status != "approved":
        return False, "The setup was changed after it was approved: it needs approving again." if approval.changed_since else "The setup is complete but not approved yet."
    return True, ""


async def channel_ready(session: AsyncSession, channel: ChannelRecord) -> tuple[bool, str]:
    """Slot creation calls this: (True, "") to go ahead, (False, reason) to make no slots for this channel."""
    return check(channel)
