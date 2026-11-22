"""The gate in front of slot creation for a NEW-FLOW channel (S4): no slots unless the channel's template is complete AND approved by the CEO or a marketing admin.

``channel_ready(session, channel)`` is a small read-only check for slots.py / create_ahead to call before making any slot. An old channel (new_flow off) is always ready: the old sequence approval is untouched.
It reads CP1's one template and ONE approval (channel_template.template_of / approval_of, the sign-off stored in setup["template_approval"]); CP1's save of a changed template flips the approval back to
not approved, so an edit after approval makes the channel not ready again. Nothing here writes, sends, posts or starts a run.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import channel_template
from gtm.modules.marketing_plan.models import ChannelRecord


def all_gaps(channel: ChannelRecord, more: list[str] | None = None) -> list[str]:
    """Everything still missing before a new-flow channel's setup can be approved or make slots, in plain words: CP1's template rule (owner, approver, persona, motion, a step in use, an output goal) AND the
    setup page's own "Starts on" for a one-off (once / project) output goal. One list, so the Approve setup button, the pill and this gate can never disagree."""
    from gtm.modules.marketing_plan import setup_spec, workflows, workflows_phase2  # noqa: PLC0415 - workflows imports this module

    ctype = workflows._type_of(channel)[1]  # noqa: SLF001
    is_audit = ctype is not None and ctype.key == "audit"  # an audit has no output goal;  its Fix owner is saved as its owner (workflows.save_setup); its inputs must pass preflight
    goal = is_audit or bool(channel.target_count and channel.target_per) or channel.target_per == "once" or (ctype is not None and ctype.key == setup_spec.PROJECT_TYPE)
    base = channel_template.ready_gaps(workflows_phase2.setup_with_default_steps(channel.setup, is_audit), has_owner=bool(channel.owner_user_id or channel.owner_role), has_approver=workflows._has_approver(channel), has_output_goal=goal, who_for=not is_audit)  # noqa: SLF001
    base = ["fix owner" if g == "owner" else g for g in base] if is_audit else base  # an audit's owner is its Fix owner: that is the word the Summary uses
    one_off = channel.target_per == "once" or (ctype is not None and ctype.key == setup_spec.PROJECT_TYPE)  # a one-off goal is ONE slot on its start date: without the date no slot can be made
    starts = [m for m in workflows.missing_of(channel) if one_off and m == "Output goal and schedule: Starts on"]
    base = [*base, *(g for g in more or [] if g not in base)]  # gaps only an async read can know (the audit's inputs): the callers that can read them pass them in
    return base + [m for m in starts if m not in base]


def check(channel: ChannelRecord, more: list[str] | None = None) -> tuple[bool, str]:
    """(ready, reason): the reason says in plain words what is missing; empty when ready."""
    if not channel.new_flow:
        return True, ""  # an old channel keeps the old flow and the old sequence approval
    if channel_template.template_of(channel.setup) is None and not _is_audit(channel):  # an audit's default steps are its only steps: approving saves them (workflows_phase2.use_default_steps)
        return False, "The setup is not complete: the channel template has not been saved."
    missing = all_gaps(channel, more)
    if missing:
        return False, "The setup is not complete: " + ", ".join(missing) + "."
    approval = channel_template.approval_of(channel.setup)
    if approval.status != "approved":
        return False, "The setup was changed after it was approved: it needs approving again." if approval.changed_since else "The setup is complete but not approved yet."
    return True, ""


async def channel_ready(session: AsyncSession, channel: ChannelRecord) -> tuple[bool, str]:
    """Slot creation calls this: (True, "") to go ahead, (False, reason) to make no slots for this channel."""
    from gtm.modules.marketing_plan import workflows_phase2  # noqa: PLC0415

    return check(channel, await workflows_phase2.input_gaps(session, channel))


def _is_audit(channel: ChannelRecord) -> bool:
    from gtm.modules.marketing_plan import workflows  # noqa: PLC0415

    ctype = workflows._type_of(channel)[1]  # noqa: SLF001
    return ctype is not None and ctype.key == "audit"
