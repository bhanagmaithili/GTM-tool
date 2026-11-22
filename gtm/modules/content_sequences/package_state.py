"""Whether an approved piece of a run was NOT packaged (the package failed, or the stage was refused before it started), and the reason in the run's own words. Shared by the Plan lane, the piece page and Package again, so they agree."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run

REFUSED = "Approved. Not packaged"  # the words stage_gate.package_new_flow writes when no package agent can start (state stays drafted)


def not_packaged(run: Run) -> bool:
    return run.agent_state == "package_failed" or (run.agent_state == "drafted" and (run.agent_message or "").startswith(REFUSED))


def reason(run: Run) -> str:
    """'Not packaged: <reason>' for a run that is not packaged, whichever way the message was worded."""
    said = (run.agent_message or "").strip()
    if said.startswith(REFUSED):
        return "Not packaged:" + said.removeprefix(REFUSED).removeprefix(":")
    return f"Not packaged: {said}" if said else "Not packaged: the package step did not finish."


async def posted_by_hand(session: AsyncSession, channel: str | None) -> bool:
    """True for a channel whose package stage is intentionally EMPTY (its agent plan has no packager: Prebuilt demo videos, YouTube, Community answers, Reddit): a person posts it by hand, so there is nothing to package and 'Not packaged' is never said about it. A channel with no plan at all is not 'by hand': its missing packager is still a gap worth saying."""
    from gtm.modules.marketing_plan import agent_defaults, channel_types  # noqa: PLC0415 - kept out of module load

    entry = channel_types.entry_of(channel or "")
    plan = await agent_defaults.plan_for(session, entry.name if entry else None)
    return plan is not None and plan.package is None
