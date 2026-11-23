"""Queries over the account tables."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import Select, String, and_, column, exists, false, func, or_, select, table
from sqlalchemy.dialects.postgresql import ARRAY, UUID, array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.agents import LATEST_SCORE, LATEST_SOURCING, AgentView, fit_clause, intent_clause, view_of, with_agents
from gtm.modules.accounts.customers import customer_accounts, is_customer
from gtm.modules.accounts.engagement import last_touch_subquery
from gtm.modules.accounts.industry import clause as industry_clause
from gtm.modules.rep_tags.filters import account_tagged
from gtm.modules.accounts.outreach_filter import has_person_titled, outreach_clause
from gtm.modules.accounts.lifecycle import deals as _deals
from gtm.modules.accounts.names import account_named, terms_of
from gtm.modules.accounts.lifecycle import open_deal_accounts as _open_deal_accounts
from gtm.modules.accounts.partner_only import outside_partner_only
from gtm.modules.accounts.lifecycle import review_later_accounts, worked_out_status
from gtm.modules.accounts.facets import apply_facets
from gtm.modules.accounts.intent import intent_score_subquery, journey_subquery
from gtm.modules.accounts.marketing import in_marketing_inbound, outside_marketing_only, owner_column
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.schemas import AccountSort
from gtm.modules.marketing.channels import channel_clause
from gtm.modules.timeline.pace import late_before
from gtm.modules.timeline.rollup import account_rollup
from gtm.modules.accounts.vocabulary import EMPTY, INACTIVE_STATUSES, INTENT_HOT, INTENT_WARM, JOURNEY_STAGES, QUIET_AFTER, UNASSIGNED, UNSET_STATUS
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

# Other modules' tables, read only for counts and visibility.
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("events", ARRAY(String)))
_prospecting_plan = table("migration_account_plan", column("company_id", UUID), column("status"))


@dataclass(frozen=True)
class AccountFilters:
    q: str | None = None
    exact: bool = False  # a pasted list of two or more names means those accounts: name or domain, case and spaces ignored
    mine_for: uuid.UUID | None = None
    ae_ids: tuple[str, ...] = ()
    sdr_ids: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    tiers: tuple[str, ...] = ()
    dispositions: tuple[str, ...] = ()
    lanes: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()
    origin: str | None = None
    batch_id: uuid.UUID | None = None
    # True: enriched from a provider at least once; False: never enriched.
    enriched: bool | None = None
    # Sourcing 1's tier (A, B, C, or EMPTY for none) and Intent 1's read (high, low, or EMPTY for not checked).
    fit: tuple[str, ...] = ()
    agent_intent: tuple[str, ...] = ()
    # Recotap: intent levels (hot, warm, cold, or EMPTY for not scored) and journey stages (or EMPTY).
    intent: tuple[str, ...] = ()
    journey: tuple[str, ...] = ()
    # Team touches: "never", "quiet" (none for QUIET_AFTER) or "recent".
    touched: str | None = None
    assigned_since: datetime | None = None  # owned by someone since this moment (see platform/assigned_window.py)
    # Headquarters continents (geo.py keys, "other", or EMPTY for no headquarters).
    continents: tuple[str, ...] = ()
    prospects_min: int | None = None
    prospects_max: int | None = None
    # The research's verdict, else the imported file's: target, watch, exclude, or EMPTY.
    verdicts: tuple[str, ...] = ()
    # True: the AI research has run on the account; False: not yet.
    researched: bool | None = None
    # True: still on a placeholder domain; False: a real one.
    domain_unresolved: bool | None = None
    # True: a live deal someone is working now.
    open_deal: bool | None = None
    # How its campaigns are going: late, on_time, not_started, finished, or none.
    outreach: str | None = None
    tags: tuple[uuid.UUID, ...] = ()  # rep tags on the account itself (rep_tags/filters.py)
    viewer_id: uuid.UUID | None = None
    designations: tuple[str, ...] = ()  # accounts with a person whose title is one of these, or has these words
    designation_contains: str | None = None
    industries: tuple[str, ...] = ()  # the account's own industry text, exactly, or "(No industry)"
    industry_contains: str | None = None
    # Someone's said to leave it alone: do_not_target, or review_later until a date.
    set_aside: str | None = None
    # The account's Sales motion (M1, M2, M4, or EMPTY for none set).
    motions: tuple[str, ...] = ()
    # The account's ABM tier (tier_1, tier_2, tier_3, or EMPTY for not on the hunt list).
    abm_tiers: tuple[str, ...] = ()
    ids: tuple[uuid.UUID, ...] = field(default_factory=tuple)


class ListRow(NamedTuple):
    account: AccountRecord
    owner: UserRecord | None
    sdr: UserRecord | None
    prospects: int
    intent_score: int | None = None
    journey_stage: str | None = None
    last_touch_at: datetime | None = None
    held: bool = False
    customer: bool = False
    status: str | None = None
    agents: AgentView = AgentView()


def has_open_deal():
    """An account with an open deal is someone's work, so no list rule may hide it, whatever its origin or status."""
    return AccountRecord.id.in_(_open_deal_accounts())


