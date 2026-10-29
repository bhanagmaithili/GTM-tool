"""Research and prep count toward each person's monthly AI allowance (Settings → AI usage), the same one Zippy uses."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.assistant.service import limits
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden


async def check(session: AsyncSession, actor: Actor) -> None:
    """Refuse a new run when this person has used up their allowance, or is viewing the CRM as someone else."""
    if actor.impersonated_by:
        raise Forbidden("AI research is off while you view the CRM as someone else.")
    if reason := await ai.workspace_blocked(session):
        raise Forbidden(reason)
    limit, _ = await limits(session)
    spent = await ai.spent_this_month(session, actor.user_id, "zippy")
    if limit is not None and spent >= limit:
        raise Forbidden(f"You've used ${spent:.2f} of your ${limit:.2f} AI allowance this month. An admin can raise it in Settings → AI usage.")
