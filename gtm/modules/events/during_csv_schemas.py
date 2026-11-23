"""Shapes of the booth capture CSV upload (feedback item 6): what a dry run says about each row, and the totals."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal["new", "repeat_in_file", "already_event_lead", "invalid"]


class CsvLine(BaseModel):
    row: int = Field(description="The row as it is in the file (the header is row 1).")
    outcome: Outcome
    person: str | None = None
    email: str | None = None
    company: str | None = None
    note: str | None = Field(None, description="Why a row is skipped, or what it matches.")
    account: str | None = Field(None, description="The existing account it matches: it gets the event's tag.")
    contact: str | None = Field(None, description="The existing person (contact) it matches: they get the event's tag.")


class CsvUploadResult(BaseModel):
    event: str
    dry_run: bool
    rows: int
    new: int = Field(0, description="Rows that would be (or were) added as event leads.")
    repeat_in_file: int = Field(0, description="Rows repeating an earlier row of the same file: skipped.")
    already_event_lead: int = Field(0, description="People already an event lead (here or at another event): skipped, never created twice.")
    invalid: int = Field(0, description="Rows that cannot be taken, with the reason on each.")
    matches_account: int = Field(0, description="Rows whose company is an existing account (new ones and already-leads alike).")
    matches_contact: int = Field(0, description="Rows whose person is an existing contact.")
    tag: str = Field("", description="The tag, named after the event, that matching accounts and contacts get.")
    tagged_accounts: int = 0
    tagged_contacts: int = 0
    lines: list[CsvLine] = Field([], description="Every row's outcome, up to the first 500 rows.")
    lines_shown_of: int = 0
    columns_read: dict[str, str] = {}
    ignored_columns: list[str] = Field([], description="Columns of the file this upload does not use.")
    message: str | None = None
