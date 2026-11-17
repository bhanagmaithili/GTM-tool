"""Who may use the tool connections: marketing admins (the CEO, and anyone given the capability by name), in ANY workspace.

Unlike the Control panel's MarketingAdmin this does not ask for the Marketing workspace. These cards live on Settings > Integrations, a page that never sends the Marketing workspace header,
so that check refused the CEO there and the card vanished (train 337). Every tool, and the Google sync, uses this one guard.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.errors import Forbidden


async def tool_admin(actor: CurrentActor) -> Actor:
    if not is_marketing_admin(actor):
        raise Forbidden("Tool connections are for marketing admins.")
    return actor


ToolAdmin = Annotated[Actor, Depends(tool_admin)]
