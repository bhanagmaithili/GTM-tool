from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

Issue = Literal["no_owner", "no_ae", "no_sdr", "deal_owner_differs", "deal_sdr_differs"]
Side = Literal["sales", "partner"]


class HealthRow(BaseModel):
    account_id: uuid.UUID
    account_name: str
    side: Side
    issue: Issue
    issue_label: str
    ae_name: str | None = None
    sdr_name: str | None = None
    deal_id: uuid.UUID | None = None
    deal_name: str | None = None
    stage: str | None = None
    deal_owner_name: str | None = None
    deal_sdr_name: str | None = None
    suggested_fix: str = ""
    link: str
    info: bool = Field(False, description="Shown for information only: not counted and not in the daily message.")


class HealthCounts(BaseModel):
    accounts: int = Field(0, description="Accounts that need an owner, an AE or an SDR (information rows left out).")
    deals: int = Field(0, description="Open deals whose owner or SDR differs from their account's.")
    by_issue: dict[str, int] = Field(default_factory=dict)


class OwnershipHealth(BaseModel):
    rows: list[HealthRow]
    counts: HealthCounts
    deals_without_account: int = Field(0, description="Open deals with no account: a note, not a flag.")
    switch_on: bool = Field(False, description="Whether the daily bell and task are on. The list is here either way.")
