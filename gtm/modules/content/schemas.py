from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Kind = Literal["post", "newsletter", "page", "case_study", "ad_copy", "review_ask", "other"]
Status = Literal["draft", "in_review", "sent_back", "approved", "posted"]
Scope = Literal["mine", "approving", "authored", "all"]


class ContentPieceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    kind: Kind = "post"
    body: str = Field("", max_length=20000, description="The draft text.")
    link: str | None = Field(None, max_length=2000, description="Where the draft lives, if it is not pasted here.")
    channel: str | None = Field(None, max_length=120)
    program: str | None = Field(None, max_length=80)
    approver_id: uuid.UUID | None = Field(None, description="Who approves it; needed before it can be sent for review.")


class ContentPieceChange(BaseModel):
    """Only the fields sent change. Sending null (or an empty text) clears channel, program, link and approver."""

    title: str | None = Field(None, max_length=300)
    kind: Kind | None = None
    body: str | None = Field(None, max_length=20000)
    link: str | None = Field(None, max_length=2000)
    channel: str | None = Field(None, max_length=120)
    program: str | None = Field(None, max_length=80)
    approver_id: uuid.UUID | None = None


class Say(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class ContentPieceEvent(BaseModel):
    id: uuid.UUID
    kind: Literal["created", "edited", "comment", "submitted", "sent_back", "approved"]
    by: PersonRef | None
    body: str | None
    created_at: datetime


class ContentPiece(BaseModel):
    id: uuid.UUID
    kind: Kind
    title: str
    channel: str | None
    program: str | None
    body: str
    link: str | None
    status: Status
    author: PersonRef | None
    owner: PersonRef | None = Field(description="Who it is waiting on now.")
    approver: PersonRef | None
    approved_at: datetime | None
    posted_url: str | None
    posted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    can_edit: bool = Field(description="You may change the draft (its author or an admin, while it is a draft or sent back).")
    can_submit: bool = Field(description="You may send it for review.")
    can_review: bool = Field(description="You may approve it or send it back (its approver or an admin, while it is in review).")


class ContentPieceDetail(ContentPiece):
    events: list[ContentPieceEvent]


class ContentPieceCounts(BaseModel):
    waiting_on_me: int
    approving: int
