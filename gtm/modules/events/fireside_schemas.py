from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class FiresideChampion(BaseModel):
    contact_id: uuid.UUID
    name: str
    title: str | None = None
    email: str | None = None


class FiresideAccount(BaseModel):
    account_id: uuid.UUID
    account: str
    why: list[str] = Field(description="Why this account is on the list: 'Reference permission granted' (what the customer agreed to) and/or 'Tier 1'.")
    permission_expires_on: date | None = None
    champions: list[FiresideChampion] = Field(description="People at the account marked as a champion; empty when none is marked yet.")


class FiresideChampions(BaseModel):
    event_id: uuid.UUID
    accounts: list[FiresideAccount]
    note: str


class EventSignup(BaseModel):
    id: uuid.UUID
    name: str | None = None
    email: str | None = None
    company: str | None = None
    title: str | None = None
    lead_id: uuid.UUID | None = None
    created_at: datetime


class EventSignups(BaseModel):
    event_id: uuid.UUID
    form_key: str | None = Field(description="The website form whose submissions register people on this event; null until one is set.")
    signups: list[EventSignup]


class SignupFormBody(BaseModel):
    form_key: str | None = Field(None, description="A form from Settings, Website forms; null or empty clears it.")
