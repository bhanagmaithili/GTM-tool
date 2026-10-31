"""M5 (spec 31.7): which accounts prospecting runs for, and what it looks up. No deal at any stage, an AE or SDR as owner, and only what's missing."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.migration import journal, titles
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationBatchRecord
from gtm.modules.migration.vocabulary import M2
from gtm.modules.prospect_runs.payload import is_suppressed
from gtm.modules.prospect_runs.vocabulary import MIN_READY
from gtm.modules.prospects.models import ProspectRecord

SKIP, FILL, NEW = "skip", "fill", "new"
PLANNED, SKIPPED, QUEUED, RUNNING, DONE, FAILED = "planned", "skipped", "queued", "running", "done", "failed"
REP_ROLES = frozenset({"ae", "sdr"})
_STARTED = (QUEUED, RUNNING, DONE)
_p = MigrationAccountPlanRecord
_COMPANIES = text("SELECT id, name, domain, assigned_to_id, sdr_id, disposition FROM companies WHERE deleted_at IS NULL")
_DEALS = text("SELECT company_id, bool_or(deleted_at IS NULL) AS live FROM deals WHERE company_id IS NOT NULL GROUP BY company_id")


@dataclass
class AccountPlan:
    company_id: uuid.UUID
    owner_id: uuid.UUID | None
    owner_name: str
    mode: str
    detail: dict[str, Any]
    waits_for_sheet: bool
    classify: list[tuple[uuid.UUID, str, str]] = field(default_factory=list)


@dataclass
class Plan:
    accounts: list[AccountPlan] = field(default_factory=list)
    left_out: dict[str, int] = field(default_factory=dict)

    def report(self) -> dict[str, Any]:
        modes = {SKIP: 0, FILL: 0, NEW: 0}
        waiting = 0
        reps: dict[str, dict[str, int]] = {}
        for account in self.accounts:
            modes[account.mode] += 1
            waiting += account.waits_for_sheet
            rep = reps.setdefault(account.owner_name, {SKIP: 0, FILL: 0, NEW: 0, "waiting": 0})
            rep[account.mode] += 1
            rep["waiting"] += account.waits_for_sheet
        return {"eligible": len(self.accounts), **modes, "waiting_for_sheet": waiting, "left_out": sum(self.left_out.values()), "left_out_by_reason": self.left_out, "by_rep": [{"name": name, **numbers} for name, numbers in sorted(reps.items())]}


def _left_out(company: Any, roles: dict[uuid.UUID, str], deals: dict[uuid.UUID, bool]) -> str | None:
    if company.id in deals:
        return "has_a_deal" if deals[company.id] else "has_a_deal_in_trash"
    if company.disposition == "do_not_target":
        return "do_not_target"
    if (company.domain or "").lower().endswith(UNRESOLVED_DOMAIN_SUFFIX):
        return "unknown_domain"
    owners = [roles.get(owner) for owner in (company.assigned_to_id, company.sdr_id) if owner]
    if not owners:
        return "unassigned"
    if "agency" in owners:
        return "agency"
    return None if REP_ROLES & set(owners) else "owner_not_ae_or_sdr"


def _owner(company: Any, roles: dict[uuid.UUID, str]) -> uuid.UUID | None:
    return next((owner for owner in (company.sdr_id, company.assigned_to_id) if owner and roles.get(owner) in REP_ROLES), None)


def _decide(people: list[ProspectRecord], today: Any) -> tuple[str, dict[str, Any], list[tuple[uuid.UUID, str, str]]]:
    """Skip, fill or new, for an account's people as they'd stand. Someone with no status is read from their title."""
    classify: list[tuple[uuid.UUID, str, str]] = []
    ready = []
    buyer = champion = False
    for person in people:
        if is_suppressed(person, today):
            continue
        match, role = titles.read(person.title)
        status = person.prospect_status
        if status is None:
            status = titles.status_for(match)
            classify.append((person.id, match, role))
        if status != "ready":
            continue
        ready.append(person)
        role = person.buying_role or role
        buyer = buyer or role == "economic_buyer"
        champion = champion or role == "champion"
    no_email = sum(1 for person in ready if not (person.email or "").strip() or person.email_status == "bounced")
    no_mobile = sum(1 for person in ready if titles.director_or_above(person.title) and not (person.phone or "").strip())
    detail = {"ready": len(ready), "buyer": buyer, "champion": champion, "missing_emails": no_email, "missing_mobiles": no_mobile}
    if len(ready) < MIN_READY or not buyer or not champion:
        return NEW, detail, classify
    return (FILL if no_email or no_mobile else SKIP), detail, classify


def _asked_to_fill(people: list[ProspectRecord], mode: str, detail: dict[str, Any], today: Any) -> tuple[str, dict[str, Any]]:
    """Contacts from a tab marked for fill mean prospecting only finds what they're missing, whatever else the account lacks (handoff log, 2026-10-31)."""
    marked = [person for person in people if (person.enrichment_data or {}).get("migration_role") == "fill" and not is_suppressed(person, today)]
    if not marked:
        return mode, detail
    emails = sum(1 for person in marked if not (person.email or "").strip() or person.email_status == "bounced")
    phones = sum(1 for person in marked if not (person.phone or "").strip())
    return (FILL if emails or phones else SKIP), {**detail, "missing_emails": emails, "missing_mobiles": phones, "asked_to_fill": len(marked)}


