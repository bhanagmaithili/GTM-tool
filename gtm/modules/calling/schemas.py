"""Settings > Calling and the Call button (spec 54)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Tool = Literal["phone", "aircall"]


class CallingRule(BaseModel):
    countries: list[str] = Field(min_length=1, max_length=60, description="Two-letter country codes, like US or GB.")
    tool: Tool


class ToolView(BaseModel):
    key: Tool
    label: str
    on: bool
    launches: str = Field(description="How it starts a call, in words.")
    connected: bool | None = Field(description="None for a tool with no connection, like Phone.")


class AircallState(BaseModel):
    connected: bool
    source: Literal["settings", "environment"] | None = Field(description="Where its credentials come from. The environment ones are a fallback for one release.")
    connected_at: UtcDatetime | None = None


class CallingRep(BaseModel):
    user: PersonRef
    email: str | None
    aircall_user_id: int | None
    aircall_user_email: str | None
    aircall_number_id: int | None
    aircall_number: str | None
    set_up: bool = Field(description="Has an Aircall user and a number to call from.")


class CallingSettings(BaseModel):
    can_edit: bool
    tools: list[ToolView]
    rules: list[CallingRule]
    default_tool: Tool
    override_allowed: bool
    aircall: AircallState
    reps: list[CallingRep]


class CallingSettingsChange(BaseModel):
    tools_on: dict[Tool, bool] | None = None
    rules: list[CallingRule] | None = Field(None, max_length=50)
    default_tool: Tool | None = None
    override_allowed: bool | None = None


class AircallConnect(BaseModel):
    """Entered once, sealed, never shown again."""

    api_id: str = Field(min_length=1, max_length=200)
    api_token: str = Field(min_length=1, max_length=400)
    webhook_token: str | None = Field(None, max_length=400)


class AircallCheck(BaseModel):
    ok: bool
    detail: str
    users: list["AircallPerson"] = Field(default_factory=list)
    numbers: list["AircallNumber"] = Field(default_factory=list)


class AircallPerson(BaseModel):
    id: int
    name: str | None
    email: str | None
    available: bool | None = None


class AircallNumber(BaseModel):
    id: int
    name: str | None
    digits: str


class MyCalling(BaseModel):
    """The rep's own Calling line in Settings: read-only, an admin sets it up."""

    aircall_on: bool = Field(description="Aircall is one of the workspace's calling tools.")
    connected: bool = Field(description="The workspace's Aircall connection is there.")
    set_up: bool = Field(description="This rep has an Aircall user and a number to call from.")
    aircall_user: str | None
    aircall_number: str | None


class CallingRepChange(BaseModel):
    aircall_user_id: int | None = None
    aircall_user_email: str | None = Field(None, max_length=320)
    aircall_number_id: int | None = None
    aircall_number: str | None = Field(None, max_length=40)


class CallRoute(BaseModel):
    tool: Tool | None = Field(description="None: we can't tell the country, so the rep picks.")
    label: str | None
    country: str | None
    why: str
    fallback: str | None = Field(description="Set when Aircall was picked but can't dial for this rep: the call goes by Phone and this says why.")
    can_choose: bool = Field(description="The rep may pick another tool for this call.")


class DialIn(BaseModel):
    prospect_id: uuid.UUID
    phone: str = Field(min_length=3, max_length=40)
    tool: Tool | None = Field(None, description="The rep's pick for this call, when they may choose.")
    via: Literal["app", "dock"] = Field("app", description="Aircall only. dock: the phone docked in the CRM dials it, so Aircall isn't asked to ring the rep's app.")


class DialOut(BaseModel):
    tool: Tool
    started: bool = Field(description="Aircall is ringing the rep's Aircall app. For Phone, the browser opens the dialler.")
    message: str | None
    dial_id: uuid.UUID | None = Field(description="For an Aircall call: pass it when logging the outcome, so Aircall's report joins that one entry.")


class DialCall(BaseModel):
    """Aircall's id for the call the docked phone just started, so its reports join this dial exactly."""

    call_id: str = Field(min_length=1, max_length=40)


class CallPreference(BaseModel):
    country: str = Field(min_length=2, max_length=2)
    tool: Tool | None = Field(description="None goes back to the rules.")


class CallLogged(BaseModel):
    activity_id: uuid.UUID


AircallCheck.model_rebuild()
