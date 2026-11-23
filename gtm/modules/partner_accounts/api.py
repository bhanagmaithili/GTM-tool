"""Partnerships > Accounts (spec 46.4): only people who work in Partnerships open these (46.1)."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from gtm.modules.accounts.names import terms_of
from gtm.modules.partner_accounts import people, reads, routing, writes
from gtm.modules.partner_accounts.schemas import BulkPartnerChange, BulkPartnerResult, PartnerActivityLine, PartnerContact, PartnerAccountChange, PartnerAccountPage, PartnerAccountRecord, PartnerPerson, RouteResult, RouteToPartnerships, SalesDealLink, SalesDealOption
from gtm.platform.assigned_window import AssignedWithin, assigned_cutoff
from gtm.platform.auth import CurrentActor, require_capability
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import utc_now_naive
from gtm.platform.workspace import CAPABILITY

router = APIRouter(prefix="/partner-accounts", tags=["partner-accounts"], dependencies=[require_capability(CAPABILITY)])
Many = Annotated[list[str] | None, Query()]


def _values(given: list[str] | None) -> tuple[str, ...]:
    """A filter sent empty (``tier=``) asks for nothing."""
    return tuple(value for value in given or [] if value.strip())


def _ids(given: list[str] | None, name: str) -> tuple[uuid.UUID, ...]:
    try:
        return tuple(uuid.UUID(value) for value in _values(given))
    except ValueError:
        raise Unprocessable(f"{name} must be a user id.") from None


@router.get("", response_model=PartnerAccountPage)
async def list_partner_accounts(
    session: DbSession, actor: CurrentActor, q: str | None = None, ae: Many = None, sdr: Many = None, partner_type: Many = None, platform: Many = None, tier: Many = None,
    motion: Many = None, source: Many = None, status: Many = None, tag: Many = None,
    industry_contains: Annotated[str | None, Query(max_length=100, description="Industry has these words.")] = None,
    designation_contains: Annotated[str | None, Query(max_length=100, description="Accounts with a person whose title has these words; VP, SVP and EVP read as vice president.")] = None,
    exact: Annotated[bool, Query(description="With two or more names in q: each is an account's name or domain, ignoring case, spaces and endings like Inc.")] = False,
    assigned_within: Annotated[AssignedWithin | None, Query(description="A partner AE or SDR was set in the last 7, 30 or 90 days (a rolling window from now).")] = None,
    no_campaign: bool = False, mine: bool = False, sort: Literal["name", "last_touch", "assigned"] = "name",
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> PartnerAccountPage:  # fmt: skip
    """The partner accounts, with every tag filterable (46.4a)."""
    filters = reads.Filters(
        q=q, exact=exact, ae_ids=_ids(ae, "ae"), sdr_ids=_ids(sdr, "sdr"), partner_types=_values(partner_type), platforms=_values(platform), tiers=_values(tier),
        motions=_values(motion), sources=_values(source), statuses=_values(status), show_stopped=False, no_campaign=no_campaign, mine_for=actor.user_id if mine else None,
        assigned_since=assigned_cutoff(assigned_within), tags=_ids(tag, "tag"), viewer_id=actor.user_id, industry_contains=industry_contains, designation_contains=designation_contains,
    )  # fmt: skip
    return await reads.page(session, filters, sort, limit, offset)


class PartnerTermFound(BaseModel):
    term: str
    accounts: int = Field(description="Partner accounts with exactly this name or domain, before any other filter.")


@router.get("/search-terms", response_model=list[PartnerTermFound])
async def partner_search_terms(session: DbSession, q: str = "") -> list[PartnerTermFound]:
    """For a pasted list of names in q: how many partner accounts each found, so one that found nothing shows. Empty for a single search."""
    terms = terms_of(q)
    return [PartnerTermFound(term=term, accounts=await reads.count_named(session, term)) for term in terms] if len(terms) >= 2 else []


@router.get("/team", response_model=list[PartnerPerson])
async def partner_team(session: DbSession) -> list[PartnerPerson]:
    """Who may own a partner account: everyone who works in Partnerships."""
    return await writes.team(session)


@router.get("/sales-deal-options", response_model=list[SalesDealOption])
async def sales_deal_options(session: DbSession, q: Annotated[str, Query(min_length=2, max_length=100)]) -> list[SalesDealOption]:
    """Sales deals to name a partner on, by deal or account name."""
    return await reads.sales_deal_options(session, q)


@router.post("/route-from-marketing", response_model=RouteResult)
async def route_from_marketing(body: RouteToPartnerships, session: DbSession) -> RouteResult:
    """A Marketing Inbound company is a partner: to the partner backlog, unassigned. Nothing on the sales side changes."""
    routed = await routing.from_marketing(session, body.company_id)
    return RouteResult(routed=routed, message="In the partner backlog, ready to assign." if routed else "It's already in Partner sourcing.")


@router.post("/bulk", response_model=BulkPartnerResult)
async def bulk_change_partner_accounts(body: BulkPartnerChange, session: DbSession) -> BulkPartnerResult:
    """The same change on several partner accounts: an owner and/or a status. One that can't take it is named, the rest go through."""
    change = PartnerAccountChange(ae_id=body.ae_id, sdr_id=body.sdr_id, status=body.status, status_reason=body.status_reason)
    done, failed = 0, []
    for company_id in dict.fromkeys(body.company_ids):
        try:
            async with session.begin_nested():
                await writes.change(session, company_id, change, utc_now_naive())
            done += 1
        except (NotFound, Unprocessable) as error:
            failed.append(f"{company_id}: {error}")
    await session.commit()
    return BulkPartnerResult(changed=done, failed=failed)


@router.get("/{company_id}/people", response_model=list[PartnerContact])
async def partner_account_people(company_id: uuid.UUID, session: DbSession) -> list[PartnerContact]:
    """The people at this partner account."""
    await get_partner_account(company_id, session)
    return await people.people(session, company_id)


@router.get("/{company_id}/activity", response_model=list[PartnerActivityLine])
async def partner_account_activity(company_id: uuid.UUID, session: DbSession) -> list[PartnerActivityLine]:
    """The latest touches with this account's people."""
    await get_partner_account(company_id, session)
    return await people.activity(session, company_id)


@router.get("/{company_id}", response_model=PartnerAccountRecord)
async def get_partner_account(company_id: uuid.UUID, session: DbSession) -> PartnerAccountRecord:
    found = await reads.record(session, company_id)
    if found is None:
        raise NotFound("That isn't a partner account.")
    return found


@router.patch("/{company_id}", response_model=PartnerAccountRecord)
async def change_partner_account(company_id: uuid.UUID, body: PartnerAccountChange, session: DbSession, actor: CurrentActor) -> PartnerAccountRecord:
    """Its partner AE and SDR (its live partner deals follow) and its tags."""
    await writes.change(session, company_id, body, utc_now_naive(), actor.user_id)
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
