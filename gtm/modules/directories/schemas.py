"""Directory listings as the API shows them. Names start with Directory: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Side = Literal["marketing", "partnerships", "both"]
ListingStatus = Literal["not_listed", "drafting", "in_review", "posted", "live_checked_failed"]


class DirectoryPiece(BaseModel):
    """The content piece (kind listing) behind a listing, with where it is in its approval chain."""

    id: uuid.UUID
    status: str = Field(description="draft, in_review, sent_back, approved or posted.")
    step: str | None = Field(description="'Step 1 of 2: Vinay' while it is in review; empty when its kind has no chain.")
    waiting_on: PersonRef | None
    posted_at: datetime | None


class DirectoryListing(BaseModel):
    id: uuid.UUID
    name: str
    listing_url: str | None
    destination_url: str | None = Field(description="Our page the listing sends people to; the tracked link is made from it.")
    tracked_link: str | None = Field(description="destination_url with the listing's utm values; empty until a destination is set.")
    utm_source: str | None
    utm_medium: str | None
    utm_campaign: str | None
    utm_content: str | None
    side: Side
    owner: PersonRef | None
    status: ListingStatus
    notes: str | None
    asset_id: uuid.UUID | None
    piece: DirectoryPiece | None
    posted_at: datetime | None
    last_check_at: datetime | None
    last_check_ok: bool | None
    check_failed_at: datetime | None = Field(description="When a check last failed. A failed check never un-posts a listing.")
    last_check_note: str | None
    archived: bool
    created_at: datetime
    updated_at: datetime


class DirectoryEvent(BaseModel):
    id: uuid.UUID
    kind: str
    by: PersonRef | None = Field(description="Empty when the CRM did it (the weekly live check).")
    body: str | None
    created_at: datetime


class DirectoryListingDetail(DirectoryListing):
    events: list[DirectoryEvent]


class DirectoryListingCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    listing_url: str | None = Field(None, max_length=2000)
    destination_url: str | None = Field(None, max_length=2000)
    side: Side = "marketing"
    owner_id: uuid.UUID | None = Field(None, description="Who owns it; you, when left out.")
    status: ListingStatus = "not_listed"
    notes: str | None = Field(None, max_length=5000)


class DirectoryListingChange(BaseModel):
    """Only the fields sent change. An empty text clears an optional one. Setting the status to posted needs the listing address and follows Mark as posted."""

    name: str | None = Field(None, max_length=200)
    listing_url: str | None = Field(None, max_length=2000)
    destination_url: str | None = Field(None, max_length=2000)
    side: Side | None = None
    owner_id: uuid.UUID | None = None
    status: ListingStatus | None = None
    notes: str | None = Field(None, max_length=5000)
    archived: bool | None = Field(None, description="True archives the row (hidden, history kept); false brings it back.")


class DirectoryMarkPosted(BaseModel):
    url: str | None = Field(None, max_length=2000, description="Where the listing is live; the saved listing address when left out.")


class DirectoryReferral(BaseModel):
    listing_id: uuid.UUID
    name: str
    status: str
    utm_content: str | None
    leads: int
    sessions: int | None = Field(description="Website sessions from the listing's tracked link, from the metric store; empty when none were loaded for it.")


class DirectoryReferrals(BaseModel):
    since: date
    until: date
    items: list[DirectoryReferral]
    total_leads: int
    total_sessions: int
    other_leads: int = Field(description="Leads tagged as coming from a directory but matching no listing row.")
