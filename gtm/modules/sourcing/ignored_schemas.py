"""The Ignored view's rows and Un-ignore (sourcing/ignored.py)."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field

from gtm.modules.sourcing.schemas import AccountIds
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class UnignoreAccounts(AccountIds):
    note: str | None = Field(default=None, max_length=2000, description="Why it's back: added to the account's thread with who and when.")


class IgnoredRow(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID | None = None
    company_name: str
    domain: str
    motion: str
    reason: str = Field(description="not_a_fit, review_later, duplicate, agency_low_fit, routed_to_partnerships, or other (anything else, or none).")
    ignored_by: PersonRef | None = None
    ignored_at: UtcDatetime | None = None
    review_after: date | None = Field(None, description="When it comes back to research by itself; none for duplicate and other.")
    note: str | None = Field(None, description="The latest written note on its thread: usually why it was set aside.")
    note_by: str | None = None


class IgnoredCounts(BaseModel):
    by_reason: dict[str, int] = Field(description="Under the other filters.")
    by_motion: dict[str, int] = Field(description="Under the other filters.")
    all: int = Field(description="Every ignored account in the section, whatever the filters.")


class IgnoredPage(BaseModel):
    items: list[IgnoredRow]
    total: int
    limit: int
    offset: int
    counts: IgnoredCounts
