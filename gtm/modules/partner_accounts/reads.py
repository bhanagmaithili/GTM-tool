"""Partnerships' accounts (spec 46.4): the companies with a partner row, as partner users see them.

The owners, status and tags are the partner row's own; the company's name and domain are shared with Sales. A partner
user also sees, read across both workspaces, whether Sales works the company and which sales deals this partner brought.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.engagement import last_touch_subquery
from gtm.modules.accounts.industry import clause as industry_clause
from gtm.modules.accounts.outreach_filter import has_person_titled
from gtm.modules.accounts.lifecycle import NOT_OPEN
from gtm.modules.deals.partner_stages import FROM_FIRST_MEETING
from gtm.modules.accounts.names import account_named, terms_of
from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import ACTIVE, MOVED_TO_SALES, STATUSES, STOPPED
from gtm.modules.deals import stages
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.rep_tags.filters import account_tagged
from gtm.modules.sequences.models import EnrollmentRecord as E
from gtm.modules.deals.models import DealRecord as D
from gtm.modules.partner_accounts.schemas import SalesDealOption, AlsoSales, PartnerAccountPage, PartnerAccountRecord, PartnerAccountRow, PartnerDealRef, SourcedSalesDeal
from gtm.platform import workspace
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

SORTS = ("name", "last_touch", "assigned")


@dataclass(frozen=True)
class Filters:
    q: str | None = None
    exact: bool = False  # a pasted list of two or more names means those accounts: name or domain, case, spaces and endings like Inc. ignored
    ae_ids: tuple[uuid.UUID, ...] = ()
    sdr_ids: tuple[uuid.UUID, ...] = ()
    partner_types: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()
    tiers: tuple[str, ...] = ()
    motions: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    no_campaign: bool = False  # nobody at it was ever enrolled in a Partnerships campaign, and it has no live partner deal
    mine_for: uuid.UUID | None = None  # the AE or the SDR
    tags: tuple[uuid.UUID, ...] = ()  # rep tags on the account itself, the viewer's own or shared (rep_tags/filters.py)
    viewer_id: uuid.UUID | None = None
    industry_contains: str | None = None
    designation_contains: str | None = None  # someone at it whose title has these words (VP, SVP and EVP read as vice president)
    assigned_since: datetime | None = None  # a partner AE or SDR was set since this moment (platform/assigned_window.py)
    show_stopped: bool = True  # the list's default hides them; a single record and the bulk change see every account


def _live_deals() -> Any:
    """Each company's live partner deals: not deleted, and not in a closed lane."""
    closed = [row["id"] for row in stages.partner_stages.DEFAULT_STAGES if row.get("group") != "active"]
    return (
        select(D.company_id, func.count().label("n")).where(D.workspace == workspace.PARTNER, D.deleted_at.is_(None), D.stage.not_in(closed))
        .group_by(D.company_id).execution_options(**workspace.ALL_WORKSPACES).subquery()
    )  # fmt: skip


