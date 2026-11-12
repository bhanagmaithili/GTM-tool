"""M5 (spec 31.7, 31.17): which accounts prospecting may run for, and what it does on each. Open deals before POC and assigned accounts with no deal, and only what's missing."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import Select, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.intent.vocabulary import MQL_STAGE
from gtm.modules.migration import journal, titles
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationBatchRecord, MigrationSettingsRecord
from gtm.modules.prospect_runs.payload import is_suppressed
from gtm.modules.prospect_runs.vocabulary import MIN_READY
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord

SKIP, FILL, NEW, ENRICH = "skip", "fill", "new", "enrich"
MODES = (NEW, FILL, ENRICH, SKIP)
RUNS = (NEW, FILL, ENRICH)
PLANNED, SKIPPED, QUEUED, RUNNING, DONE, FAILED, HELD = "planned", "skipped", "queued", "running", "done", "failed", "held"
HELD_LABEL = "held - waiting for rep data"
SKIP_LATE, SKIP_PAST, SKIP_UNASSIGNED, REVIEW_LATER = "skip_late_stage", "skip_past", "skip_unassigned", "review_later"
# Waiting for Annie, or her call on it (spec 31.18). Approved goes to Studio as soon as the guards allow. The other three never do.
OLDER, NOT_NOW, DROPPED, APPROVED = "older_review", "not_now", "dropped", "approved"
OLDER_WAITING = (OLDER, NOT_NOW)
OLDER_NOT_RUN = (*OLDER_WAITING, DROPPED)
# Agency's accounts put in Annie's queue by gtm/tools/send_agency_to_older_review.py: planning leaves Agency out, so it mustn't drop them.
AGENCY_REVIEW = "agency_review"
NO_OWNER_REVIEW = "no_owner_review"  # sent to Annie's queue with no AE or SDR, to be qualified first (gtm/tools/send_to_older_review.py)
RECENT_FROM = date(2026, 9, 1)
REP_ROLES = frozenset({"ae", "sdr"})
ELIGIBLE_STAGES = frozenset({"discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done", "qualified_lead", MQL_STAGE})
LATE_STAGES = frozenset({"poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "workshop", "msa_review", "closed_won"})
PAST_STATUSES = frozenset({"not_a_fit", "cold", "dnd", "reach_out_later"})
# Once it's been to Studio, or failed and is waiting for a retry, a new pass leaves it alone: nothing runs twice (spec 31.17).
_STARTED = (QUEUED, RUNNING, DONE, FAILED, APPROVED)
_p = MigrationAccountPlanRecord
_COMPANIES = text("SELECT id, name, domain, assigned_to_id, sdr_id, disposition, account_status, created_at, sdr_assigned_at FROM companies WHERE deleted_at IS NULL")
# Only the audit trail says when an AE got an account, and only since it was turned on. The latest change is to whoever has it now.
_AE_ASSIGNED = text("SELECT DISTINCT ON (row_id) row_id, occurred_at AT TIME ZONE 'UTC' AS at FROM audit_log WHERE table_name = 'companies' AND changes ? 'assigned_to_id' ORDER BY row_id, occurred_at DESC")
_DEALS = text("SELECT company_id, stage, assigned_to_id, sdr_id, deleted_at IS NULL AS live FROM deals WHERE company_id IS NOT NULL")


@dataclass
class AccountPlan:
    company_id: uuid.UUID
    owner_id: uuid.UUID | None
    owner_name: str
    mode: str
    detail: dict[str, Any]
    classify: list[tuple[uuid.UUID, str, str]] = field(default_factory=list)
    older: bool = False


@dataclass
class Plan:
    accounts: list[AccountPlan] = field(default_factory=list)
    left_out: dict[str, int] = field(default_factory=dict)

    def report(self) -> dict[str, Any]:
        modes = dict.fromkeys(MODES, 0)
        reps: dict[str, dict[str, int]] = {}
        run = [account for account in self.accounts if not account.older]
        for account in run:
            modes[account.mode] += 1
            rep = reps.setdefault(account.owner_name, dict.fromkeys(MODES, 0))
            rep[account.mode] += 1
        return {"eligible": len(self.accounts), "older_review": len(self.accounts) - len(run), **modes, "left_out": sum(self.left_out.values()), "left_out_by_reason": self.left_out, "by_rep": [{"name": name, **numbers} for name, numbers in sorted(reps.items())]}


def _deal_rank(deal: Any) -> int:
    if deal.stage in LATE_STAGES:
        return 3
    if deal.stage == MQL_STAGE:
        return 0
    return 2 if deal.stage in ELIGIBLE_STAGES else 1


def _deciding_deal(deals: list[Any]) -> Any | None:
    """With more than one deal, the most advanced open one decides. A customer or a POC outranks a new demo, so nothing's spent on them. A Marketing lead counts as no deal (spec 31.17), so a past deal beside it still makes the account past."""
    return max((deal for deal in deals if deal.live), key=_deal_rank, default=None)


