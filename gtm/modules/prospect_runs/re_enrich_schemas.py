"""A campaign's People tab: who is missing a phone or a LinkedIn address, and the admin's Re-enrich."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Field_ = Literal["phone", "linkedin"]


class MissingData(BaseModel):
    people: int = Field(description="People still in the campaign (running, paused or waiting), not do-not-contact or rejected.")
    phone: int
    linkedin: int
    can_re_enrich: bool = Field(description="Admins only.")


class ReEnrichBody(BaseModel):
    fields: list[Field_] = Field(default_factory=lambda: ["phone", "linkedin"], min_length=1)


class ReEnrichPlan(BaseModel):
    """What Re-enrich would do, before anything is asked or spent."""

    people: int = Field(description="Missing what was picked.")
    asked: int = Field(description="Who would be looked up.")
    not_asked: int
    not_asked_why: dict[str, int] = Field(default_factory=dict)
    phones: int
    linkedins: int
    emails: int
    apollo_credits_worst_case: int
    batches: int
    apollo_on: bool
    studio_ready: bool
    note: str | None = None


class ReEnrichStarted(BaseModel):
    job_id: str
    asked: int
    batches: int


class ReEnrichStatus(BaseModel):
    """The latest Re-enrich on this campaign; none yet has job_id null."""

    job_id: str | None = None
    running: bool = False
    started_at: str | None = None
    started_by: str | None = None
    asked: int = 0
    batches: int = 0
    batches_done: int = 0
    phone_found: int = 0
    linkedin_found: int = 0
    phone_missing: int = 0
    linkedin_missing: int = 0
    stopped: str | None = None
