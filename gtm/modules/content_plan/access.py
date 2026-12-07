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


def may_open_content(actor: Actor) -> bool:
    """READ side only: anyone who sees the Marketing menu (a marketing admin, the CEO, or anyone with the Marketing workspace) may OPEN Plan, Research, Pieces and Publish and see the menu entries. Every WRITE keeps its own gate
    below (marketing admin and the named lists): nothing that changes a record uses this function."""
    return is_marketing_admin(actor) or actor.can("marketing_workspace")


async def research_reader(session: DbSession, actor: CurrentActor) -> Actor:
    """Open Research (read only)."""
    _marketing(session)
    if not may_open_content(actor):
        raise Forbidden("Research is for the Marketing team.")
    return actor


async def plan_reader(session: DbSession, actor: CurrentActor) -> Actor:
    """Open Plan (read only)."""
    _marketing(session)
    if not may_open_content(actor):
        raise Forbidden("Plan is for the Marketing team.")
    return actor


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
    """Which Marketing menu groups this person sees (the layout in spec section 1): the new layout is for everyone who has the Marketing menu, the CEO included, and every Content entry (Plan, Research, Pieces, Publish) is
    shown to all of them because they may OPEN those pages (read only; the writes keep their gates). Workflows is for marketing admins. ``new_menu`` is False for people outside Marketing, who keep their own menus."""
    boss = is_marketing_admin(actor)  # the CEO by role, Raghav by name
    if not may_open_content(actor):
        return {"new_menu": False, "content": [], "workflows": False, "demand_gen": []}
    return {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": boss, "demand_gen": await demand_gen_pages(session, actor)}


DEMAND_GEN_READ = ["overview", "campaigns", "lead_scoring", "data_health", "budget"]  # everyone with the Marketing menu may open these; the buttons keep their own gates


async def demand_gen_pages(session: AsyncSession, actor: Actor) -> list[str]:
    """The Demand gen pages this person sees. Overview, Campaigns and spend, Lead scoring, Data health and Budget are open to read for everyone with the Marketing menu (spend is Marketing's and the CEO's, never Sales');
    Send to platforms is for a marketing admin and the people named to send. Hiding a page is not the gate: each page's API holds its own."""
    from gtm.modules.lead_scoring import access as scoring  # late: lead scoring reads this module's marketing admin check

    pages = list(DEMAND_GEN_READ)
    if await scoring.may(session, actor, "send"):
        pages.append("send")
    return pages


PlanReader = Annotated[Actor, Depends(plan_reader)]
ResearchReader = Annotated[Actor, Depends(research_reader)]
Planner = Annotated[Actor, Depends(planner)]
Researcher = Annotated[Actor, Depends(researcher)]
Admin = Annotated[Actor, Depends(admin)]
