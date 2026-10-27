"""API schemas shared by several modules."""
from __future__ import annotations

import uuid

from pydantic import BaseModel


class PersonRef(BaseModel):
    """A teammate as shown next to a record: an id to link and a name to show."""

    id: uuid.UUID
    name: str