async def build(session: AsyncSession, now: datetime, *, sheets_closed: bool) -> Plan:
    plan = Plan()
    users = (await session.execute(text("SELECT id, name, role FROM users"))).all()
    roles = {user.id: user.role for user in users}
    names = {user.id: user.name for user in users}
    deals = {row.company_id: row.live for row in (await session.execute(_DEALS)).all()}
    sent = {row[0] for row in (await session.execute(select(MigrationBatchRecord.rep_id).where(MigrationBatchRecord.job_key == M2, MigrationBatchRecord.status == "open", MigrationBatchRecord.rep_id.is_not(None)))).all()}
    candidates = []
    for company in (await session.execute(_COMPANIES)).all():
        reason = _left_out(company, roles, deals)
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
        owner = _owner(company, roles)
        reps = {rep for rep in (company.assigned_to_id, company.sdr_id) if rep and roles.get(rep) in REP_ROLES}
        waits = not sheets_closed and mode != SKIP and not (reps & sent)
        plan.accounts.append(AccountPlan(company.id, owner, names.get(owner, "Unassigned"), mode, detail, waits, classify))
    return plan


async def save(session: AsyncSession, batch: MigrationBatchRecord, plan: Plan, now: datetime) -> None:
    """Each account's plan, with anything already under way left as it is. Contacts it read a status for are journaled, so Undo takes that back."""
    keep = plan.accounts
    wanted = {account.company_id for account in keep}
    stale = (await session.scalars(select(_p).where(_p.status == PLANNED))).all()
    for row in stale:
        if row.company_id not in wanted:
            await session.delete(row)
    for account in keep:
        for contact_id, match, role in account.classify:
            current = await journal.read_row(session, "contacts", {"id": str(contact_id)})
            if current is None or current.get("prospect_status") is not None:
                continue
            changes = {"prospect_status": titles.status_for(match), "persona_match": current.get("persona_match") or match, "buying_role": current.get("buying_role") or role, "migration_batch_id": str(batch.id), "updated_at": now.isoformat()}
            await journal.update_row(session, batch, "contacts", {"id": str(contact_id)}, changes, now)
        status = SKIPPED if account.mode == SKIP else PLANNED
        statement = insert(_p).values(company_id=account.company_id, owner_id=account.owner_id, mode=account.mode, detail=account.detail, waits_for_sheet=account.waits_for_sheet, status=status, tries=0, updated_at=now)
        await session.execute(statement.on_conflict_do_update(
            index_elements=[_p.company_id],
            set_={"owner_id": account.owner_id, "mode": account.mode, "detail": account.detail, "waits_for_sheet": account.waits_for_sheet, "status": status, "updated_at": now},
            where=_p.status.not_in(_STARTED),
        ))  # fmt: skip
