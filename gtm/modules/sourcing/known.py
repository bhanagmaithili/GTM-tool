"""What must not be researched again (spec 5.2), rebuilt fresh for every run and never cached across days.

A company stays out while it's in the CRM, with one exception (owner's decision, 2026-10-30): once all it has is expired
windows (a Not fit deal after 6 months, an Ignored account after its review date), it may be researched again. It then
counts as *returning*: it appears once, linked to its record, with its past context. A company with no deal or sourcing
history (an event or contact import) has no window to expire, so it stays out. Anything we can't place stays out.
"""
from __future__ import annotations

import calendar
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import excluded
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingOtherRecord
from gtm.modules.sourcing.names import deal_company_name, normalize_name, root_domain
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.sourcing.settings import windows_of

# Stages whose deals sit out for a set number of months from entering the stage.
_WINDOW_STAGES = {"churned": "churned", "not_a_fit": "not_a_fit", "closed_lost": "closed_lost", "cold": "cold"}
_FOREVER = "permanent"


def add_months(start: date, months: int) -> date:
    month = start.month - 1 + months
    year = start.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True)
class KnownEntry:
    domain: str
    status: str
    reason: str
    status_date: date | None = None
    review_after: date | None = None


@dataclass(frozen=True)
class Excluded:
    """Why a CRM company or deal is out."""

    status: str
    reason: str
    company_id: uuid.UUID | None
    name: str
    status_date: date | None = None
    review_after: date | None = None
    kind: str = "company"


@dataclass(frozen=True)
class Returning:
    company_id: uuid.UUID
    name: str


@dataclass
class SkipList:
    """``entries`` is what Studio is told to skip. The gate reads the CRM's own part of it: queue rows and past ``others`` aren't drops."""

    entries: dict[str, KnownEntry] = field(default_factory=dict)
    crm_domains: dict[str, Excluded] = field(default_factory=dict)
    crm_names: dict[str, Excluded] = field(default_factory=dict)
    returning_domains: dict[str, Returning] = field(default_factory=dict)
    returning_names: dict[str, Returning] = field(default_factory=dict)
    known_names: set[str] = field(default_factory=set)

    @property
    def domains(self) -> list[str]:
        return sorted(self.entries)

    @property
    def company_names(self) -> list[str]:
        return sorted(self.known_names)

    @property
    def returning_company_ids(self) -> set[uuid.UUID]:
        return {found.company_id for found in self.returning_domains.values()}


@dataclass(frozen=True)
class Candidates:
    """What a lookup asks about: root domains, normalized names and the names as written (lower-case), for a build that reads only what could match."""

    domains: frozenset[str]
    names: frozenset[str]
    written: frozenset[str]


@dataclass(frozen=True)
class _DealState:
    """A deal's hold on its company. ``until`` None means it holds for as long as the deal stays as it is."""

    status: str
    reason: str
    status_date: date | None
    until: date | None = None


def _deal_state(deal: DealRecord, active: set[str], windows: dict[str, int]) -> _DealState:
    entered = (deal.stage_entered_at or deal.created_at).date() if (deal.stage_entered_at or deal.created_at) else None
    if deal.do_not_target:
        return _DealState("do_not_target", deal.do_not_target_reason or "Marked do not target", entered)
    if deal.stage == "closed_won":
        return _DealState("closed_won", "Existing client", entered)
    # Reprospect and nurture aren't re-researched: intent tracking watches them instead.
    if deal.stage == "nurture":
        if deal.revisit_date:
            return _DealState("nurture", "In nurture until its revisit date", entered, deal.revisit_date)
        return _DealState("nurture", "In nurture", entered)
    if deal.stage in active:
        return _DealState(deal.stage, "Deal in an active stage", entered)
    if deal.stage == "on_hold":
        until = deal.revisit_date or (add_months(entered, windows["on_hold"]) if entered else None)
        return _DealState("on_hold", "On hold until its revisit date", entered, until)
    window = _WINDOW_STAGES.get(deal.stage)
    if window and entered:
        return _DealState(deal.stage, f"{deal.stage.replace('_', ' ').capitalize()} deal", entered, add_months(entered, windows[window]))
    return _DealState(deal.stage, "Deal in a stage with no exclusion window", entered)


def _company_domains(company: Any) -> list[str]:
    aliases = company.additional_domains if isinstance(company.additional_domains, list) else []
    found = [root_domain(company.domain), *(root_domain(alias) for alias in aliases)]
    return sorted({domain for domain in found if domain})


def _queue_hold(row: SourcingAccountRecord, today: date) -> bool:
    """Every row holds its domain, whatever its status, until an Ignored row's review date passes."""
    return not (row.status == "ignored" and row.review_after is not None and row.review_after <= today)