def _filtered(f: Filters) -> Any:
    live = _live_deals()
    stmt = (
        select(A, W, func.coalesce(live.c.n, 0).label("deals"), last_touch_subquery(A.id).label("last_touch"))
        .join(W, (W.company_id == A.id) & (W.workspace == workspace.PARTNER)).outerjoin(live, live.c.company_id == A.id)
        .where(A.deleted_at.is_(None), func.coalesce(W.status, "") != MOVED_TO_SALES)
    )  # fmt: skip
    if f.q and f.q.strip():
        terms = terms_of(f.q) or [f.q.strip()]
        if f.exact and len(terms) >= 2:
            stmt = stmt.where(or_(*[account_named(term) for term in terms]))
        else:
            stmt = stmt.where(or_(*[or_(A.name.ilike(f"%{term}%"), A.domain.ilike(f"%{term}%")) for term in terms]))
    for column, wanted in ((W.ae_id, f.ae_ids), (W.sdr_id, f.sdr_ids), (W.tier, f.tiers), (W.motion, f.motions), (W.source, f.sources)):
        if wanted:
            stmt = stmt.where(column.in_(list(wanted)))
    # The working list leaves out Not a fit and Do not contact unless they're asked for; "active" is no status or any other.
    stopped = W.status.in_(list(STOPPED))
    wanted_status = [status for status in f.statuses if status in STATUSES]
    if wanted_status:
        picks = [W.status == status for status in wanted_status if status != ACTIVE]
        stmt = stmt.where(or_(*picks, *([~func.coalesce(stopped, False)] if ACTIVE in wanted_status else [])))
    elif not f.show_stopped:
        stmt = stmt.where(~func.coalesce(stopped, False))
    if (industry := industry_clause(A.industry, (), f.industry_contains)) is not None:
        stmt = stmt.where(industry)
    if f.tags and f.viewer_id:
        stmt = stmt.where(account_tagged(f.viewer_id, f.tags, A.id))
    if f.designation_contains:
        stmt = stmt.where(has_person_titled(A.id, (), f.designation_contains))
    if f.assigned_since is not None:
        stmt = stmt.where(W.assigned_at >= f.assigned_since)
    if f.mine_for:
        stmt = stmt.where(or_(W.ae_id == f.mine_for, W.sdr_id == f.mine_for))
    if f.no_campaign:
        enrolled = select(P.company_id).join(E, E.contact_id == P.id).where(E.workspace == workspace.PARTNER, E.status != "removed").execution_options(**workspace.ALL_WORKSPACES)
        stmt = stmt.where(A.id.not_in(enrolled.where(P.company_id.is_not(None))), func.coalesce(live.c.n, 0) == 0, ~func.coalesce(stopped, False))
    # A tag list holds several: a partner matches when it has any of the ones asked for.
    for column, wanted in ((W.partner_types, f.partner_types), (W.platforms, f.platforms)):
        if wanted:
            stmt = stmt.where(or_(*(column.contains([value]) for value in wanted)))
    return stmt


async def no_campaign_count(session: AsyncSession, rep: uuid.UUID, *, has_prospects: bool) -> int:
    """A partner owner's accounts with no campaign yet, with prospects or without any."""
    stmt = _filtered(Filters(no_campaign=True, mine_for=rep, show_stopped=False))
    people = select(P.company_id).where(P.company_id.is_not(None), P.prospect_status.in_(("ready", "pending_review")))
    stmt = stmt.where(A.id.in_(people) if has_prospects else A.id.not_in(people))
    return await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0


async def _people(session: AsyncSession, ids: set[Any]) -> dict[uuid.UUID, str]:
    ids.discard(None)
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(list(ids))))).tuples().all()) if ids else {}


def _ref(people: dict[uuid.UUID, str], user_id: uuid.UUID | None) -> PersonRef | None:
    return PersonRef(id=user_id, name=people.get(user_id, "Former user")) if user_id else None


def _row(account: Any, row: Any, deals: int, last_touch: Any, people: dict[uuid.UUID, str]) -> dict[str, Any]:
    return {
        "id": account.id, "name": account.name, "domain": account.domain, "ae": _ref(people, row.ae_id), "sdr": _ref(people, row.sdr_id),
        "partner_types": list(row.partner_types or []), "tier": row.tier, "motion": row.motion, "platforms": list(row.platforms or []),
        "source": row.source, "status": row.status, "partner_deals": deals, "last_touch_at": last_touch, "assigned_at": row.assigned_at,
    }  # fmt: skip


async def page(session: AsyncSession, f: Filters, sort: str, limit: int, offset: int) -> PartnerAccountPage:
    stmt = _filtered(f)
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    order = {"last_touch": (stmt.selected_columns.last_touch.desc().nulls_last(), A.id), "assigned": (W.assigned_at.desc().nulls_last(), func.lower(A.name), A.id)}.get(sort, (func.lower(A.name), A.id))
    rows = (await session.execute(stmt.order_by(*order).limit(limit).offset(offset))).all()
    people = await _people(session, {who for _, row, _, _ in rows for who in (row.ae_id, row.sdr_id)})
    items = [PartnerAccountRow(**_row(account, row, deals, touched, people)) for account, row, deals, touched in rows]
    return PartnerAccountPage(items=items, total=total, limit=limit, offset=offset)


