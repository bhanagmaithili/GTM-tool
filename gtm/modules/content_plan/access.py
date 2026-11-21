"""Who may open Content > Plan and Research: Raghav (marketing admin) and the CEO fully; the researcher and the planner only their own page; everyone else 403.

The researcher and planner are people named by user id in the Marketing settings map (``content_plan_people``); nothing is seeded and no name is in code. Only a marketing admin names them.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.sourcing.settings import load
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

KEY = "content_plan_people"
ROLES = ("researchers", "planners")


async def people(session: AsyncSession) -> dict[str, list[uuid.UUID]]:
    stored = dict(((await load(session)).event_sweeps or {}).get(KEY) or {})
    out: dict[str, list[uuid.UUID]] = {}
    for role in ROLES:
        ids = []
        for raw in stored.get(role) or []:
            try:
                ids.append(uuid.UUID(str(raw)))
            except ValueError:
                continue
        out[role] = ids
    return out


async def save_people(session: AsyncSession, change: dict[str, list[uuid.UUID]]) -> dict[str, list[uuid.UUID]]:
    row = await load(session)
    stored = dict(row.event_sweeps or {})
    now = {k: [str(i) for i in v] for k, v in (await people(session)).items()}
    for role in ROLES:
        if role in change:
            now[role] = [str(i) for i in dict.fromkeys(change[role])]
    stored[KEY] = now
    row.event_sweeps = stored
    flag_modified(row, "event_sweeps")
    await session.commit()
    return await people(session)


def _marketing(session: DbSession) -> None:
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("Content is in the Marketing workspace.")


async def researcher(session: DbSession, actor: CurrentActor) -> Actor:
    """Raghav, the CEO, or a named researcher."""
    _marketing(session)
    if not is_marketing_admin(actor) and actor.user_id not in (await people(session))["researchers"]:
        raise Forbidden("Research is for the marketing admin and the named researcher.")
    return actor


async def planner(session: DbSession, actor: CurrentActor) -> Actor:
    """Raghav, the CEO, or a named planner (Harika)."""
    _marketing(session)
    if not is_marketing_admin(actor) and actor.user_id not in (await people(session))["planners"]:
        raise Forbidden("Plan is for the marketing admin and the named planner.")
    return actor


async def admin(session: DbSession, actor: CurrentActor) -> Actor:
    _marketing(session)
    if not is_marketing_admin(actor):
        raise Forbidden("This is for marketing admins.")
    return actor


async def my_access(session: AsyncSession, actor: Actor) -> dict[str, bool]:
    named = await people(session)
    boss = is_marketing_admin(actor)
    return {"admin": boss, "research": boss or actor.user_id in named["researchers"], "plan": boss or actor.user_id in named["planners"]}


async def my_menu(session: AsyncSession, actor: Actor) -> dict:
    """Which Marketing menu groups this person sees (the layout in spec section 1). The new layout is for everyone who has the Marketing menu, the CEO included; each entry is still
    hidden where the person lacks the right to open its page (the same checks as the pages: marketing admin, named planner, named researcher, the publish door). Workflows is for marketing admins.
    ``new_menu`` is False for people outside Marketing, who keep their own menus."""
    from gtm.modules.content_publish import access as publish_access  # late: content_publish imports from content, which this module must not pull in at load

    boss = is_marketing_admin(actor)  # the CEO by role, Raghav by name
    if not (boss or actor.can("marketing_workspace")):
        return {"new_menu": False, "content": [], "workflows": False}
    named = await people(session)
    plan, research = actor.user_id in named["planners"], actor.user_id in named["researchers"]
    publish = publish_access.may_see(actor, await publish_access.stored(session))
    content = [name for name, on in (("plan", boss or plan), ("research", boss or research), ("publish", boss or plan or publish)) if on]
    return {"new_menu": True, "content": content, "workflows": boss}


Planner = Annotated[Actor, Depends(planner)]
Researcher = Annotated[Actor, Depends(researcher)]
Admin = Annotated[Actor, Depends(admin)]
