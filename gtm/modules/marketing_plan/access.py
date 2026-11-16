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
from gtm.platform.identity import ADMIN_ROLES


def is_marketing_admin(actor: Actor) -> bool:
    if actor.role in ADMIN_ROLES:
        return actor.role == "ceo"
    return CAPABILITY in actor.capabilities


async def marketing_admin(session: DbSession, actor: CurrentActor) -> Actor:
    if not is_marketing_admin(actor):
        raise Forbidden("The Control panel is for marketing admins.")
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("The Control panel is in the Marketing workspace.")
    return actor


MarketingAdmin = Annotated[Actor, Depends(marketing_admin)]
