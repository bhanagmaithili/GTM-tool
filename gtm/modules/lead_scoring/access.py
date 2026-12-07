"""Who may do what in Lead scoring. Reading is for the Marketing workspace (Harika and Abhinav read only). The rules and a recompute are a marketing admin's (Raghav, and the CEO).
Confirming or overturning a Not a fit, pushing a person to sales and, for event contacts, pushing them are each held by a short list of named people kept in the Marketing settings map; a marketing admin is always on every list.
A list nobody has filled in means admins only, which is how it worked before, so nothing that worked stops working."""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Unprocessable

KEY = "demand_gen_people"  # {duty: [user id, ...]} in the Marketing settings map
DUTIES: dict[str, str] = {
    "not_a_fit": "Confirm or overturn a Not a fit",
    "push": "Push a person to sales",
    "push_events": "Push an event contact to sales",
    "send": "Review and send event batches to the ad platforms",
    "budget_change": "Change a budget in the ad platform and mark it done",
    "replies_mass": "Sort the replies to mass emails",
    "replies_abm": "Sort the replies to ABM emails",
}
REFUSAL = {
    "not_a_fit": "Confirming or overturning a Not a fit is for the people named for it and the marketing admin.",
    "push": "Pushing a person to sales is for the people named for it and the marketing admin.",
    "send": "Sending events to the ad platforms is for the people named for it and the marketing admin.",
    "budget_change": "Marking a budget change done is for the people named for it and the marketing admin: they change it in the ad platform.",
}


async def reader(session: DbSession, actor: CurrentActor) -> Actor:
    if not (is_marketing_admin(actor) or actor.can("marketing_workspace")):
        raise Forbidden("Lead scoring is in the Marketing workspace.")
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("Lead scoring is in the Marketing workspace.")
    return actor


MarketingReader = Annotated[Actor, Depends(reader)]


async def named(session: AsyncSession) -> dict[str, list[uuid.UUID]]:
    saved = ((await load_settings(session)).event_sweeps or {}).get(KEY)
    out: dict[str, list[uuid.UUID]] = {duty: [] for duty in DUTIES}
    for duty in DUTIES:
        for raw in (saved or {}).get(duty, []) if isinstance(saved, dict) else []:
            try:
                out[duty].append(uuid.UUID(str(raw)))
            except ValueError:
                continue
    return out


async def may(session: AsyncSession, actor: Actor, duty: str, *, event_contact: bool = False) -> bool:
    if is_marketing_admin(actor):
        return True
    people = await named(session)
    return actor.user_id in people[duty] or (duty == "push" and event_contact and actor.user_id in people["push_events"])


async def require(session: AsyncSession, actor: Actor, duty: str, *, event_contact: bool = False) -> None:
    if not await may(session, actor, duty, event_contact=event_contact):
        raise Forbidden(REFUSAL.get(duty, "This is for the marketing admin."))


async def save(session: AsyncSession, people: dict[str, Any]) -> dict[str, list[uuid.UUID]]:
    clean: dict[str, list[str]] = {}
    for duty, ids in people.items():
        if duty not in DUTIES:
            raise Unprocessable(f"{duty}: not a duty.")
        found: list[str] = []
        for raw in ids:
            try:
                found.append(str(uuid.UUID(str(raw))))
            except ValueError as error:
                raise Unprocessable(f"{duty}: a person is named by id.") from error
        clean[duty] = list(dict.fromkeys(found))
    row = await load_settings(session)
    kept = row.event_sweeps or {}
    row.event_sweeps = {**kept, KEY: {**(kept.get(KEY) if isinstance(kept.get(KEY), dict) else {}), **clean}}
    await session.flush()
    return await named(session)
