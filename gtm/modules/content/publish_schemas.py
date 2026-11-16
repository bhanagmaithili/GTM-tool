from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

PublishState = Literal["none", "publishing", "preview_ready", "promoting", "live", "failed"]


class PublishDetailsIn(BaseModel):
    """Only the fields sent change. Sending null (or empty text) clears the slug, the meta texts or the section."""

    slug: str | None = Field(None, max_length=120, description="The end of the web address. Left empty it follows the title.")
    meta_title: str | None = Field(None, max_length=120)
    meta_description: str | None = Field(None, max_length=320)
    target: str | None = Field(None, max_length=80, description="The website section, from the short list an admin keeps.")


class PublishBlock(BaseModel):
    state: PublishState = Field(description="none: not sent to the website yet. Only a person moves it on, and the website only goes live after Promote.")
    slug: str = Field(description="What the web address will end with: the one set, else made from the title.")
    meta_title: str | None
    meta_description: str | None
    target: str | None
    targets: list[str] = Field(description="The website sections an admin allows.")
    missing: list[str] = Field(description="What still has to be filled in before it can go to the website, in plain words.")
    preview_url: str | None
    live_url: str | None
    note: str | None = Field(description="Why it failed, in plain words.")
    promoted_by: PersonRef | None
    promoted_at: datetime | None
    can_edit_details: bool = Field(description="You may change these details (its author or an admin, before it is with the website, or after a failure).")
    can_promote: bool = Field(description="You may put the previewed piece live (its approver or an admin, never its author unless an admin).")


class PublishTargets(BaseModel):
    targets: list[str] = Field(description="The website sections a page or article can go to.")


class PublishTargetsChange(BaseModel):
    targets: list[str] = Field(max_length=20, description="The whole list, each 1 to 80 characters; an empty list clears it.")
