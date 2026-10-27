"""API schemas shared by several modules."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class PersonRef(BaseModel):
    """A teammate as shown next to a record: an id to link and a name to show."""

    id: uuid.UUID
    name: str


class FieldSource(BaseModel):
    """Where a field's current value came from, and when it was set."""

    source: str = Field(description='"manual", "import", or a data provider such as "apollo"')
    at: UtcDatetime | None = None


class HistoryEntry(BaseModel):
    """One change to a record: who, when, and each field's before and after."""

    occurred_at: UtcDatetime
    actor: PersonRef | None
    kind: Literal["created", "changed", "deleted", "status"]
    changes: dict[str, dict[str, object]] = {}
    reason: str | None = None