def _ignored_until_later(today: date) -> Select:
    """Accounts ignored in Account Research until a date that hasn't come. Past it, they're free again."""
    s = SourcingAccountRecord
    return select(s.company_id).where(s.status == "ignored", s.review_after > today, s.company_id.is_not(None), s.is_test.is_(False))


def set_aside(today: date) -> Select:
    """Accounts someone's said to leave alone. That outranks a plan made before they said so, so prospecting checks it as it picks too."""
    return select(AccountRecord.id).where(AccountRecord.disposition == "do_not_target").union(_ignored_until_later(today))


def _left_out(company: Any, roles: dict[uuid.UUID, str], deals: list[Any]) -> str | None:
    deal = _deciding_deal(deals)
    if deals and deal is None:
        return SKIP_PAST
    if deal is not None and deal.stage in LATE_STAGES:
        return SKIP_LATE
    if deal is not None and deal.stage not in ELIGIBLE_STAGES:
        return SKIP_PAST
    if company.disposition == "do_not_target":
        return "do_not_target"
    if (company.domain or "").lower().endswith(UNRESOLVED_DOMAIN_SUFFIX):
        return "unknown_domain"
    if deal is None and (company.account_status or "").lower() in PAST_STATUSES:
        return SKIP_PAST
    owners = [roles.get(owner) for owner in (company.assigned_to_id, company.sdr_id) if owner]
    if "agency" in owners:
        return "agency"
    if deal is not None and deal.stage != MQL_STAGE:
        return None
    # A Marketing lead only counts once someone's on it, on the account or its deal, as with no deal at all (spec 31.17).
    if deal is not None:
        owners += [roles.get(owner) for owner in (deal.assigned_to_id, deal.sdr_id) if owner]
    if not owners:
        return SKIP_UNASSIGNED
    return None if REP_ROLES & set(owners) else "owner_not_ae_or_sdr"


def recent_date(company: Any, ae_assigned: dict[uuid.UUID, datetime]) -> date | None:
    """The latest of when its current SDR and AE got it and when it was created (spec 31.18)."""
    found = (company.created_at, company.sdr_assigned_at if company.sdr_id else None, ae_assigned.get(company.id) if company.assigned_to_id else None)
    dates = [when for when in found if when]
    return max(dates).date() if dates else None


def _is_older(deal: Any | None, recent: date | None) -> bool:
    """A live deal always runs, whatever its dates. A Marketing lead counts as no deal, as it does in 31.17."""
    if deal is not None and deal.stage != MQL_STAGE:
        return False
    return recent is None or recent < RECENT_FROM


def _open_deals(deals: list[Any]) -> list[Any]:
    return [deal for deal in deals if deal.live and deal.stage in ELIGIBLE_STAGES]


def _owners(company: Any, deals: list[Any]) -> list[uuid.UUID]:
    """Everyone a hold could be for: the AE and SDR on the account and on its open deals (spec 31.17)."""
    found = [company.sdr_id, company.assigned_to_id]
    for deal in _open_deals(deals):
        found += [deal.sdr_id, deal.assigned_to_id]
    return [owner for owner in dict.fromkeys(found) if owner]


