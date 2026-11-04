from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EmployeeRange = Literal["1,10", "11,50", "51,200", "201,500", "501,1000", "1001,5000", "5001,10000", "10001,1000000"]


class SourceInfo(BaseModel):
    name: str
    is_demo: bool


class CompanySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keywords: list[str] = Field(default_factory=list, max_length=20)
    locations: list[str] = Field(default_factory=list, max_length=20)
    employee_ranges: list[EmployeeRange] = Field(default_factory=list)
    name: str | None = Field(default=None, max_length=120)
    page: int = Field(default=1, ge=1, le=500)
    per_page: int = Field(default=25, ge=1, le=100)


class CompanyCandidateRead(BaseModel):
    name: str
    domain: str
    website: str | None
    linkedin_url: str | None
    founded_year: int | None
    source_id: str | None
    account_id: uuid.UUID | None = Field(description="Set when an account with this domain already exists.")


class CompanySearchResult(BaseModel):
    source: SourceInfo
    items: list[CompanyCandidateRead]
    total: int
    page: int
    per_page: int


class CompanyToAdd(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    domain: str = Field(min_length=3, max_length=253)
    website: str | None = None
    linkedin_url: str | None = None
    source_id: str | None = None


class AddCompaniesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    companies: list[CompanyToAdd] = Field(min_length=1, max_length=100)
    enrich: bool = True


class AddCompaniesResult(BaseModel):
    created: int
    skipped_existing: int
    account_ids: list[uuid.UUID]
    enrichment_run_ids: list[uuid.UUID]


class BulkEnrichRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class BulkEnrichResult(BaseModel):
    queued: int
    skipped: int = Field(description="Accounts you can't edit, that don't exist, or that are already enriching.")
    run_ids: list[uuid.UUID]


class EnrichmentRunRead(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID | None
    prospect_id: uuid.UUID | None = None
    status: str
    source: str
    fields_updated: list[str]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


Seniority = Literal["owner", "founder", "c_suite", "partner", "vp", "head", "director", "manager", "senior", "entry", "intern"]


class PeopleSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID = Field(description="Search the people at this account's domains.")
    titles: list[str] = Field(default_factory=list, max_length=20)
    seniorities: list[Seniority] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list, max_length=20)
    keywords: str | None = Field(default=None, max_length=120)
    page: int = Field(default=1, ge=1, le=500)
    per_page: int = Field(default=25, ge=1, le=100)


class PersonCandidateRead(BaseModel):
    source_id: str
    first_name: str
    last_name: str = Field(description="Masked by the provider until the person is added.")
    title: str | None
    organization: str | None
    has_email: bool
    has_phone: bool
    prospect_id: uuid.UUID | None = Field(description="Set when this person is already a prospect.")


class PeopleSearchResult(BaseModel):
    source: SourceInfo
    items: list[PersonCandidateRead]
    total: int
    page: int
    per_page: int


class AddPeopleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    source_ids: list[str] = Field(min_length=1, max_length=50)


class AddPeopleResult(BaseModel):
    created: int
    skipped: int = Field(description="Already prospects, or missing a name.")
    not_found: int = Field(description="The provider couldn't reveal them.")
    prospect_ids: list[uuid.UUID]


class BulkProspectEnrichRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prospect_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class PhoneLookupsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prospect_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class PhoneLookup(BaseModel):
    """Someone a call queue skips because they have no number, and what their last lookup found."""

    prospect_id: uuid.UUID
    state: Literal["never", "looking", "not_found", "failed"] = Field(description="never: not looked up. looking: a lookup is under way. not_found: the last one found no number. failed: it didn't run.")
    looked_up_at: datetime | None = None


class PhoneNotFound(BaseModel):
    """One row of the "Phone number not found" queue, for admins and the Head of Sales."""

    prospect_id: uuid.UUID
    name: str
    title: str | None
    account_id: uuid.UUID | None
    account: str | None
    ae: str | None
    sdr: str | None
    looked_up_at: datetime | None
    looked_up_by: str | None