def visible_accounts() -> Select[tuple[AccountRecord]]:
    """The Account Sourcing population, as the legacy list defines it.

    Live accounts only, minus hidden ClickUp placeholders, and only accounts
    that came from sourcing, have a deal, or are owned by someone. Ownership,
    an open deal or a won one (a customer) always win: such an account is never hidden.
    """
    assigned = or_(AccountRecord.assigned_to_id.is_not(None), AccountRecord.sdr_id.is_not(None))
    hidden_clickup = AccountRecord.enrichment_sources.contains(
        {"clickup_import": {"hidden_from_account_sourcing": True}}
    )
    # Made so a backlog account's contacts have somewhere to go. It joins the list when someone owns it.
    hidden_backlog = AccountRecord.enrichment_sources.contains({"studio_research": {"hidden_until_assigned": True}})
    has_deal = exists().where(_deals.c.company_id == AccountRecord.id)
    return select(AccountRecord).where(
        AccountRecord.deleted_at.is_(None),
        # Partnerships' own companies stay out of Sales (spec 46.15).
        outside_partner_only(AccountRecord.id),
        # A customer is never hidden by an import's flag (Verify, 5 Nov: Mobisy, a customer, was only in global search).
        or_(AccountRecord.enrichment_sources.is_(None), and_(~hidden_clickup, ~hidden_backlog), assigned, has_open_deal(), AccountRecord.id.in_(customer_accounts())),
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
        # Someone who's left owns nothing, so their accounts need an owner too (spec 45.5).
        clauses.append(or_(col.is_(None), ~exists().where(UserRecord.id == col, UserRecord.is_active.is_(True))))
    return or_(*clauses) if clauses else None


def _values_or_empty(col, values: tuple[str, ...]):
    real = [v for v in values if v != EMPTY]
    clauses = []
    if real:
        clauses.append(func.lower(col).in_([v.lower() for v in real]))
    if EMPTY in values:
        clauses.append(or_(col.is_(None), col == ""))
    return or_(*clauses) if clauses else None


def _word_clause(term: str):
    """What a plain search looks in: the account's name and domain and who owns it. Industry, disposition and lane have filters of their own (10 Nov)."""
    like = f"%{term}%"
    a = AccountRecord
    return or_(
        a.name.ilike(like),
        a.domain.ilike(like),
        a.assigned_rep.ilike(like),
        a.assigned_rep_email.ilike(like),
        # The real names, as the stored copy of the AE's can be blank and there's none of the SDR's.
        a.assigned_to_id.in_(select(UserRecord.id).where(UserRecord.name.ilike(like))),
        a.sdr_id.in_(select(UserRecord.id).where(UserRecord.name.ilike(like))),
    )


def _search_clause(q: str, exact: bool):
    """One word is a plain search. A pasted list is each name in turn: exactly an account's name or domain, or as words."""
    terms = terms_of(q) or [q]
    if exact:
        return or_(*[account_named(term) for term in terms])
    return or_(*[_word_clause(term) for term in terms])


def _channel_clause(channels: tuple[str, ...]):
    """Older accounts say just "Events", with the event's name on the account: picking one event finds those too."""
    a = AccountRecord
    named = [value.split(":", 1)[1] for value in channels if value.lower().startswith("events:")]
    bare_events = and_(func.lower(a.marketing_channel) == "events", a.events.overlap(named)) if named else false()
    return or_(channel_clause(a.marketing_channel, channels), bare_events)


def apply_filters(stmt: Select, filters: AccountFilters) -> Select:
    a = AccountRecord
    if filters.ids:
        stmt = stmt.where(a.id.in_(filters.ids))
    term = (filters.q or "").strip()
    statuses = tuple(s.lower() for s in filters.statuses)
    shows_parked = any(s in INACTIVE_STATUSES for s in statuses)
    # Parked accounts drop out of browsing but stay findable by search or filter, unless a deal is still open on them.
    if not shows_parked and not term and not filters.ids:
        stmt = stmt.where(or_(a.account_status.is_(None), a.account_status.not_in(INACTIVE_STATUSES), has_open_deal()))
    if term:
        stmt = stmt.where(_search_clause(term, filters.exact))
    # In Marketing Inbound, "mine" and the AE and SDR filters go by a shared account's marketing pair.
    ae, sdr = owner_column("ae", filters.origin == "marketing"), owner_column("sdr", filters.origin == "marketing")
    if filters.mine_for:
        # A rep's open deals bring their accounts along, even when the account's own owners are someone else.
        on_deal = a.id.in_(_open_deal_accounts(or_(_deals.c.assigned_to_id == filters.mine_for, _deals.c.sdr_id == filters.mine_for)))
        stmt = stmt.where(or_(ae == filters.mine_for, sdr == filters.mine_for, on_deal))
    for clause in (
        _ids_or_unassigned(ae, filters.ae_ids),
        _ids_or_unassigned(sdr, filters.sdr_ids),
        _values_or_empty(a.icp_tier, filters.tiers),
        _values_or_empty(a.disposition, filters.dispositions),
        _values_or_empty(a.recommended_outreach_lane, filters.lanes),
        _values_or_empty(a.motion, filters.motions),
        _values_or_empty(a.abm_tier, filters.abm_tiers),
    ):
        if clause is not None:
            stmt = stmt.where(clause)
    if statuses:
        real = [s for s in statuses if s != UNSET_STATUS]
        worked_out = worked_out_status()
        stmt = stmt.where(or_(worked_out.in_(real) if real else false(), worked_out.is_(None) if UNSET_STATUS in statuses else false()))
    if filters.events:
        real_events = [e for e in filters.events if e != EMPTY]
        # An event a person there went to counts for the account.
        people_went = select(_contacts.c.company_id).where(_contacts.c.company_id.is_not(None), func.cardinality(_contacts.c.events) > 0)
        stmt = stmt.where(
            or_(
                or_(a.events.overlap(real_events), a.id.in_(people_went.where(_contacts.c.events.overlap(real_events)))) if real_events else false(),
                and_(func.cardinality(a.events) == 0, a.id.not_in(people_went)) if EMPTY in filters.events else false(),
            )
        )
    # Every list shows every account, whatever its source (Rakesh, 5 Nov: "Yes, show them"); a marketing one carries its badge.
    # Source narrows it: Marketing Inbound's accounts (marketing-only and shared), or the sales ones.
    if filters.channels:
        stmt = stmt.where(_channel_clause(filters.channels))
    if filters.origin == "marketing":
        stmt = stmt.where(in_marketing_inbound())
    elif filters.origin == "sales":
        # Every account but the marketing-only ones, bar those an SDR worked and any with an open deal (the default until 5 Nov).
        stmt = stmt.where(or_(outside_marketing_only(), has_open_deal()))
    if filters.open_deal is not None:
        stmt = stmt.where(has_open_deal() if filters.open_deal else ~has_open_deal())
    if filters.outreach:
        stmt = stmt.where(outreach_clause(filters.outreach))
    if (industry := industry_clause(a.industry, filters.industries, filters.industry_contains)) is not None:
        stmt = stmt.where(industry)
    if filters.tags and filters.viewer_id:
        stmt = stmt.where(account_tagged(filters.viewer_id, filters.tags, a.id))
    if filters.designations or filters.designation_contains:
        stmt = stmt.where(has_person_titled(a.id, filters.designations, filters.designation_contains))
    if filters.set_aside:
        stmt = stmt.where(a.disposition == "do_not_target" if filters.set_aside == "do_not_target" else a.id.in_(review_later_accounts(utc_now_naive().date())))
    if filters.batch_id:
        stmt = stmt.where(a.sourcing_batch_id == filters.batch_id)
    if filters.enriched is not None:
        stmt = stmt.where(a.enriched_at.is_not(None) if filters.enriched else a.enriched_at.is_(None))
    if filters.fit:
        stmt = stmt.where(fit_clause(filters.fit))
    if filters.agent_intent:
        stmt = stmt.where(intent_clause(filters.agent_intent))
    if filters.intent:
        score = intent_score_subquery(a.id)
        levels = {"hot": score >= INTENT_HOT, "warm": and_(score >= INTENT_WARM, score < INTENT_HOT), "cold": score < INTENT_WARM, EMPTY: score.is_(None)}
        stmt = stmt.where(or_(*(levels[level] for level in filters.intent if level in levels), false()))
    if filters.journey:
        stage = journey_subquery(a.id)
        stages = [s for s in filters.journey if s in JOURNEY_STAGES]
        stmt = stmt.where(or_(stage.in_(stages) if stages else false(), stage.is_(None) if EMPTY in filters.journey else false()))
    if filters.touched:
        last, cutoff = last_touch_subquery(a.id), utc_now_naive() - QUIET_AFTER
        touched = {"never": last.is_(None), "quiet": last < cutoff, "recent": last >= cutoff}
        stmt = stmt.where(touched.get(filters.touched, false()))
    return apply_facets(stmt, filters)


# The list's own columns: the account, its two owners, prospects, intent, journey, last touch, whether it's held, whether it's a customer, and its status. The agents' follow.
_LIST_COLUMNS = 10


def apply_sort(stmt: Select, sort: AccountSort) -> Select:
    a = AccountRecord
    if sort == "late_desc":
        accounts = account_rollup(late_before(utc_now_naive())).subquery()
        return stmt.outerjoin(accounts, accounts.c.company_id == a.id).order_by(func.coalesce(accounts.c.late, 0).desc(), func.lower(a.name), a.id)
    order = {
        "recent": (a.created_at.desc(),),
        "updated": (a.updated_at.desc(),),
        "assigned_desc": (a.assigned_at.desc().nulls_last(), func.lower(a.name)),  # no date (assigned before it was recorded) last either way
        # What the agents said first, then the old read for accounts they haven't reached.
        "icp_desc": (LATEST_SOURCING.c.icp_fit.desc().nulls_last(), a.icp_score.desc().nulls_last()),
        "name_asc": (func.lower(a.name).asc(),),
        "name_desc": (func.lower(a.name).desc(),),
        "enriched_first": (a.enriched_at.desc().nulls_last(),),
        "unenriched_first": (a.enriched_at.asc().nulls_first(),),
        "intent_desc": (LATEST_SCORE.c.score.desc().nulls_last(), intent_score_subquery(a.id).desc().nulls_last()),
        # Work next: never-touched first, then the ones quiet longest.
        "touched_asc": (last_touch_subquery(a.id).asc().nulls_first(),),
        "touched_desc": (last_touch_subquery(a.id).desc().nulls_last(),),
        # M1, M2, M4 in order; accounts with none set last either way.
        "motion_asc": (a.motion.asc().nulls_last(), func.lower(a.name)),
        "motion_desc": (a.motion.desc().nulls_last(), func.lower(a.name)),
    }[sort]
    return stmt.order_by(*order, a.id)


async def count_matching(session: AsyncSession, filters: AccountFilters) -> int:
    """Just how many accounts the filters find: no owners, scores or sort, so a long pasted list can check each name quickly."""
    filtered = apply_filters(visible_accounts(), filters)
    return int(await session.scalar(select(func.count()).select_from(filtered.order_by(None).subquery())) or 0)


async def list_page(session: AsyncSession, filters: AccountFilters, sort: AccountSort, limit: int, offset: int) -> tuple[list[ListRow], int]:
    filtered = apply_filters(visible_accounts(), filters)
    total = await session.scalar(select(func.count()).select_from(filtered.order_by(None).subquery()))

    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    prospects = (
        select(func.count()).select_from(_contacts).where(_contacts.c.company_id == AccountRecord.id)
    ).scalar_subquery()
    a = AccountRecord.id
    # Waiting for Part 2 of the migration's prospecting (spec 31.17).
    held = exists().where(_prospecting_plan.c.company_id == a, _prospecting_plan.c.status == "held")
    stmt = with_agents(
        apply_sort(filtered, sort)
        .add_columns(owner, sdr, prospects, intent_score_subquery(a), journey_subquery(a), last_touch_subquery(a), held, is_customer(a), worked_out_status())
        .outerjoin(owner, owner.id == owner_column("ae", filters.origin == "marketing"))
        .outerjoin(sdr, sdr.id == owner_column("sdr", filters.origin == "marketing"))
    ).limit(limit).offset(offset)
    rows = (await session.execute(stmt)).all()
    return [ListRow(*row[:_LIST_COLUMNS], agents=AgentView(*row[_LIST_COLUMNS:])) for row in rows], int(total or 0)


async def signals_for(session: AsyncSession, account_id: uuid.UUID) -> tuple[int | None, str | None, datetime | None, bool, bool, str | None, AgentView]:
    """One account's Recotap score, journey stage, last touch, customer mark, status and agents' read, as the list shows them."""
    row = (await session.execute(select(intent_score_subquery(account_id), journey_subquery(account_id), last_touch_subquery(account_id), is_customer(account_id)))).one()
    status = await session.scalar(select(worked_out_status()).where(AccountRecord.id == account_id))
    return row[0], row[1], row[2], False, row[3], status, await view_of(session, account_id)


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
