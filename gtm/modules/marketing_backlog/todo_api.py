"""Admin switches for My day as the to-do list. Both are OFF by default and both are settings only: ``backlog_todo`` makes tasks (no spend, nothing sent); ``backlog_auto_suggest`` spends a Studio run per channel asked, so it needs Rakesh's word and shows the dry "would ask N channels" count first."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from gtm.modules.marketing_backlog import intel, service, todo, todo_suggest
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter()


class TodoSettings(BaseModel):
    todo_on: bool = Field(description="My day shows one grouped to-do per channel and kind (review ideas, needs a theme, approve ideas), each linking to the Backlog. Tasks only: nothing is sent and nothing is spent.")
    auto_suggest_on: bool = Field(description="When a channel needs a theme and has nothing to review, the CRM asks the Marketing agent for ideas for it (one Studio run per channel; spends). Off until Rakesh says so.")
    slot_ready: bool = Field(description="Whether the Studio slot marketing.intel_suggest is on in Settings (the auto-ask does nothing while it is off).")
    would_ask: int = Field(description="How many channels the auto-ask would ask right now (a dry count: nothing is asked by looking).")
    would_ask_channels: list[str]


class TodoSettingsChange(BaseModel):
    todo_on: bool | None = None
    auto_suggest_on: bool | None = None


async def _view(session: DbSession) -> TodoSettings:
    names = await todo_suggest.would_ask(session, utc_now_naive())
    return TodoSettings(todo_on=await todo.switch_on(session), auto_suggest_on=await todo_suggest.switch_on(session), slot_ready=await intel.unavailable(session) is None, would_ask=len(names), would_ask_channels=names)


def _admin(actor: CurrentActor) -> None:
    service.require_marketing(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin sees or changes these switches.")


@router.get("/todo-settings", response_model=TodoSettings)
async def get_todo_settings(session: DbSession, actor: CurrentActor) -> TodoSettings:
    """Admins only: the two switches and the dry count of channels the auto-ask would ask."""
    _admin(actor)
    return await _view(session)


@router.put("/todo-settings", response_model=TodoSettings)
async def put_todo_settings(body: TodoSettingsChange, session: DbSession, actor: CurrentActor) -> TodoSettings:
    """Admins only. The to-do switch is one toggle; the auto-ask switch spends and stays off until Rakesh's word."""
    _admin(actor)
    if body.todo_on is not None:
        await todo.set_on(session, body.todo_on)
    if body.auto_suggest_on is not None:
        await todo_suggest.set_on(session, body.auto_suggest_on)
    if body.todo_on is not None or body.auto_suggest_on is not None:
        await session.commit()
    return await _view(session)