async def _sales_labels(session: AsyncSession) -> dict[str, str]:
    """Sales' own stage names, read from wherever the session is working."""
    row = (await session.execute(select(stages._settings.c.deal_stage_settings).where(stages._settings.c.id == 1))).first()
    return {stage.id: stage.label for stage in stages.normalize_stages(row.deal_stage_settings if row else None)}


async def record(session: AsyncSession, company_id: uuid.UUID) -> PartnerAccountRecord | None:
    found = (await session.execute(_filtered(Filters()).where(A.id == company_id))).first()
    if found is None:
        return None
    account, row, deal_count, touched = found
    both = workspace.ALL_WORKSPACES
    deals = (await session.scalars(select(D).where(D.company_id == company_id, D.deleted_at.is_(None)).order_by(D.created_at).execution_options(**both))).all()
    sourced = (await session.scalars(select(D).where(D.source_partner_company_id == company_id, D.deleted_at.is_(None)).execution_options(**both))).all()
    people = await _people(session, {row.ae_id, row.sdr_id, account.assigned_to_id, *(deal.assigned_to_id for deal in [*deals, *sourced])})
    partner_pipeline, sales_labels = await stages.load(session), await _sales_labels(session)
    partner_deals = [deal for deal in deals if deal.workspace == workspace.PARTNER]
    sales_deals = [deal for deal in deals if deal.workspace == workspace.SALES and deal.stage not in NOT_OPEN]
    in_pipeline = any(deal.stage in FROM_FIRST_MEETING for deal in partner_deals)
    also = None
    if account.assigned_to_id or account.sdr_id or sales_deals:
        also = AlsoSales(ae=people.get(account.assigned_to_id) if account.assigned_to_id else None, deal_stage=sales_labels.get(sales_deals[0].stage, sales_deals[0].stage) if sales_deals else None)
    return PartnerAccountRecord(
        **_row(account, row, deal_count, touched, people), status_reason=row.status_reason, in_pipeline=in_pipeline, practice=row.practice, also_sales=also,
        deals=[PartnerDealRef(id=d.id, name=d.name, stage=d.stage, stage_label=partner_pipeline.label(d.stage), value=d.value, ae=_ref(people, d.assigned_to_id)) for d in partner_deals],
        sourced_sales_deals=[SourcedSalesDeal(id=d.id, name=d.name, stage_label=sales_labels.get(d.stage, d.stage), role=d.partner_role or "sourced", ae=_ref(people, d.assigned_to_id)) for d in sourced],
    )  # fmt: skip


async def sales_deal_options(session: AsyncSession, q: str, limit: int = 20) -> list[SalesDealOption]:
    """Sales deals a partner user can name the partner on, found by deal or account name."""
    pattern, partner = f"%{q.strip()}%", A.__table__.alias("named_partner")
    stmt = (
        select(D.id, D.name, A.name.label("account"), partner.c.name.label("partner"))
        .outerjoin(A, A.id == D.company_id).outerjoin(partner, partner.c.id == D.source_partner_company_id)
        .where(D.workspace == workspace.SALES, D.deleted_at.is_(None), or_(D.name.ilike(pattern), A.name.ilike(pattern)))
        .order_by(func.lower(D.name)).limit(limit).execution_options(**workspace.ALL_WORKSPACES)
    )  # fmt: skip
    return [SalesDealOption(id=row.id, name=row.name, account=row.account, partner=row.partner) for row in (await session.execute(stmt)).all()]


async def count_named(session: AsyncSession, term: str) -> int:
    """How many partner accounts are exactly this name or domain, so a pasted list can show the name that found nothing."""
    stmt = _filtered(Filters(q=term, exact=True))
    return int(await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
