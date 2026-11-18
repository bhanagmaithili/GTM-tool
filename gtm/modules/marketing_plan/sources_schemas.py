"""Request and response shapes for lead sources and the Conversion section."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

Reaches = Literal["yes", "partly", "no"]


class SourceBody(BaseModel):
    source: str = Field(min_length=1, max_length=200, description="Where the lead comes from.")
    capture_method: str | None = Field(None, max_length=1000, description="How it is captured today.")
    reaches_crm: Reaches = "no"
    attribution_key: str | None = Field(None, max_length=200, description="Maps leads to this source: field=value, e.g. utm_source=linkedin. Blank means not counted yet.")
    note: str | None = Field(None, max_length=1000)


class SourceChange(BaseModel):
    source: str | None = Field(None, min_length=1, max_length=200)
    capture_method: str | None = Field(None, max_length=1000)
    reaches_crm: Reaches | None = None
    attribution_key: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=1000)


class PlanSourceRow(BaseModel):
    id: uuid.UUID
    source: str
    capture_method: str | None
    reaches_crm: Reaches
    attribution_key: str | None
    note: str | None
    leads: int | None = Field(description="Leads from this source in the period; null while no attribution key is mapped.")
    counted_from: str | None = Field(None, description="For a source that is counted from CRM records rather than one lead field (and has no Counted by rule): where its number comes from. Such a source is never 'unmapped'.")


class PlanFunnelStage(BaseModel):
    label: str
    count: int | None = Field(description="Null when nothing is counted for this step yet; the note says why.")
    note: str | None = None


class PlanConversion(BaseModel):
    period_label: str
    sources: list[PlanSourceRow]
    funnel: list[PlanFunnelStage]
    unmapped: int = Field(description="Sources with no attribution key that could be mapped to a lead field, so no count. A source counted from CRM records is not in this number.")
    rule_fields: list[str] = Field(default_factory=list, description="The lead fields a Counted by rule can use.")
    rule_values: dict[str, list[str]] = Field(default_factory=dict, description="For a field with a fixed list of values, those values.")