def _gaps(people: list[ProspectRecord]) -> dict[str, int]:
    """What's missing. Any missing phone is a gap, though only a Director-and-above's gets looked up (spec 31.17)."""
    no_email = {person.id for person in people if not (person.email or "").strip() or person.email_status == "bounced"}
    no_phone = {person.id for person in people if not (person.phone or "").strip()}
    no_linkedin = {person.id for person in people if not (person.linkedin_url or "").strip()}
    return {
        "contacts_with_gaps": len(no_email | no_phone | no_linkedin), "missing_emails": len(no_email), "missing_phones": len(no_phone), "missing_linkedin": len(no_linkedin),
        "missing_mobiles": sum(1 for person in people if person.id in no_phone and titles.director_or_above(person.title)),
    }  # fmt: skip


def lookups(detail: dict[str, Any]) -> int:
    return sum(int(detail.get(name) or 0) for name in ("missing_emails", "missing_mobiles", "missing_linkedin"))


def _decide(people: list[ProspectRecord], today: Any) -> tuple[str, dict[str, Any], list[tuple[uuid.UUID, str, str]]]:
    """New, fill, enrich or skip, by how many contacts the account has and what they're missing. Someone with no status is read from their title."""
    classify: list[tuple[uuid.UUID, str, str]] = []
    ready = 0
    kept = [person for person in people if not is_suppressed(person, today)]
    for person in kept:
        status = person.prospect_status
        if status is None:
            match, role = titles.read(person.title)
            status = titles.status_for(match)
            classify.append((person.id, match, role))
        ready += status == "ready"
    gaps = _gaps(kept)
    detail = {"contacts": len(kept), "ready": ready, **gaps}
    if not kept:
        return NEW, detail, classify
    if len(kept) < MIN_READY:
        return FILL, detail, classify
    return (ENRICH if gaps["contacts_with_gaps"] else SKIP), detail, classify


def _asked_to_fill(people: list[ProspectRecord], mode: str, detail: dict[str, Any], today: Any) -> tuple[str, dict[str, Any]]:
    """Contacts from a tab marked for fill mean prospecting only finds what they're missing, with no search, whatever else the account lacks (handoff log, 2026-10-31)."""
    marked = [person for person in people if (person.enrichment_data or {}).get("migration_role") == "fill" and not is_suppressed(person, today)]
    if not marked:
        return mode, detail
    gaps = _gaps(marked)
    return (ENRICH if gaps["contacts_with_gaps"] else SKIP), {**detail, **gaps, "asked_to_fill": len(marked)}


def _rep_of(owners: list[uuid.UUID], roles: dict[uuid.UUID, str]) -> uuid.UUID | None:
    return next((owner for owner in owners if roles.get(owner) in REP_ROLES), None)


async def build(session: AsyncSession, now: datetime) -> Plan:
    plan = Plan()
    users = (await session.execute(text("SELECT id, name, role FROM users"))).all()
    roles = {user.id: user.role for user in users}
    names = {user.id: user.name for user in users}
    deals: dict[uuid.UUID, list[Any]] = {}
    for deal in (await session.execute(_DEALS)).all():
        deals.setdefault(deal.company_id, []).append(deal)
    ae_assigned = {row.row_id: row.at for row in (await session.execute(_AE_ASSIGNED)).all()}
    candidates = []
    later = set((await session.scalars(_ignored_until_later(now.date()))).all())
    for company in (await session.execute(_COMPANIES)).all():
        reason = _left_out(company, roles, deals.get(company.id, [])) or (REVIEW_LATER if company.id in later else None)
        if reason:
            plan.left_out[reason] = plan.left_out.get(reason, 0) + 1
        else:
            candidates.append(company)
    people: dict[uuid.UUID, list[ProspectRecord]] = {}
    if candidates:
        for person in (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_([company.id for company in candidates])))).all():
            people.setdefault(person.company_id, []).append(person)
    for company in candidates:
        mode, detail, classify = _decide(people.get(company.id, []), now.date())
        mode, detail = _asked_to_fill(people.get(company.id, []), mode, detail, now.date())
        owners = _owners(company, deals.get(company.id, []))
        owner = _rep_of(owners, roles)
        deal = _deciding_deal(deals.get(company.id, []))
        recent = recent_date(company, ae_assigned)
        older = _is_older(deal, recent)
        detail = {**detail, "owners": [str(person) for person in owners], "deal_stage": deal.stage if deal is not None else None, "recent_date": recent.isoformat() if recent else None, **({"older_review": True} if older else {})}
        plan.accounts.append(AccountPlan(company.id, owner, names.get(owner, "Unassigned"), mode, detail, classify, older))
    return plan


