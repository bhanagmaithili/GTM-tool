"""What Partnerships shows of a partner account (spec 46.4, 46.4a), and what a partner user may change."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

PartnerRole = Literal["sourced", "influenced", "co_sell"]


class PartnerAccountRow(BaseModel):
    id: uuid.UUID = Field(description="The company's id, the same in both workspaces.")
    name: str
    domain: str | None
    ae: PersonRef | None
    sdr: PersonRef | None
    partner_types: list[str]
    tier: str | None
    motion: str | None
    platforms: list[str]
    source: str | None
    status: str | None
    partner_deals: int = Field(description="Its live partner deals.")
    last_touch_at: UtcDatetime | None
    assigned_at: UtcDatetime | None = Field(default=None, description="When the partner AE or SDR was last set to someone new; None when that was before it was recorded, or nobody owns it.")


class PartnerAccountPage(BaseModel):
    items: list[PartnerAccountRow]
    total: int
    limit: int
    offset: int


class PartnerDealRef(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    stage_label: str
    value: Decimal | None
    ae: PersonRef | None


class SourcedSalesDeal(BaseModel):
    """A sales deal this partner brought in or helped with. Only partner users see these on the partner account."""

    id: uuid.UUID
    name: str
    stage_label: str
    role: PartnerRole
    ae: PersonRef | None


class AlsoSales(BaseModel):
    """The line "Also a sales account: AE <name>, deal <stage>", for partner users only."""

    ae: str | None
    deal_stage: str | None


class PartnerAccountRecord(PartnerAccountRow):
    status_reason: str | None
    in_pipeline: bool = Field(False, description="A partner deal is open at Meeting scheduled or later. Derived each time, never stored: it only changes what the Status card says while the account is Active.")
    practice: dict[str, Any] | None
    also_sales: AlsoSales | None = Field(description="Set when Sales works this company too.")
    deals: list[PartnerDealRef]
    sourced_sales_deals: list[SourcedSalesDeal]


class PartnerAccountChange(BaseModel):
    """Only what's sent changes. Owners must be on the partnerships team; tags must be on their lists."""

    ae_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None
    clear_ae: bool = False
    clear_sdr: bool = False
    partner_types: list[str] | None = Field(None, max_length=10)
    platforms: list[str] | None = Field(None, max_length=20)
    tier: str | None = None
    motion: str | None = None
    source: str | None = None
    status: str | None = Field(None, max_length=32)
    status_reason: str | None = Field(None, max_length=2_000)


class SalesDealLink(BaseModel):
    deal_id: uuid.UUID
    role: PartnerRole


class PartnerPerson(BaseModel):
    id: uuid.UUID
    name: str
    role: str


class SalesDealOption(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    partner: str | None = Field(description="The partner already named on it, if any.")


class RouteToPartnerships(BaseModel):
    company_id: uuid.UUID


class RouteResult(BaseModel):
    routed: bool
    message: str


class PartnerContact(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    status: str | None = Field(description="The prospect's own status (pending_review, ready, rejected...).")
    linkedin_status: str | None
    last_contact_at: UtcDatetime | None = Field(description="Their last LinkedIn touch.")
    linkedin_url: str | None = None
    email: str | None = None
    email_status: str = "unknown"
    email_grade: str | None = None
    email_sendable: bool = Field(False, description="A campaign may email this address (same rule as the Sales People list).")
    phone: str | None = None
    phone_type: str | None = None
    phone_status: str = "unknown"
    do_not_contact: bool = False
    timezone: str | None = None
    timezone_source: str | None = None


class PartnerActivityLine(BaseModel):
    at: UtcDatetime
    kind: str
    person: str | None
    summary: str = Field(description="What it was, in a line (the first 240 characters of a message).")


class BulkPartnerChange(BaseModel):
    company_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    ae_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None
    status: str | None = Field(None, max_length=32)
    status_reason: str | None = Field(None, max_length=2_000)


class BulkPartnerResult(BaseModel):
    changed: int
    failed: list[str] = Field(default_factory=list, description="Accounts that couldn't take the change, with why.")


class NewPartnerAccount(BaseModel):
    """A partner account added by hand: the company (found by its domain, else made) and its Partnerships row. The tags must be on their lists."""

    name: str = Field(min_length=1, max_length=200)
    domain: str = Field(min_length=3, max_length=200, description="The company's website domain, e.g. infosys.com. A company with this domain already in the CRM is used as is.")
    ae_id: uuid.UUID = Field(description="The partner AE: someone who works in Partnerships.")
    sdr_id: uuid.UUID | None = Field(None, description="The partner SDR; empty takes Settings' default SDR for partner accounts.")
    partner_types: list[str] = Field(default_factory=list, max_length=10)
    platforms: list[str] = Field(default_factory=list, max_length=20)
    tier: str | None = None
    motion: str | None = None
    source: str | None = None


class ImportRowRefused(BaseModel):
    row: int = Field(description="The row's number in the file, counting the header as row 1.")
    name: str
    reason: str


class PartnerImportResult(BaseModel):
    created: int = Field(description="Partner accounts made (the company too, when the CRM had none with that domain).")
    already: int = Field(description="Rows skipped because that company is already a partner account.")
    refused: list[ImportRowRefused]
