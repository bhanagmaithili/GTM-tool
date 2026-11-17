"""A Website fix made from an audit finding: what the piece shows about it."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class FindingBlock(BaseModel):
    id: uuid.UUID
    title: str
    detail: str | None
    url: str | None = Field(description="The page the finding is about, when it is a web address.")
    status: Literal["open", "fixed", "dismissed", "unknown"] = Field(description="What the finding is now: open, fixed (a later audit no longer shows it), dismissed, or unknown when the audits cannot be read.")
    severity: str | None
    resolved_by_audit: bool = Field(description="True when the audit closed this piece because the finding went away; the piece is kept, with a note in its history.")


class FromFinding(BaseModel):
    finding_id: uuid.UUID = Field(description="The audit finding to make a Website fix from. Asking twice for the same open finding returns the same piece.")
