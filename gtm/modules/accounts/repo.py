"""Queries over the account tables."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import Select, and_, column, exists, false, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID, array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.schemas import AccountSort
from gtm.modules.accounts.vocabulary import (
    EMPTY,
    ENGAGED_DISPOSITIONS,
    INACTIVE_STATUSES,
    UNASSIGNED,
    UNRESOLVED_DOMAIN_SUFFIX,
    UNSET_STATUS,
)
from gtm.platform.identity import UserRecord

# Other modules' tables, read only for counts and visibility.
_deals = table("deals", column("id", UUID), column("company_id", UUID), column("deleted_at"))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))


@dataclass(frozen=True)
class AccountFilters:
    q: str | None = None
    mine_for: uuid.UUID | None = None
    ae_ids: tuple[str, ...] = ()
    sdr_ids: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    tiers: tuple[str, ...] = ()
    dispositions: tuple[str, ...] = ()
    lanes: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    origin: str | None = None
    batch_id: uuid.UUID | None = None
    # True: enriched from a provider at least once; False: never enriched.
    enriched: bool | None = None
    ids: tuple[uuid.UUID, ...] = field(default_factory=tuple)


def visible_accounts() -> Select[tuple[AccountRecord]]:
    """The Account Sourcing population, as the legacy list defines it.

    Live accounts only, minus hidden ClickUp placeholders, and only accounts
    that came from sourcing, have a deal, or are owned by someone. Ownership
    always wins: an assigned account is never hidden from its owner.
    """
    assigned = or_(AccountRecord.assigned_to_id.is_not(None), AccountRecord.sdr_id.is_not(None))
    hidden_clickup = AccountRecord.enrichment_sources.contains(
        {"clickup_import": {"hidden_from_account_sourcing": True}}
    )
    has_deal = exists().where(_deals.c.company_id == AccountRecord.id)
    return select(AccountRecord).where(
        AccountRecord.deleted_at.is_(None),
        or_(AccountRecord.enrichment_sources.is_(None), ~hidden_clickup, assigned),
        or_(
            AccountRecord.sourcing_batch_id.is_not(None),
            AccountRecord.enrichment_sources.contains({"prospect_import_placeholder": {}}),
            has_deal,
            assigned,
        ),
    )


def _ids_or_unassigned(col, values: tuple[str, ...]):
    ids = [uuid.UUID(v) for v in values if v != UNASSIGNED]
    clauses = []
    if ids:
        clauses.append(col.in_(ids))
    if UNASSIGNED in values:
        clauses.append(col.is_(None))
    return or_(*clauses) if clauses else None


def _values_or_empty(col, values: tuple[str, ...]):
    real = [v for v in values if v != EMPTY]
    clauses = []
    if real:
        clauses.append(func.lower(col).in_([v.lower() for v in real]))
    if EMPTY in values:
        clauses.append(or_(col.is_(None), col == ""))
    return or_(*clauses) if clauses else None


def apply_filters(stmt: Select, filters: AccountFilters) -> Select:
    a = AccountRecord
    if filters.ids:
        stmt = stmt.where(a.id.in_(filters.ids))
    term = (filters.q or "").strip()
    statuses = tuple(s.lower() for s in filters.statuses)
    shows_parked = any(s in INACTIVE_STATUSES for s in statuses)
    # Parked accounts drop out of browsing but stay findable by search or filter.
    if not shows_parked and not term and not filters.ids:
        stmt = stmt.where(or_(a.account_status.is_(None), a.account_status.not_in(INACTIVE_STATUSES)))
    if term:
        like = f"%{term}%"
        stmt = stmt.where(
            or_(
                a.name.ilike(like),
                a.domain.ilike(like),
                a.industry.ilike(like),
                a.assigned_rep.ilike(like),
                a.assigned_rep_email.ilike(like),
                a.disposition.ilike(like),
                a.recommended_outreach_lane.ilike(like),
            )
        )
    if filters.mine_for:
        stmt = stmt.where(or_(a.assigned_to_id == filters.mine_for, a.sdr_id == filters.mine_for))
    for clause in (
        _ids_or_unassigned(a.assigned_to_id, filters.ae_ids),
        _ids_or_unassigned(a.sdr_id, filters.sdr_ids),
        _values_or_empty(a.icp_tier, filters.tiers),
        _values_or_empty(a.disposition, filters.dispositions),
        _values_or_empty(a.recommended_outreach_lane, filters.lanes),
    ):
        if clause is not None:
            stmt = stmt.where(clause)
    if statuses:
        real = [s for s in statuses if s != UNSET_STATUS]
        stmt = stmt.where(
            or_(
                a.account_status.in_(real) if real else false(),
                or_(a.account_status.is_(None), a.account_status == "") if UNSET_STATUS in statuses else false(),
            )
        )
    if filters.events:
        real_events = [e for e in filters.events if e != EMPTY]
        stmt = stmt.where(
            or_(
                a.events.overlap(real_events) if real_events else false(),
                func.cardinality(a.events) == 0 if EMPTY in filters.events else false(),
            )
        )
    # Marketing Inbound accounts live on their own view: "marketing" shows only
    # them, "all" everything, and the default list leaves them out.
    if filters.origin == "marketing":
        stmt = stmt.where(a.lead_origin == "marketing")
    elif filters.origin != "all":
        stmt = stmt.where(or_(a.lead_origin.is_(None), a.lead_origin != "marketing"))
    if filters.batch_id:
        stmt = stmt.where(a.sourcing_batch_id == filters.batch_id)
    if filters.enriched is not None:
        stmt = stmt.where(a.enriched_at.is_not(None) if filters.enriched else a.enriched_at.is_(None))
    return stmt


def apply_sort(stmt: Select, sort: AccountSort) -> Select:
    a = AccountRecord
    order = {
        "recent": (a.created_at.desc(),),
        "updated": (a.updated_at.desc(),),
        "icp_desc": (a.icp_score.desc().nulls_last(),),
        "name_asc": (func.lower(a.name).asc(),),
        "name_desc": (func.lower(a.name).desc(),),
        "enriched_first": (a.enriched_at.desc().nulls_last(),),
        "unenriched_first": (a.enriched_at.asc().nulls_first(),),
    }[sort]
    return stmt.order_by(*order, a.id)


async def list_page(
    session: AsyncSession, filters: AccountFilters, sort: AccountSort, limit: int, offset: int
) -> tuple[list[tuple[AccountRecord, UserRecord | None, UserRecord | None, int]], int]:
    filtered = apply_filters(visible_accounts(), filters)
    total = await session.scalar(select(func.count()).select_from(filtered.order_by(None).subquery()))

    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    prospects = (
        select(func.count()).select_from(_contacts).where(_contacts.c.company_id == AccountRecord.id)
    ).scalar_subquery()
    stmt = (
        apply_sort(filtered, sort)
        .add_columns(owner, sdr, prospects)
        .outerjoin(owner, owner.id == AccountRecord.assigned_to_id)
        .outerjoin(sdr, sdr.id == AccountRecord.sdr_id)
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    return [(row[0], row[1], row[2], row[3]) for row in rows], int(total or 0)


async def summarize(session: AsyncSession, filters: AccountFilters) -> dict[str, int]:
    filtered = apply_filters(visible_accounts(), filters).order_by(None).subquery()
    accounts = aliased(AccountRecord, filtered)
    counts = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(accounts.icp_tier == "hot"),
                func.count().filter(accounts.icp_tier == "warm"),
                func.count().filter(func.lower(accounts.disposition).in_(ENGAGED_DISPOSITIONS)),
                func.count().filter(accounts.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX)),
                func.count().filter(accounts.enriched_at.is_(None)),
            ).select_from(accounts)
        )
    ).one()
    prospects = await session.scalar(
        select(func.count())
        .select_from(_contacts)
        .where(_contacts.c.company_id.in_(select(filtered.c.id)))
    )
    keys = ("total", "hot", "warm", "engaged", "unresolved_domains", "unenriched")
    return {**dict(zip(keys, (int(c or 0) for c in counts))), "prospects": int(prospects or 0)}


async def get_with_people(
    session: AsyncSession, account_id: uuid.UUID
) -> tuple[AccountRecord, UserRecord | None, UserRecord | None] | None:
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    row = (
        await session.execute(
            select(AccountRecord, owner, sdr)
            .outerjoin(owner, owner.id == AccountRecord.assigned_to_id)
            .outerjoin(sdr, sdr.id == AccountRecord.sdr_id)
            .where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None))
        )
    ).first()
    return (row[0], row[1], row[2]) if row else None


async def counts_for(session: AsyncSession, account_id: uuid.UUID) -> tuple[int, int]:
    prospects = await session.scalar(
        select(func.count()).select_from(_contacts).where(_contacts.c.company_id == account_id)
    )
    deals = await session.scalar(
        select(func.count())
        .select_from(_deals)
        .where(and_(_deals.c.company_id == account_id, _deals.c.deleted_at.is_(None)))
    )
    return int(prospects or 0), int(deals or 0)


async def find_by_domains(session: AsyncSession, domains: list[str]) -> dict[str, uuid.UUID]:
    """Live accounts owning any of these domains (primary or alias), keyed by lower-case domain."""
    wanted = sorted({d.lower() for d in domains if d})
    if not wanted:
        return {}
    primary = await session.execute(
        select(func.lower(AccountRecord.domain), AccountRecord.id).where(
            AccountRecord.deleted_at.is_(None), func.lower(AccountRecord.domain).in_(wanted)
        )
    )
    found: dict[str, uuid.UUID] = {domain: account_id for domain, account_id in primary.all()}
    missing = [domain for domain in wanted if domain not in found]
    if missing:
        aliased_rows = await session.execute(
            select(AccountRecord.id, AccountRecord.additional_domains).where(
                AccountRecord.deleted_at.is_(None),
                AccountRecord.additional_domains.has_any(array(missing)),
            )
        )
        for account_id, aliases in aliased_rows.all():
            for alias in aliases or []:
                key = str(alias).lower()
                if key in missing:
                    found.setdefault(key, account_id)
    return found
