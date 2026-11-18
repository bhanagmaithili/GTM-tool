"""Lead feeds: what an admin sets up, what a sender posts, and the feed's health."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

Dedupe = Literal["id_else_email_date", "email_date"]


class FeedBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    channel: str = Field(min_length=1, max_length=160, description="The marketing channel its leads are filed under, e.g. linkedin_ads or other:<text>.")
    key_id: uuid.UUID = Field(description="The integration key the sender uses (Settings > Integrations).")
    sheet_url: str | None = Field(None, max_length=2000, description="The sheet, for reference only.")
    column_map: dict[str, str] = Field(default_factory=dict, description="Lead field -> sheet column. A field left out is found by the usual aliases; unmatched columns are kept as form answers.")
    form: str = Field(min_length=1, max_length=200, description="The form or campaign name its leads carry.")
    dedupe: Dedupe = "id_else_email_date"
    retire_note: str | None = Field(None, max_length=2000, description="When to retire this feed, e.g. when the API is live.")


class FeedChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    channel: str | None = Field(None, min_length=1, max_length=160)
    key_id: uuid.UUID | None = None
    sheet_url: str | None = Field(None, max_length=2000)
    column_map: dict[str, str] | None = None
    form: str | None = Field(None, min_length=1, max_length=200)
    dedupe: Dedupe | None = None
    retire_note: str | None = Field(None, max_length=2000)
    enabled: bool | None = Field(None, description="Off stops the feed and turns its key off; on restores a key the feed itself turned off.")


class Rejected(BaseModel):
    at: UtcDatetime
    row_ref: str | None
    reason: str | None


class FeedHealth(BaseModel):
    last_row_at: UtcDatetime | None
    today: int = Field(description="Rows received today (any outcome).")
    last_7_days: int
    rejected_7_days: int
    rejected: list[Rejected] = Field(description="The latest rejected rows with the reason.")


class Feed(BaseModel):
    id: uuid.UUID
    name: str
    channel: str
    key_id: uuid.UUID
    key_name: str | None
    key_prefix: str | None
    key_revoked: bool
    sheet_url: str | None
    column_map: dict[str, str]
    form: str
    dedupe: str
    retire_note: str | None
    enabled: bool
    health: FeedHealth


class KeyOption(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    revoked: bool


class FeedList(BaseModel):
    feeds: list[Feed]
    keys: list[KeyOption]
    fields: list[str] = Field(description="The lead fields a column can be mapped to.")


class RowsIn(BaseModel):
    rows: list[dict[str, Any]] = Field(min_length=1, max_length=100, description="Each row as {column header: value}.")


class RowsResult(BaseModel):
    received: int
    sent: int = Field(description="New leads waiting in the inbox.")
    duplicates: int
    tests: int
    rejected: int
    results: list[str] = Field(description="Per row, in order: sent, duplicate, test or rejected.")
    errors: list[dict[str, Any]] = Field(default_factory=list, description="Each rejected row's index and reason.")


class Script(BaseModel):
    filename: str
    text: str
