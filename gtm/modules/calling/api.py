"""Settings > Calling for admins, and the Call button for everyone (spec 54)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, status

from gtm.modules.calling import aircall, records, service, settings
from gtm.modules.calling.schemas import AircallCheck, AircallConnect, CallingRepChange, CallingSettings, CallingSettingsChange, CallLogged, CallPreference, CallRoute, DialCall, DialIn, DialOut, MyCalling
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/calling", tags=["calling"])


def _admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only an admin can change calling.")


@router.get("/settings", response_model=CallingSettings)
async def get_calling_settings(session: DbSession, actor: CurrentActor) -> CallingSettings:
    _admin(actor)
    view = await settings.view(session, can_edit=True)
    await session.commit()
    return view


@router.patch("/settings", response_model=CallingSettings)
async def change_calling_settings(body: CallingSettingsChange, session: DbSession, actor: CurrentActor) -> CallingSettings:
    _admin(actor)
    await settings.save(session, actor.user_id, body, utc_now_naive())
    return await settings.view(session, can_edit=True)


@router.post("/aircall", response_model=AircallCheck)
async def connect_aircall(body: AircallConnect, session: DbSession, actor: CurrentActor) -> AircallCheck:
    """The credentials go in sealed and never come back out. The answer is the connection test."""
    _admin(actor)
    await settings.connect(session, actor.user_id, body.api_id, body.api_token, body.webhook_token, utc_now_naive())
    return await aircall.check(settings.credentials(await settings.load(session)))


@router.delete("/aircall", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_aircall(session: DbSession, actor: CurrentActor) -> None:
    _admin(actor)
    await settings.disconnect(session, actor.user_id, utc_now_naive())


@router.post("/aircall/check", response_model=AircallCheck)
async def check_aircall(session: DbSession, actor: CurrentActor) -> AircallCheck:
    """The test button: Aircall's users and numbers, for the rep mapping."""
    _admin(actor)
    found = settings.credentials(await settings.load(session))
    await session.commit()
    return await aircall.check(found)


@router.put("/reps/{user_id}", response_model=CallingSettings)
async def map_calling_rep(user_id: uuid.UUID, body: CallingRepChange, session: DbSession, actor: CurrentActor) -> CallingSettings:
    _admin(actor)
    await settings.map_rep(session, user_id, body, utc_now_naive())
    return await settings.view(session, can_edit=True)


@router.get("/route", response_model=CallRoute)
async def call_route(session: DbSession, actor: CurrentActor, prospect_id: uuid.UUID, phone: str = Query(min_length=3, max_length=40)) -> CallRoute:
    """Which tool the Call button uses for this number, and why."""
    picked, can_choose = await service.route_for(session, actor.user_id, prospect_id, phone)
    await session.commit()
    return service.view(picked, can_choose)


@router.post("/dial", response_model=DialOut)
async def dial(body: DialIn, session: DbSession, actor: CurrentActor) -> DialOut:
    return await service.dial(session, actor.user_id, body.prospect_id, body.phone, body.tool, utc_now_naive(), via=body.via)


@router.post("/dials/{dial_id}/call", status_code=status.HTTP_204_NO_CONTENT)
async def dial_call(dial_id: uuid.UUID, body: DialCall, session: DbSession, actor: CurrentActor) -> None:
    """The docked phone's call id for this dial, so Aircall's report joins it by id rather than by number and time."""
    await records.link_call(session, actor.user_id, dial_id, body.call_id)


@router.post("/dials/{dial_id}/logged", status_code=status.HTTP_204_NO_CONTENT)
async def call_logged(dial_id: uuid.UUID, body: CallLogged, session: DbSession, actor: CurrentActor) -> None:
    """The rep saved this Aircall call's outcome: Aircall's report of it joins that one entry."""
    await records.logged(session, actor.user_id, dial_id, body.activity_id)


@router.get("/me", response_model=MyCalling)
async def my_calling(session: DbSession, actor: CurrentActor) -> MyCalling:
    """The rep's own Calling line: connected as who, from which number, or that an admin sets it up."""
    mine = await settings.mine(session, actor.user_id)
    await session.commit()
    return mine


@router.put("/me/preference", status_code=status.HTTP_204_NO_CONTENT)
async def set_call_preference(body: CallPreference, session: DbSession, actor: CurrentActor) -> None:
    """The rep's own tool for a country, while reps may choose."""
    await settings.prefer(session, actor.user_id, body.country, body.tool, utc_now_naive())
