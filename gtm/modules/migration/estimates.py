"""The estimate panel (spec 31.16, 31.17, 31.18): Part 1, the held accounts and the older ones side by side, read before anything spends. The spend is the most the per-account guards allow, not a forecast."""
from __future__ import annotations

from typing import Any, NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility, guards
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.schemas import AccountSpend, EstimateSide, ProspectingEstimate, RepEstimate
from gtm.modules.migration.vocabulary import M5
from gtm.modules.prospect_runs.batches import LARGE_ACCOUNT, LARGE_TARGET
from gtm.modules.prospect_runs.vocabulary import TARGET_COUNT
from gtm.platform.identity import UserRecord

SHOWN_ACCOUNTS = 10
# What FullEnrich charges for each find, on the look-ups MoltSets can't answer. A miss costs nothing, so this is the ceiling.
FULLENRICH_PER_EMAIL, FULLENRICH_PER_MOBILE = 1, 10
# Spec 31.18's sanity check (v3.6, with nobody held): Claude's consolidated export of 31 Oct. The CRM should land close to these after M2b.
EXPORT_31_OCT: dict[str, dict[str, int]] = {
    "part_1": {"accounts": 312, "new": 139, "fill": 28, "enrich": 112, "skip": 33, "contacts_with_gaps": 438, "directors_missing_phone": 272},
    "older_review": {"accounts": 255, "new": 46, "fill": 21, "enrich": 143, "skip": 45, "contacts_with_gaps": 507, "directors_missing_phone": 286},
    "left_out": {eligibility.SKIP_LATE: 26, eligibility.SKIP_PAST: 791, eligibility.SKIP_UNASSIGNED: 74},
}
_p = MigrationAccountPlanRecord


class Spend(NamedTuple):
    records: int
    tokens: int
    searches: int
    credits: int


def expected(mode: str, detail: dict[str, Any], employees: int | None, budgets: dict[str, int]) -> Spend:
    """The most one account could use, by the guards in 31.10. An enrichment only looks up what's missing, and a search can also find as many new people as the target allows."""
    emails, mobiles, linkedin = (int(detail.get(name) or 0) for name in ("missing_emails", "missing_mobiles", "missing_linkedin"))
    if mode == eligibility.ENRICH:
        return Spend(emails + mobiles + linkedin, mobiles, 0, emails * FULLENRICH_PER_EMAIL + mobiles * FULLENRICH_PER_MOBILE)
    if mode in (eligibility.FILL, eligibility.NEW):
        target = LARGE_TARGET if (employees or 0) >= LARGE_ACCOUNT else TARGET_COUNT
        found = max(0, target - int(detail.get("contacts") or 0))
        return Spend(budgets["moltsets_records_per_account_stop"], found + mobiles, budgets["exa_per_account"], (found + emails) * FULLENRICH_PER_EMAIL + (found + mobiles) * FULLENRICH_PER_MOBILE)
    return Spend(0, 0, 0, 0)


def _add(side: EstimateSide, reps: dict[str, RepEstimate], spends: list[AccountSpend], row: tuple[Any, ...], budgets: dict[str, int]) -> None:
    plan, company, employees, owner = row
    detail = plan.detail or {}
    name = owner or "Unassigned"
    rep = reps.setdefault(name, RepEstimate(name=name))
    side.accounts += 1
    setattr(side, plan.mode, getattr(side, plan.mode) + 1)
    setattr(rep, plan.mode, getattr(rep, plan.mode) + 1)
    for field, key in (("contacts_with_gaps", "contacts_with_gaps"), ("missing_emails", "missing_emails"), ("missing_phones", "missing_phones"), ("missing_linkedin", "missing_linkedin"), ("directors_missing_phone", "missing_mobiles")):
        setattr(side, field, getattr(side, field) + int(detail.get(key) or 0))
    if plan.status not in (eligibility.PLANNED, eligibility.HELD, *eligibility.OLDER_WAITING) or eligibility.resting_status(plan.mode, detail) != eligibility.PLANNED:
        return
    used = expected(plan.mode, detail, employees, budgets)
    for target in (side, rep):
        target.moltsets_records += used.records
        target.moltsets_phone_tokens += used.tokens
        target.exa_searches += used.searches
        target.fullenrich_credits += used.credits
    spends.append(AccountSpend(company_id=plan.company_id, company=company, owner=name, mode=plan.mode, moltsets_records=used.records, moltsets_phone_tokens=used.tokens, exa_searches=used.searches, fullenrich_credits=used.credits))


