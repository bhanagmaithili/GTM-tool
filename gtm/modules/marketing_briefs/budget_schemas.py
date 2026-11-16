"""Campaign spend and budget moves as the API shows them. Names start with MarketingSpend / MarketingBudgetMove (schema names are global in the OpenAPI document)."""
from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class MarketingSpendRow(BaseModel):
    campaign_id: uuid.UUID
    name: str
    currency: str
    budget_cap: Decimal | None
    spent: Decimal | None = Field(description="Ad spend in the campaign's currency from the ad exports; null when no export row matches or only other currencies do.")
    remaining: Decimal | None = Field(description="Cap minus spent; negative when over. Null when there is no cap or no comparable spend.")
    percent_used: float | None
    over_cap: bool
    other_currencies: list[str] = Field(description="Currencies of matching rows that are not the campaign's; never added in.")
    matched_rows: int
    latest_export_to: str | None = Field(description="The latest date the matching rows cover.")


class MarketingSpendList(BaseModel):
    items: list[MarketingSpendRow]
    rule: str = Field(description="How ad rows are matched to a campaign.")


class MarketingBudgetMoveWrite(BaseModel):
    from_campaign_id: uuid.UUID
    to_campaign_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    reason: str | None = Field(None, max_length=2000)


class MarketingBudgetMove(BaseModel):
    id: uuid.UUID
    from_campaign_id: uuid.UUID
    from_name: str
    to_campaign_id: uuid.UUID
    to_name: str
    amount: Decimal
    currency: str
    reason: str | None
    status: str
    proposed_by_id: uuid.UUID | None
    decided_at: UtcDatetime | None
    created_at: UtcDatetime


class MarketingBudgetMoveList(BaseModel):
    items: list[MarketingBudgetMove]
