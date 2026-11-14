"""The shapes for taking several people out of a sequence, or moving them to another one."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class PeopleBulkIn(BaseModel):
    enrollment_ids: list[uuid.UUID] = Field(min_length=1, max_length=500, description="The people ticked on the People tab, by their enrollment in this sequence.")


class PeopleMoveIn(PeopleBulkIn):
    to_sequence_id: uuid.UUID = Field(description="A live sequence of the same workspace that takes new people.")


class PeopleLeft(BaseModel):
    prospect_id: uuid.UUID
    name: str
    reason: str = Field(description="Why they stay where they are, in plain words.")


class PeopleBulkResult(BaseModel):
    done: int = Field(description="How many were taken out, or moved.")
    queued: int = Field(0, description="Of those moved, how many wait for room in the rep's day before step 1.")
    left: list[PeopleLeft] = Field(default_factory=list, description="Who wasn't changed, and why. They stay in this sequence as they were.")
    to_sequence: str | None = Field(None, description="The sequence they moved to.")