def _finish(side: EstimateSide, reps: dict[str, RepEstimate], spends: list[AccountSpend], budgets: dict[str, int]) -> EstimateSide:
    per_window, per_day = budgets["moltsets_records_per_5_hours"], budgets["exa_per_day"]
    side.hours_at_records_budget = round(side.moltsets_records / per_window * 5, 1) if per_window else None
    side.days_at_exa_budget = round(side.exa_searches / per_day, 1) if per_day else None
    side.by_rep = [reps[name] for name in sorted(reps)]
    spends.sort(key=lambda item: (item.moltsets_records, item.exa_searches, item.moltsets_phone_tokens), reverse=True)
    side.largest = spends[:SHOWN_ACCOUNTS]
    return side


async def build(session: AsyncSession, state: MigrationSettingsRecord, hold: set[str] | None = None) -> ProspectingEstimate:
    """Accounts by mode and rep on each side, and what the rest of them could cost. ``hold`` is a list Rakesh is still choosing: what's already held stays held whatever it says."""
    budgets = guards.budgets_of(state)
    rows = (await session.execute(select(_p, AccountRecord.name, AccountRecord.employee_count, UserRecord.name).join(AccountRecord, AccountRecord.id == _p.company_id).outerjoin(UserRecord, UserRecord.id == _p.owner_id))).all()
    first, held, older = EstimateSide(), EstimateSide(), EstimateSide()
    first_reps: dict[str, RepEstimate] = {}
    held_reps: dict[str, RepEstimate] = {}
    older_reps: dict[str, RepEstimate] = {}
    first_spends: list[AccountSpend] = []
    held_spends: list[AccountSpend] = []
    older_spends: list[AccountSpend] = []
    for row in rows:
        plan = row[0]
        if plan.status in eligibility.OLDER_WAITING:
            _add(older, older_reps, older_spends, row, budgets)
            continue
        if (plan.detail or {}).get("older_review"):
            # Annie's decided it, so it isn't waiting, and it was never part of this run (spec 31.18).
            continue
        waits = plan.status == eligibility.HELD or (plan.status in (eligibility.PLANNED, eligibility.SKIPPED) and eligibility.is_held_by(plan.detail, hold or set()))
        if waits:
            _add(held, held_reps, held_spends, row, budgets)
        else:
            _add(first, first_reps, first_spends, row, budgets)
    first = _finish(first, first_reps, first_spends, budgets)
    held = _finish(held, held_reps, held_spends, budgets)
    older = _finish(older, older_reps, older_spends, budgets)
    left = await guards.tokens_left(session)
    wanted = first.moltsets_phone_tokens + held.moltsets_phone_tokens
    warning = None
    if left is not None and wanted > left:
        warning = f"These could use up to {wanted:,} phone tokens, and {left:,} are left. Below {budgets['moltsets_tokens_floor']} left, phones are no longer asked of MoltSets and Apollo fills them instead."
    planning = await session.get(MigrationJobRecord, M5)
    return ProspectingEstimate(part_1=first, held=held, older_review=older, left_out=(planning.report or {}).get("left_out_by_reason") or {} if planning is not None else {}, moltsets_tokens_left=left, tokens_warning=warning, export_31_oct=EXPORT_31_OCT)