async def build(session: AsyncSession, today: date, only: Candidates | None = None) -> SkipList:
    """The skip list. With ``only``, the same rules over just the records that could match those candidates: the company table's narrow columns are read
    whole, but deals, queue rows and ruled-out rows only for the companies, domains and names asked about, so a lookup costs the same as the CRM grows."""
    settings_row = await load_settings(session)
    windows = windows_of(settings_row)
    pipeline = await deal_stages.load(session)
    active = {stage.id for stage in pipeline.stages if stage.group == "active"}

    # Merged-away records keep their domains: those now belong to the winner. Plainly deleted companies don't count.
    companies = (
        await session.execute(
            select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.additional_domains, AccountRecord.disposition, AccountRecord.created_at).where(
                or_(AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_not(None))
            )
        )
    ).all()
    if only is not None:
        companies = [company for company in companies if set(_company_domains(company)) & only.domains or normalize_name(company.name) in only.names]
    matched_ids = [company.id for company in companies]
    deal_query = select(DealRecord).where(DealRecord.deleted_at.is_(None))
    row_query = select(SourcingAccountRecord).where(SourcingAccountRecord.is_test.is_(False))
    other_query = select(SourcingOtherRecord)
    if only is not None:
        # A deal with no company is matched by the name in its title, which only Python can normalize: those are few.
        deal_query = deal_query.where(or_(DealRecord.company_id.in_(matched_ids), DealRecord.company_id.is_(None)))
        row_query = row_query.where(or_(SourcingAccountRecord.domain.in_(list(only.domains)), SourcingAccountRecord.company_id.in_(matched_ids), func.lower(SourcingAccountRecord.company_name).in_(list(only.written))))
        other_query = other_query.where(or_(SourcingOtherRecord.domain.in_(list(only.domains)), func.lower(SourcingOtherRecord.company_name).in_(list(only.written))))
    deals = list((await session.scalars(deal_query)).all())
    rows = list((await session.scalars(row_query)).all())
    others = list((await session.scalars(other_query)).all())
    if only is not None:
        deals = [deal for deal in deals if deal.company_id in matched_ids or deal_company_name(deal.name) in only.names]

    deals_by_company: dict[uuid.UUID, list[DealRecord]] = {}
    for deal in deals:
        if deal.company_id:
            deals_by_company.setdefault(deal.company_id, []).append(deal)
    rows_by_company: dict[uuid.UUID, list[SourcingAccountRecord]] = {}
    rows_by_domain: dict[str, list[SourcingAccountRecord]] = {}
    for row in rows:
        rows_by_domain.setdefault(row.domain, []).append(row)
        if row.company_id:
            rows_by_company.setdefault(row.company_id, []).append(row)
    ruled_out = {other.domain: other for other in others}

    skip = SkipList()
    standing = await excluded.rows(session)  # Excluded companies (a competitor, a partner-led company): never sourced, even when not in the CRM yet
    standing_by_key = {**{row.domain.lower(): row for row in standing}, **{row.company_id: row for row in standing if row.company_id}}

    def exclude_domain(domain: str, found: Excluded) -> None:
        skip.crm_domains.setdefault(domain, found)
        skip.entries.setdefault(domain, KnownEntry(domain, found.status, found.reason, found.status_date, found.review_after))

    for company in companies:
        domains = _company_domains(company)
        norm = normalize_name(company.name)
        company_deals = deals_by_company.get(company.id, [])
        company_rows = {row.id: row for row in [*rows_by_company.get(company.id, []), *(row for domain in domains for row in rows_by_domain.get(domain, []))]}.values()
        states = [_deal_state(deal, active, windows) for deal in company_deals]
        holding = [state for state in states if state.until is None or state.until > today]
        rows_holding = [row for row in company_rows if _queue_hold(row, today)]
        listed = standing_by_key.get(company.id) or next((standing_by_key[domain] for domain in domains if domain in standing_by_key), None)
        if company.disposition == "do_not_target":
            found = Excluded("do_not_target", "Account marked do not target", company.id, company.name)
        elif listed is not None:
            found = Excluded("do_not_target", f"Excluded company: {excluded.word(listed.code)}", company.id, company.name)
        elif holding:
            # The hold with no end, else the one that ends last, is the reason to report.
            state = max(holding, key=lambda s: (s.until is None, s.until or date.min))
            found = Excluded(state.status, state.reason, company.id, company.name, state.status_date, state.until)
        elif rows_holding:
            found = Excluded(rows_holding[0].status, "Already in a sourcing queue", company.id, company.name, review_after=rows_holding[0].review_after)
        elif any(domain in ruled_out for domain in domains):
            # Researched again and ruled out again: without this it would come back every day.
            found = Excluded("other", "Ruled out by an earlier run", company.id, company.name)
        elif states or company_rows:
            returning = Returning(company.id, company.name)
            for domain in domains:
                skip.returning_domains[domain] = returning
            if norm:
                skip.returning_names[norm] = returning
            continue
        else:
            created = company.created_at.date() if company.created_at else None
            found = Excluded("company_record", "Company already in the CRM", company.id, company.name, created)
        for domain in domains:
            exclude_domain(domain, found)
        if norm:
            skip.crm_names.setdefault(norm, found)
        skip.known_names.add(company.name)

    # A deal with no company still names one; deals on a company were covered with it.
    for deal in deals:
        if deal.company_id:
            continue
        state = _deal_state(deal, active, windows)
        if state.until is not None and state.until <= today:
            continue
        norm = deal_company_name(deal.name)
        if norm:
            skip.crm_names.setdefault(norm, Excluded(state.status, state.reason, None, deal.name, state.status_date, state.until, kind="deal"))
            skip.known_names.add(str(deal.name).split(" - ", 1)[0].strip())

    for row in rows:
        if _queue_hold(row, today):
            skip.entries.setdefault(row.domain, KnownEntry(row.domain, row.status, "Already in a sourcing queue", row.created_at.date() if row.created_at else None, row.review_after))
            skip.known_names.add(row.company_name)
    for row in standing:  # an excluded company that is not in the CRM is skipped by its domain and name too
        skip.entries.setdefault(row.domain, KnownEntry(row.domain, "do_not_target", f"Excluded company: {excluded.word(row.code)}", row.created_at.date(), None))
        skip.known_names.add(row.name)
    for other in others:
        skip.entries.setdefault(other.domain, KnownEntry(other.domain, "other", other.reason or f"Ruled out by an earlier run ({other.verdict or 'no verdict'})", other.created_at.date() if other.created_at else None))
        if other.company_name:
            skip.known_names.add(other.company_name)
    return skip


