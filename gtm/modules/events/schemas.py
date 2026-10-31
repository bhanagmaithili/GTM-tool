"""What Settings → Events and the Account page's Events panel exchange."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Role = Literal["sponsor", "exhibitor", "speaker", "attendee_company", "partner"]


class EventContact(BaseModel):
    name: str
    title: str | None = None
    linkedin_url: str | None = None


class Participant(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    domain: str | None = None
    deal_id: uuid.UUID | None = None
    edition_year: int
    role: str
    event_date: str | None = None
    source_url: str | None = None
    matched_on: str | None = None
    matched_text: str | None = None
    confirmed: bool
    segment: str | None = Field(default=None, description="Its segment if it's on the watchlist.")
    owner: PersonRef | None = None
    contacts: list[EventContact] = []


class AccountEvent(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    event: str
    edition_year: int
    role: str
    event_date: str | None = None
    location: str | None = None
    source_url: str | None = None
    confirmed: bool
    beacon_attending: bool
    upcoming: bool


class EventRow(BaseModel):
    id: uuid.UUID
    name: str
    website: str | None = None
    location: str | None = None
    date_start: date | None = None
    date_end: date | None = None
    edition_year: int | None = None
    beacon_attending: bool
    beacon_people: list[PersonRef] = []
    notes: str | None = None
    last_swept_at: UtcDatetime | None = None
    last_run_status: str | None = None
    last_run_error: str | None = None
    sweeping: bool = False
    confirmed_count: int = 0
    unconfirmed_count: int = 0


class EventsOverview(BaseModel):
    can_edit: bool
    weekly_enabled: bool
    schedule_allowed: bool = Field(description="False where scheduled runs don't fire, as on staging.")
    slot_ready: bool = Field(description="Whether the events.participation slot is on and has a Studio ID.")
    connected: bool
    items: list[EventRow]


class EventSettingsChange(BaseModel):
    weekly_enabled: bool


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=200)
    date_start: date | None = None
    date_end: date | None = None
    edition_year: int | None = Field(default=None, ge=2000, le=2100)
    beacon_attending: bool = False
    beacon_people: list[uuid.UUID] = []
    notes: str | None = Field(default=None, max_length=5000)


class EventChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=200)
    date_start: date | None = None
    date_end: date | None = None
    edition_year: int | None = Field(default=None, ge=2000, le=2100)
    beacon_attending: bool | None = None
    beacon_people: list[uuid.UUID] | None = None
    notes: str | None = Field(default=None, max_length=5000)


class SweepStarted(BaseModel):
    run_id: uuid.UUID
