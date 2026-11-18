"""Writing guidelines: the house style (the box on Marketing > Sequences) and a guideline per channel (Channel settings on Marketing > Plan > Backlog). Plain text; each shows who last edited it and when. Nothing is sent from here."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from gtm.modules.marketing_backlog import guidelines, service
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter()


class Guideline(BaseModel):
    text: str = Field(description="Plain text. Approved facts, client permissions and competitor claims stay hard limits and win over any style.")
    edited_by: str | None = Field(None, description="Who last edited it.")
    edited_at: datetime | None = Field(None, description="When it was last edited (UTC; the screen shows it in the viewer's time).")
    can_edit: bool = Field(description="Whether the viewer (or the person viewed as) can change it. Everyone on the Marketing team can read it.")
    max_chars: int = guidelines.MAX_CHARS


class GuidelineChange(BaseModel):
    text: str = Field("", description="The new text; empty clears it.")


class GuidelineSettings(BaseModel):
    on: bool = Field(description="When on, requests to Studio carry the house style and the channel's guideline. Off: nothing is sent. Words only; nothing is posted or published.")
    house_editor_ids: list[uuid.UUID] = Field(description="The people, besides admins, who edit the house style.")
    house_editor_names: list[str]


class GuidelineSettingsChange(BaseModel):
    on: bool | None = None
    house_editor_ids: list[uuid.UUID] | None = None


async def _view(session: DbSession, entry: dict[str, Any], can_edit: bool) -> Guideline:
    who = (await guidelines.names(session, [entry])).get(str(entry.get("by"))) if entry else None
    at = datetime.fromisoformat(entry["at"]) if entry.get("at") else None
    return Guideline(text=entry.get("text") or "", edited_by=who, edited_at=at, can_edit=can_edit)


async def _settings(session: DbSession) -> GuidelineSettings:
    ids = await guidelines.editors(session)
    named = await guidelines.names(session, [{"by": str(i)} for i in ids])
    return GuidelineSettings(on=await guidelines.switch_on(session), house_editor_ids=ids, house_editor_names=[named[str(i)] for i in ids if str(i) in named])


@router.get("/guidelines/house-style", response_model=Guideline)
async def get_house_style(session: DbSession, actor: CurrentActor) -> Guideline:
    """The house style the agents are told to write in (read by the Marketing team; edited by its editors and admins)."""
    service.require_marketing(actor)
    return await _view(session, await guidelines.house_style(session), await guidelines.can_edit_house(session, actor))


@router.put("/guidelines/house-style", response_model=Guideline)
async def put_house_style(body: GuidelineChange, session: DbSession, actor: CurrentActor) -> Guideline:
    """Change the house style (its editors and admins only). The change is stamped with who made it and when."""
    service.require_marketing(actor)
    entry = await guidelines.set_house_style(session, actor, body.text)
    await session.commit()
    return await _view(session, entry, True)


@router.get("/channels/{channel_id}/guidelines", response_model=Guideline)
async def get_channel_guidelines(channel_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Guideline:
    """A channel's writing guideline (read by the Marketing team; edited by the channel's owner, a Marketing head or an admin)."""
    service.require_marketing(actor)
    channel = await service.channel_of(session, channel_id)
    return await _view(session, await guidelines.channel_entry(session, channel.id), await service.can_manage(session, actor, channel))


@router.put("/channels/{channel_id}/guidelines", response_model=Guideline)
async def put_channel_guidelines(channel_id: uuid.UUID, body: GuidelineChange, session: DbSession, actor: CurrentActor) -> Guideline:
    """Change a channel's writing guideline (its owner, a Marketing head or an admin). Stamped with who made the change and when."""
    service.require_marketing(actor)
    channel = await service.channel_of(session, channel_id)
    entry = await guidelines.set_channel(session, actor, channel, body.text)
    await session.commit()
    return await _view(session, entry, True)


@router.get("/guidelines-settings", response_model=GuidelineSettings)
async def get_guideline_settings(session: DbSession, actor: CurrentActor) -> GuidelineSettings:
    """Admins only: the switch and the house style editors."""
    service.require_marketing(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin sees or changes these settings.")
    return await _settings(session)


@router.put("/guidelines-settings", response_model=GuidelineSettings)
async def put_guideline_settings(body: GuidelineSettingsChange, session: DbSession, actor: CurrentActor) -> GuidelineSettings:
    """Admins only. The switch is off until an admin turns it on; the editors are people by id."""
    service.require_marketing(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin sees or changes these settings.")
    if body.on is not None:
        await guidelines.set_on(session, body.on)
    if body.house_editor_ids is not None:
        await guidelines.set_editors(session, body.house_editor_ids)
    if body.on is not None or body.house_editor_ids is not None:
        await session.commit()
    return await _settings(session)