def resting_status(mode: str, detail: dict[str, Any]) -> str:
    """Where an account goes when nothing's holding it. An enrichment with nothing it's allowed to look up has nothing to send to Studio."""
    return SKIPPED if mode == SKIP or (mode == ENRICH and not lookups(detail)) else PLANNED


def held_users(state: MigrationSettingsRecord) -> set[str]:
    """Who's held right now. Once they've been released, a later pass doesn't hold their accounts again."""
    return set() if state.held_released_at else {str(user) for user in state.held_user_ids or []}


def is_held_by(detail: dict[str, Any] | None, users: set[str]) -> bool:
    return bool(users & set((detail or {}).get("owners") or []))


async def save(session: AsyncSession, batch: MigrationBatchRecord, plan: Plan, now: datetime, held: set[str]) -> None:
    """Each account's plan, with anything already under way left as it is. Contacts it read a status for are journaled, so Undo takes that back."""
    keep = plan.accounts
    wanted = {account.company_id for account in keep}
    decided: dict[uuid.UUID, str] = {}
    # Accounts a tool put in Annie's queue (Agency's, or with nobody on them): planning mustn't turn them back into runs.
    queued: dict[uuid.UUID, MigrationAccountPlanRecord] = {}
    for row in (await session.scalars(select(_p).where(_p.status.in_((PLANNED, HELD, SKIPPED, *OLDER_NOT_RUN))))).all():
        if row.status in OLDER_NOT_RUN and ((row.detail or {}).get(AGENCY_REVIEW) or (row.detail or {}).get(NO_OWNER_REVIEW)):
            queued[row.company_id] = row
        if row.company_id in wanted:
            if row.status in (NOT_NOW, DROPPED):
                decided[row.company_id] = row.status
        elif row.status != DROPPED and not ((row.detail or {}).get(AGENCY_REVIEW) or (row.detail or {}).get(NO_OWNER_REVIEW)):
            await session.delete(row)
    for account in keep:
        for contact_id, match, role in account.classify:
            current = await journal.read_row(session, "contacts", {"id": str(contact_id)})
            if current is None or current.get("prospect_status") is not None:
                continue
            changes = {"prospect_status": titles.status_for(match), "persona_match": current.get("persona_match") or match, "buying_role": current.get("buying_role") or role, "migration_batch_id": str(batch.id), "updated_at": now.isoformat()}
            await journal.update_row(session, batch, "contacts", {"id": str(contact_id)}, changes, now)
        # Annie's call stands while it's still an older account. Given a live deal or a new rep, it runs like any other.
        status = decided.get(account.company_id, OLDER) if account.older else HELD if is_held_by(account.detail, held) else resting_status(account.mode, account.detail)
        detail = account.detail
        if account.company_id in queued:
            theirs = queued[account.company_id]
            status = theirs.status
            detail = {**detail, **{key: value for key, value in (theirs.detail or {}).items() if key in (AGENCY_REVIEW, NO_OWNER_REVIEW, "note", "older_review")}}
        statement = insert(_p).values(company_id=account.company_id, owner_id=account.owner_id, mode=account.mode, detail=detail, status=status, tries=0, updated_at=now)
        await session.execute(statement.on_conflict_do_update(
            index_elements=[_p.company_id],
            set_={"owner_id": account.owner_id, "mode": account.mode, "detail": detail, "status": status, "updated_at": now},
            where=_p.status.not_in(_STARTED),
        ))  # fmt: skip


async def hold(session: AsyncSession, users: set[str], now: datetime) -> int:
    """Start prospecting: everything these people own waits for Part 2, whatever its mode (spec 31.17)."""
    rows = (await session.scalars(select(_p).where(_p.status.in_((PLANNED, SKIPPED))))).all()
    held = [row for row in rows if is_held_by(row.detail, users)]
    for row in held:
        row.status, row.updated_at = HELD, now
    return len(held)


async def release(session: AsyncSession, now: datetime) -> int:
    """Part 2: what was held goes back to what its own mode says."""
    rows = (await session.scalars(select(_p).where(_p.status == HELD))).all()
    for row in rows:
        row.status, row.updated_at = resting_status(row.mode, row.detail or {}), now
    return len(rows)
