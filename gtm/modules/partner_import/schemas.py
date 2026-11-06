from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RowIssue(BaseModel):
    row: int = Field(description="The row number in the sheet.")
    kind: Literal["error", "unmatched"] = Field(description="An error stops the import. Unmatched is listed only: a partner-sourced sales deal that matches no sales deal is never created.")
    message: str


class TabDryRun(BaseModel):
    tab: str
    found: bool
    rows: int
    create: int
    update: int
    skipped: int = Field(description="Example rows, left out.")
    issues: list[RowIssue]


class PartnerImportDryRun(BaseModel):
    ready: bool = Field(description="No errors anywhere. A dry run never creates anything: the real import is a separate, confirmed step.")
    tabs: list[TabDryRun]
    new_tags: dict[str, list[str]] = Field(description="Values typed in the sheet that aren't on the tag lists yet; the import would add them.")
    errors: int
    unmatched: int
