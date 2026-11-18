from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ToolPublishState = Literal["none", "ready", "staged", "live", "failed"]


class ToolPublishAction(BaseModel):
    name: str
    label: str = Field(description="The button's words, e.g. Post, Send test, Try again.")
    confirm: str = Field("", description="What to ask before doing it; empty when no confirmation is needed.")


class ToolPublishView(BaseModel):
    slot: str | None = Field(description="The publish slot this kind of piece uses; null when no tool is built for it.")
    tool: str | None = Field(description="The tool as people read it, e.g. LinkedIn post.")
    on: bool = Field(description="The slot is switched on. While off, the piece is posted by hand and marked as posted, as before.")
    state: ToolPublishState = Field(description="none: not with the tool. ready: approved and waiting for its owner's click here. staged: a draft exists in the tool and a person sends it there. live: posted or sent. failed: it can be tried again.")
    words: str | None = Field(description="The state in the tool's own words, e.g. Ready to post, Draft in Brevo, Sent.")
    url: str | None
    note: str | None = Field(description="Why it failed or what the last check found, in plain words.")
    details: dict[str, Any] = Field(description="What the tool reported that is worth showing (never a key).")
    live_at: datetime | None
    checked_at: datetime | None
    detail_names: list[str] = Field(description="What the author may fill in for this tool before it goes out.")
    can_edit_details: bool
    actions: list[ToolPublishAction] = Field(description="The buttons you may press now.")
    can_refresh: bool
    by_tool_only: bool = Field(description="True while the tool reports on this piece: there is no Mark as posted by hand then.")
    open_url: str | None = Field(None, description="Where a person goes to do the tool's own step by hand (YouTube: our channel's upload page); set only for a tool that has one.")


class PublishSlotView(BaseModel):
    key: str
    tool: str
    kinds: list[str]
    enabled: bool
    connected: bool = Field(description="The tool's connection is saved and switched on, so the slot can work.")
    why_not: str | None = Field(description="What is missing when it is not connected.")
    settings: dict[str, Any]
    setting_names: list[str]


class PublishSlotChange(BaseModel):
    """Only the fields sent change. Admins only."""

    enabled: bool | None = None
    settings: dict[str, str | list[str] | None] | None = Field(None, description="Non-secret settings of the slot (a page id, a list id, internal test addresses). A null value clears one. Keys never go here.")


class ToolPublishDetailsIn(BaseModel):
    """What the author fills in for the tool (who a mail is to, a subject line). Only the names this tool knows; null or empty clears one."""

    details: dict[str, str | None]


class ToolPublishRefreshed(BaseModel):
    checked: int
    changed: int
