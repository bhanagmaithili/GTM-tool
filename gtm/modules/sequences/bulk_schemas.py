"""The shapes for taking several people out of a sequence, or moving them to another one."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.modules.sequences.schemas import EnrollOverride


class PeopleBulkIn(BaseModel):
    enrollment_ids: list[uuid.UUID] = Field(min_length=1, max_length=500, description="The people ticked on the People tab, by their enrollment in this sequence.")


class PeopleMoveIn(PeopleBulkIn):
    to_sequence_id: uuid.UUID = Field(description="A live sequence of the same workspace that takes new people.")
    overrides: list[EnrollOverride] = Field(default_factory=list, max_length=5000, description="People to move past a blocker the other sequence holds them on, each with a reason, as when adding someone (20 Nov 2026). Only whoever may override it can; the reason goes on their timeline and in the access log.")


class PeopleLeft(BaseModel):
    prospect_id: uuid.UUID
    name: str
    reason: str = Field(description="Why they stay where they are, in plain words.")
    blockers: list[str] = Field(default_factory=list, description="On a move: every judgement call holding them back, the first being the one in reason. Empty when it is something nobody can override.")
    also: list[str] = Field(default_factory=list, description="The reasons after the first, which an override lets them past too.")
    can_override: bool = Field(False, description="You may move them past it, with a reason.")


class PeopleBulkResult(BaseModel):
    done: int = Field(description="How many were taken out, or moved.")
    queued: int = Field(0, description="Of those moved, how many wait for room in the rep's day before step 1.")
    left: list[PeopleLeft] = Field(default_factory=list, description="Who wasn't changed, and why. They stay in this sequence as they were.")
    to_sequence: str | None = Field(None, description="The sequence they moved to.")
