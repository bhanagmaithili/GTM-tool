"""Accounts a rep owns that have no campaign yet (Rakesh, 10 Nov 2026): the count behind My day's "Accounts with no campaign" card.

"No campaign" is the Accounts list's own rule (outreach=idle for Sales, no_campaign for Partnerships): nobody at the account was ever enrolled, and it isn't
Not a fit, held or on a live deal. Split in two because the next move differs: no prospects yet means Find prospects, prospects but nobody enrolled means Start a campaign.
Reads only.
"""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo
from gtm.modules.partner_accounts import reads as partner_reads
from gtm.platform import workspace


class NoCampaign(BaseModel):
    workspace: str
    none_yet: int = Field(description="Accounts of theirs with no prospects at all yet: find prospects.")
    not_enrolled: int = Field(description="Accounts of theirs with prospects but nobody in a campaign: start one.")


async def for_rep(session: AsyncSession, rep: uuid.UUID) -> NoCampaign:
    if workspace.current(session) == workspace.PARTNER:
        return NoCampaign(
            workspace=workspace.PARTNER,
            none_yet=await partner_reads.no_campaign_count(session, rep, has_prospects=False),
            not_enrolled=await partner_reads.no_campaign_count(session, rep, has_prospects=True),
        )
    if workspace.current(session) == workspace.MARKETING:
        return NoCampaign(workspace=workspace.MARKETING, none_yet=0, not_enrolled=0)  # Marketing owns programs, not accounts' outreach (D5)
    count = lambda **bounds: repo.list_page(session, repo.AccountFilters(mine_for=rep, outreach="idle", **bounds), "recent", 1, 0)  # noqa: E731
    return NoCampaign(workspace=workspace.SALES, none_yet=(await count(prospects_max=0))[1], not_enrolled=(await count(prospects_min=1))[1])
