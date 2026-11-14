"""The Data room as the page and Zippy see it."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from gtm.modules.library.links import web
from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Scope = Literal["sales", "partner", "shared"]
Motion = Literal["M1", "M2", "M3", "M4", "M5"]
Kind = Literal["doc", "slides", "sheet", "form", "pdf", "video", "folder", "file", "link"]


class LibraryItem(BaseModel):
    id: uuid.UUID
    title: str
    url: str = Field(description="The link as it was added: what Open and Copy link use.")
    preview_url: str | None = Field(description="The embeddable form of the link, or null when it can't be shown in the page.")
    kind: Kind
    thumbnail_url: str | None = Field(description="The picture set on the item, or one worked out from the link.")
    category: str
    description: str | None
    stages: list[str] = Field(description="Pipeline stage ids the item is for.")
    tags: list[str]
    internal: bool = Field(description="Kept out of anything sent to a customer.")
    pinned: bool
    scope: Scope = Field(description="Who sees it: Sales, Partnerships, or both (shared).")
    motion: Motion | None = Field(description="The motion it is for. M3 and M5 are Partnerships', the others Sales'.")
    from_drive: bool = Field(description="Made by the Partnerships folder sync rather than pasted by a person.")
    uses: int = Field(description="Times it was opened or its link copied.")
    last_used_at: UtcDatetime | None
    created_by: PersonRef | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class LibraryStage(BaseModel):
    id: str
    label: str
    group: str


class Library(BaseModel):
    items: list[LibraryItem]
    categories: list[PicklistOption] = Field(description="The workspace's categories, in tab order.")
    stages: list[LibraryStage] = Field(description="The pipeline's stages, for tagging and filtering.")


class ItemFields(BaseModel):
    """What can be set on an item. On an edit, only the fields sent change; null clears the description or thumbnail."""

    title: str | None = Field(None, min_length=1, max_length=200)
    url: str | None = Field(None, max_length=2000)
    category: str | None = Field(None, max_length=60)
    description: str | None = Field(None, max_length=2000)
    stages: list[str] | None = Field(None, max_length=30)
    tags: list[str] | None = Field(None, max_length=20)
    internal: bool | None = None
    pinned: bool | None = None
    thumbnail_url: str | None = Field(None, max_length=2000)
    scope: Scope | None = Field(None, description="Who sees it. A motion, when set, decides the side instead.")
    motion: Motion | None = Field(None, description="Send null to clear it.")

    @field_validator("url")
    @classmethod
    def check_link(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not web(value):
            raise ValueError("Paste a full web link, starting with https://")
        return value

    @field_validator("thumbnail_url")
    @classmethod
    def check_picture(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value is not None and not web(value):
            raise ValueError("The picture needs a full web link, starting with https://")
        return value

    @field_validator("title", "description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        # Before the length checks, so a title of spaces counts as empty.
        return value.strip() if isinstance(value, str) else value

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        seen: dict[str, str] = {}
        for value in values:
            value = " ".join(value.split())[:40]
            if value and value.lower() not in seen:
                seen[value.lower()] = value
        return list(seen.values())


class ItemCreate(ItemFields):
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(max_length=2000)
    category: str = Field(max_length=60)


class LinkInfo(BaseModel):
    kind: Kind
    preview_url: str | None
    thumbnail_url: str | None
    category: str | None = Field(description="The category this kind of link usually goes in, when the workspace has it.")