def entries_for_api(skip: SkipList) -> list[dict[str, Any]]:
    return [
        {"domain": entry.domain, "status": entry.status, "reason": entry.reason, "status_date": entry.status_date, "review_after": entry.review_after}
        for _, entry in sorted(skip.entries.items())
    ]


def candidates_from(items: list[tuple[str, str]]) -> Candidates:
    """From (domain, name) pairs as the caller wrote them."""
    return Candidates(
        domains=frozenset(domain for domain in (root_domain(raw) for raw, _ in items) if domain),
        names=frozenset(norm for norm in (normalize_name(name) for _, name in items) if norm),
        written=frozenset(name.strip().lower() for _, name in items if name.strip()),
    )


def verdict_for(skip: SkipList, domain_value: str, name_value: str) -> dict[str, Any]:
    """What the gate and the skip list say about one candidate, in the order the gate decides: a returning company first, then a held domain, then a held name."""
    domain, written = root_domain(domain_value), name_value.strip()
    norm = normalize_name(written)
    answer: dict[str, Any] = {"domain": domain or None, "name": written or None, "known": False, "returning": False, "match": None, "status": None, "reason": None, "review_after": None, "company_id": None, "matched_name": None}
    if not domain and not norm:
        return {**answer, "invalid": True}
    by_domain = skip.crm_domains.get(domain) if domain else None
    back = skip.returning_domains.get(domain) if domain else None
    if by_domain is None and back is None and norm:
        back = skip.returning_names.get(norm)
    if back is not None:
        return {**answer, "returning": True, "company_id": str(back.company_id), "matched_name": back.name, "status": "returning", "reason": "Its holds have expired; research may look again", "match": "domain" if domain in skip.returning_domains else "name"}
    if by_domain is not None:
        return {**answer, "known": True, "match": "domain", "status": by_domain.status, "reason": by_domain.reason, "review_after": by_domain.review_after, "company_id": str(by_domain.company_id) if by_domain.company_id else None, "matched_name": by_domain.name}
    entry = skip.entries.get(domain) if domain else None
    if entry is not None:
        return {**answer, "known": True, "match": "domain", "status": entry.status, "reason": entry.reason, "review_after": entry.review_after}
    by_name = skip.crm_names.get(norm) if norm else None
    if by_name is not None:
        return {**answer, "known": True, "match": "name", "status": by_name.status, "reason": by_name.reason, "review_after": by_name.review_after, "company_id": str(by_name.company_id) if by_name.company_id else None, "matched_name": by_name.name}
    if norm and norm in {normalize_name(name) for name in skip.known_names}:
        return {**answer, "known": True, "match": "name", "status": "other", "reason": "Already in a sourcing queue or ruled out by an earlier run"}
    return answer
