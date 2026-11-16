from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

PassState = Literal["nominated", "approved_by_head_of_sales", "approved_by_rakesh", "arranged", "confirmed_attending", "declined"]


class PassNominate(BaseModel):
    company_id: uuid.UUID | None = None
    prospect_id: uuid.UUID | None = Field(default=None, description="Any existing prospect, not only one on the event's list.")
    person: str | None = Field(default=None, max_length=200, description="The person's name, when no prospect is picked.")
    sponsored: bool = False


class PassStep(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class PassHistoryLine(BaseModel):
    state: PassState
    actor: PersonRef | None = None
    at: UtcDatetime
    note: str | None = None


class EventPass(BaseModel):
    id: uuid.UUID
    person: str
    company_id: uuid.UUID | None = None
    company_name: str | None = None
    prospect_id: uuid.UUID | None = None
    state: PassState
    sponsored: bool
    nominated_by: PersonRef | None = None
    task_id: uuid.UUID | None = None
    history: list[PassHistoryLine]
    can_approve: bool = Field(description="This person may take the pass's next approval step.")
    can_decline: bool = Field(default=False, description="This person may decline this pass: Marketing, or the person who nominated it, while it is not final.")


class PassList(BaseModel):
    event_id: uuid.UUID
    included: int = Field(description="Passes in the package (the event setting).")
    used: int
    left: int
    items: list[EventPass]
    can_nominate: bool = Field(default=False, description="The signed-in user may nominate a person (reps and Marketing).")
    can_arrange: bool = Field(default=False, description="The signed-in user may take Marketing's steps (arranged, confirmed) and decline any pass.")
    can_set_included: bool = Field(default=False, description="The signed-in user may set the passes in the package (marketing and admin-level roles).")
    suggestions: list[dict] = Field(default_factory=list, description="From events.pass_suggestions. Suggestions are never nominated by themselves.")


class PassesIncluded(BaseModel):
    passes_included: int = Field(ge=0, le=1000)
