"""Who may open the Control panel: marketing admins, by the ``marketing_admin`` capability (not a role check).

Only the CEO holds it by role (Rakesh); every other role, admin roles and superadmin included, needs it granted by name (Raghav). Anyone else needs it granted
by name in Settings. Every endpoint of the panel depends on ``MarketingAdmin``; the Studio callback is the one exception and uses its run token.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from gtm.modules.marketing_plan.vocabulary import CAPABILITY
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden


def is_marketing_admin(actor: Actor) -> bool:
    if actor.role == "ceo":
        return True
    return CAPABILITY in actor.capabilities  # every other role, admins included, only by a personal grant made by name


async def marketing_admin(session: DbSession, actor: CurrentActor) -> Actor:
    if not is_marketing_admin(actor):
        raise Forbidden("The Control panel is for marketing admins.")
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("The Control panel is in the Marketing workspace.")
    return actor


MarketingAdmin = Annotated[Actor, Depends(marketing_admin)]


async def marketing_ceo(session: DbSession, actor: CurrentActor) -> Actor:
    """Switching a channel on is the CEO's act: the CEO by role only. A named marketing admin (Raghav) passes MarketingAdmin but not this."""
    await marketing_admin(session, actor)
    if actor.role != "ceo":
        raise Forbidden("Switching a channel on is done by the CEO after sign-off.")
    return actor


MarketingCeo = Annotated[Actor, Depends(marketing_ceo)]


def require_ceo(actor: Actor, why: str) -> None:
    """The same CEO-only rule as the new-flow switch (the CEO by role; a named marketing admin does not pass), for an action inside a route that a marketing admin may otherwise call."""
    if actor.role != "ceo":
        raise Forbidden(why)
