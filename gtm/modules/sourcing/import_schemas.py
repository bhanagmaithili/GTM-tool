"""What the account import sends and shows. No row cap: a list of any length is read, previewed and imported (Rakesh, 24 Nov 2026)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.sourcing.vocabulary import Section

Outcome = Literal["new", "near_duplicate", "returning", "existing", "already_queued", "invalid_domain", "free_mail", "duplicate_in_list", "empty"]


class SourcingImportRowIn(BaseModel):
    company: str = Field(default="", max_length=300)
    domain: str = Field(default="", max_length=300)
    ae: str = Field(default="", max_length=320, description="The AE this company goes to once approved: a work email, or a full name. Left blank, it waits in the backlog as before.")
    sdr: str = Field(default="", max_length=320, description="The SDR, the same way.")


class SourcingImportAccountsIn(BaseModel):
    """The list as rows, or as pasted / uploaded text (a header row names the columns; comma, semicolon, tab or pipe). Both are read the same way."""

    section: Section = Field(description="Whose queue it goes to: the workspace tab the person imports from.")
    rows: list[SourcingImportRowIn] = Field(default_factory=list)
    text: str | None = Field(default=None, max_length=100_000_000)
    filename: str | None = Field(default=None, max_length=300)
    expected: int | None = Field(default=None, description="On import: how many the preview said would be added. A different count now stops the import.")


class SourcingImportLine(BaseModel):
    row: int
    company: str
    domain: str
    outcome: Outcome
    note: str | None = None
    matched_name: str | None = Field(default=None, description="The account or queue row an existing or near-duplicate line matches.")
    ae: str = Field(default="", description="The AE the row will go to, by name; empty when none was given or the one given could not be used (the note says why).")
    sdr: str = Field(default="", description="The SDR the row will go to, by name; empty the same way.")


class SourcingImportPreview(BaseModel):
    rows: int
    will_import: int
    new: int
    near_duplicates: int = Field(description="Imported, flagged: a person decides in the queue.")
    returning: int = Field(description="Imported, linked to the account they came back from.")
    existing: int = Field(description="An account already has the domain or name: skipped.")
    already_queued: int = Field(description="Already in this section's review queue: skipped.")
    invalid: int
    free_mail: int
    duplicates_in_list: int
    empty: int
    queue: str = Field(description="Whose queue they go to, in words.")
    with_owners: int = Field(default=0, description="Rows that will go in with an AE or an SDR from the file.")
    lines: list[SourcingImportLine]


class SourcingImportDone(BaseModel):
    imported: int
    skipped: int
    queue: str
