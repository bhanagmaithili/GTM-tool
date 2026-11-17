from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ClickKind = Literal["copy", "shared"]
ItemStatus = Literal["live", "archived"]


class ShareKitItem(BaseModel):
    id: uuid.UUID
    title: str
    text: str
    link: str | None = Field(None, description="The address before anyone's tracking is added.")
    my_link: str | None = Field(None, description="The same address with the viewer's own tracking (utm_source, utm_medium, utm_campaign, utm_content ending -by-<name>).")
    campaign: str | None = None
    status: ItemStatus
    piece_id: uuid.UUID | None = None
    i_shared: bool = False
    chat_posted_at: datetime | None = None
    chat_space_name: str | None = None
    created_at: datetime
    can_change: bool = False


class ShareKitPage(BaseModel):
    items: list[ShareKitItem]
    can_edit: bool = Field(description="Marketing people (and admins) add, change and archive items; everyone else only reads and copies.")
    chat_space_name: str | None = Field(None, description="The named Chat space the kit is posted to (marketing only).")


class ShareKitCreate(BaseModel):
    piece_id: uuid.UUID = Field(description="An approved (or posted) content piece; its text and link fill the item unless given here.")
    title: str | None = Field(None, max_length=300)
    text: str | None = None
    link: str | None = None
    campaign: str | None = Field(None, max_length=120)


class ShareKitChange(BaseModel):
    title: str | None = Field(None, max_length=300)
    text: str | None = None
    link: str | None = None
    campaign: str | None = Field(None, max_length=120)
    status: ItemStatus | None = None


class ClickBody(BaseModel):
    kind: ClickKind = Field(description="copy: pressed a Copy button; shared: pressed I shared it (counted once per person per item).")


class TeamCount(BaseModel):
    team: str
    label: str
    copies: int
    shared_people: int


class ItemTally(BaseModel):
    item_id: uuid.UUID
    title: str
    copies: int
    shared_people: int
    teams: list[TeamCount]


class ShareKitSummary(BaseModel):
    items: list[ItemTally]
    teams: list[TeamCount]


class ShareKitSettings(BaseModel):
    chat_space_name: str | None = Field(None, description="The name of a Chat space set up in Settings > Notifications.")


class ChatPostBody(BaseModel):
    again: bool = Field(False, description="Post it again although it was posted before.")


class ChatPostResult(BaseModel):
    posted: bool
    space: str
    item: ShareKitItem
