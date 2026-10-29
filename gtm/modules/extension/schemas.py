"""What the extension shows on a page: the prospect or account it's about, who works it, and where its deal is."""
from __future__ import annotations

from pydantic import BaseModel, Field

from gtm.modules.accounts.schemas import AccountListItem
from gtm.modules.marketing.schemas import LiveDeal
from gtm.modules.prospects.schemas import ProspectListItem
from gtm.platform.schemas import PersonRef


class CompanyCard(BaseModel):
    account: AccountListItem
    deal: LiveDeal | None = Field(description="The deal moved most recently, if any.")
    team: list[PersonRef] = Field(description="Everyone working the account: its AE and SDR, then whoever owns its prospects.")


class PersonLookup(BaseModel):
    prospect: ProspectListItem | None = Field(description="The prospect with this LinkedIn profile.")
    possible: list[ProspectListItem] = Field(description="No profile match: prospects with the same name, at the same company first.")
    company: CompanyCard | None = Field(description="Their account: the prospect's, or the company named on the profile.")


class CompanyLookup(BaseModel):
    company: CompanyCard | None
    possible: list[CompanyCard] = Field(description="No domain match: accounts with the same name.")
