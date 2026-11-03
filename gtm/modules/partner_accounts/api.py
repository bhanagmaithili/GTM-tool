"""Partnerships > Accounts (spec 46.4): only people who work in Partnerships open these (46.1)."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from gtm.modules.partner_accounts import reads, writes
from gtm.modules.partner_accounts.schemas import PartnerAccountChange, PartnerAccountPage, PartnerAccountRecord, PartnerPerson, SalesDealLink, SalesDealOption
from gtm.platform.auth import require_capability
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive
from gtm.platform.workspace import CAPABILITY

router = APIRouter(prefix="/partner-accounts", tags=["partner-accounts"], dependencies=[require_capability(CAPABILITY)])
Many = Annotated[list[str] | None, Query()]


@router.get("", response_model=PartnerAccountPage)
async def list_partner_accounts(
    session: DbSession, q: str | None = None, ae: Many = None, sdr: Many = None, partner_type: Many = None, platform: Many = None, tier: Many = None,
    motion: Many = None, source: Many = None, status: Many = None, sort: Literal["name", "last_touch"] = "name",
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> PartnerAccountPage:  # fmt: skip
    """The partner accounts, with every tag filterable (46.4a)."""
    filters = reads.Filters(
        q=q, ae_ids=tuple(uuid.UUID(v) for v in ae or []), sdr_ids=tuple(uuid.UUID(v) for v in sdr or []), partner_types=tuple(partner_type or []),
        platforms=tuple(platform or []), tiers=tuple(tier or []), motions=tuple(motion or []), sources=tuple(source or []), statuses=tuple(status or []),
    )  # fmt: skip
    return await reads.page(session, filters, sort, limit, offset)


@router.get("/team", response_model=list[PartnerPerson])
async def partner_team(session: DbSession) -> list[PartnerPerson]:
    """Who may own a partner account: everyone who works in Partnerships."""
    return await writes.team(session)


@router.get("/sales-deal-options", response_model=list[SalesDealOption])
async def sales_deal_options(session: DbSession, q: Annotated[str, Query(min_length=2, max_length=100)]) -> list[SalesDealOption]:
    """Sales deals to name a partner on, by deal or account name."""
    return await reads.sales_deal_options(session, q)


@router.get("/{company_id}", response_model=PartnerAccountRecord)
async def get_partner_account(company_id: uuid.UUID, session: DbSession) -> PartnerAccountRecord:
    found = await reads.record(session, company_id)
    if found is None:
        raise NotFound("That isn't a partner account.")
    return found


@router.patch("/{company_id}", response_model=PartnerAccountRecord)
async def change_partner_account(company_id: uuid.UUID, body: PartnerAccountChange, session: DbSession) -> PartnerAccountRecord:
    """Its partner AE and SDR (its live partner deals follow) and its tags."""
    await writes.change(session, company_id, body, utc_now_naive())
    await session.commit()
    return await get_partner_account(company_id, session)


@router.post("/{company_id}/sales-deals", response_model=PartnerAccountRecord)
async def link_sales_deal(company_id: uuid.UUID, body: SalesDealLink, session: DbSession) -> PartnerAccountRecord:
    """Names this partner on a sales deal it sourced, influenced or co-sold. Sales sees only "Partner: <name>"."""
    await writes.link(session, company_id, body, utc_now_naive())
    await session.commit()
    return await get_partner_account(company_id, session)


@router.delete("/{company_id}/sales-deals/{deal_id}", response_model=PartnerAccountRecord)
async def unlink_sales_deal(company_id: uuid.UUID, deal_id: uuid.UUID, session: DbSession) -> PartnerAccountRecord:
    await writes.unlink(session, company_id, deal_id, utc_now_naive())
    await session.commit()
    return await get_partner_account(company_id, session)
