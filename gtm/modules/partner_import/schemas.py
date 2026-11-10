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


class MergeLine(BaseModel):
    tab: str
    row: int = Field(description="The row number in the sheet.")
    what: str = Field(description="The sheet row, in words.")
    into: str = Field(description="The existing record, or the earlier sheet row, it merges into.")
    basis: str = Field(description="How they were matched: domain, deal name, email, LinkedIn, or the same name on one partner.")
    fills: list[str] = Field(default_factory=list, description="Fields empty on the existing record that the sheet would fill.")
    keeps: list[str] = Field(default_factory=list, description="Fields where the sheet differs and the existing value stays.")
    unsure: str = Field(default="", description="Why a person should look at this one. Empty when it is clear.")


class PartnerImportDryRun(BaseModel):
    ready: bool = Field(description="No errors anywhere. A dry run never creates anything: the real import is a separate, confirmed step.")
    tabs: list[TabDryRun]
    new_tags: dict[str, list[str]] = Field(description="Values typed in the sheet that aren't on the tag lists yet; the import would add them.")
    errors: int
    unmatched: int
    merges: list[MergeLine] = Field(default_factory=list, description="Every row that merges into something that exists or into an earlier row, and the cases to look at.")
