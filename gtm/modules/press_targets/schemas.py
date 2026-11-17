from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Kind = Literal["analyst", "journalist", "podcast_host", "other"]
Status = Literal["to_pitch", "pitched", "replied", "briefing_booked", "covered", "not_now"]
KINDS: tuple[str, ...] = ("analyst", "journalist", "podcast_host", "other")
STATUSES: tuple[str, ...] = ("to_pitch", "pitched", "replied", "briefing_booked", "covered", "not_now")


class PitchPieceRef(BaseModel):
    """A content piece of kind pitch, shown read-only. Its status and chain belong to Sequences."""

    id: uuid.UUID
    title: str
    status: str


class PressTarget(BaseModel):
    id: uuid.UUID
    name: str
    outlet: str
    kind: Kind
    status: Status
    owner: PersonRef | None
    last_contact_on: date | None
    last_contact_set_by: PersonRef | None = Field(description="Who typed the last-contact date in.")
    last_contact_set_at: datetime | None
    notes: str | None
    pitch_piece: PitchPieceRef | None
    archived: bool
    created_at: datetime
    updated_at: datetime


class PressTargetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="The person.")
    outlet: str = Field(min_length=1, max_length=200, description="The firm or publication.")
    kind: Kind = "other"
    status: Status = "to_pitch"
    owner_id: uuid.UUID | None = Field(None, description="Who owns the relationship; you, when left out.")
    last_contact_on: date | None = None
    notes: str | None = Field(None, max_length=5000)
    content_piece_id: uuid.UUID | None = Field(None, description="A content piece of kind pitch (read-only link).")


class PressTargetChange(BaseModel):
    """Only the fields sent change. An empty value clears an optional one."""

    name: str | None = Field(None, max_length=200)
    outlet: str | None = Field(None, max_length=200)
    kind: Kind | None = None
    status: Status | None = None
    owner_id: uuid.UUID | None = None
    last_contact_on: date | None = None
    notes: str | None = Field(None, max_length=5000)
    content_piece_id: uuid.UUID | None = None


class PressTargetEvent(BaseModel):
    id: uuid.UUID
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class PressImportRow(BaseModel):
    row: int = Field(description="The row number in the file (the header is row 1).")
    name: str
    outlet: str
    action: Literal["create", "skip", "refuse"]
    reason: str | None = None


class PressImportResult(BaseModel):
    dry_run: bool
    create: int
    skip: int
    refuse: int
    rows: list[PressImportRow]
