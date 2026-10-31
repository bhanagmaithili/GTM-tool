"""The three start buttons, the prospecting lock and the estimate panel (spec 31.16). Nothing that spends credits starts until Rakesh clicks, and prospecting not until existing data is in."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility, guards
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.schemas import AccountSpend, ProspectingEstimate, RepEstimate, StartButton
from gtm.modules.migration.vocabulary import DONE, INTENT, M2B, M5, M6, M7, M8, PROSPECTING, RESOURCING, STUDIO_STARTERS
from gtm.modules.prospect_runs.batches import LARGE_ACCOUNT, LARGE_TARGET
from gtm.modules.prospect_runs.vocabulary import TARGET_COUNT
from gtm.platform.identity import UserRecord

BUTTONS: tuple[tuple[str, str, str], ...] = ((INTENT, "Start intent (M6)", M6), (RESOURCING, "Start re-sourcing (M8)", M8), (PROSPECTING, "Start prospecting (M7)", M7))
SHOWN_ACCOUNTS = 10
_p = MigrationAccountPlanRecord


def started_at(state: MigrationSettingsRecord, which: str) -> datetime | None:
    return getattr(state, f"{which}_started_at")


def started_by(state: MigrationSettingsRecord, which: str) -> uuid.UUID | None:
    return getattr(state, f"{which}_started_by")


def mark_started(state: MigrationSettingsRecord, which: str, by: uuid.UUID, now: datetime) -> None:
    setattr(state, f"{which}_started_at", now)
    setattr(state, f"{which}_started_by", by)
    state.updated_at = now


def prospecting_blocker(jobs: dict[str, MigrationJobRecord]) -> str | None:
    """Why prospecting can't start yet, in words for the page. Eligibility has to have run since the import, or it's counting without it."""
    imported, plan = jobs[M2B], jobs[M5]
    if imported.status != DONE:
        return "Waiting for existing data: import the folder first (M2b), so no credits go on what Beacon already has."
    if plan.status != DONE or (imported.finished_at and plan.finished_at and plan.finished_at < imported.finished_at):
        return "Dedupe, history and eligibility are running again over the imported data (M3 to M5)."
    return None


async def prospecting_held(session: AsyncSession) -> str | None:
    found = {job.key: job for job in (await session.scalars(select(MigrationJobRecord).where(MigrationJobRecord.key.in_((M2B, M5))).execution_options(populate_existing=True))).all()}
    return prospecting_blocker(found)


def buttons(state: MigrationSettingsRecord, jobs: dict[str, MigrationJobRecord], email: str) -> list[StartButton]:
    allowed = email.lower() in STUDIO_STARTERS
    found = []
    for which, label, job in BUTTONS:
        why = None
        if state.snapshot_confirmed_at is None:
            why = "Confirm the snapshot first."
        elif which == PROSPECTING:
            why = prospecting_blocker(jobs)
        if why is None and not allowed:
            why = "Only Rakesh can start this."
        at = started_at(state, which)
        found.append(StartButton(key=which, label=label, job=job, started_at=at, can_click=at is None and why is None, why_not=None if at else why))
    return found


def expected(mode: str, detail: dict[str, Any], employees: int | None, budgets: dict[str, int]) -> tuple[int, int, int]:
    """MoltSets records, phone tokens and Exa searches, at most, by the per-account guards (spec 31.10). A fill only looks up what's missing, with no search."""
    if mode == eligibility.FILL:
        emails, mobiles = int(detail.get("missing_emails") or 0), int(detail.get("missing_mobiles") or 0)
        return emails + mobiles, mobiles, 0
    if mode == eligibility.NEW:
        target = LARGE_TARGET if (employees or 0) >= LARGE_ACCOUNT else TARGET_COUNT
        return budgets["moltsets_records_per_account_stop"], max(0, target - int(detail.get("ready") or 0)), budgets["exa_per_account"]
    return 0, 0, 0


async def estimate(session: AsyncSession, state: MigrationSettingsRecord) -> ProspectingEstimate:
    """Eligible accounts by mode and by rep, what the rest of them could cost, and the ten that could cost the most. Only what's still to go counts towards the spend."""
    budgets = guards.budgets_of(state)
    rows = (await session.execute(select(_p, AccountRecord.name, AccountRecord.employee_count, UserRecord.name).join(AccountRecord, AccountRecord.id == _p.company_id).outerjoin(UserRecord, UserRecord.id == _p.owner_id))).all()
    modes = {eligibility.SKIP: 0, eligibility.FILL: 0, eligibility.NEW: 0}
    reps: dict[str, RepEstimate] = {}
    spends: list[AccountSpend] = []
    records = tokens = searches = waiting = 0
    for plan, company, employees, owner in rows:
        modes[plan.mode] = modes.get(plan.mode, 0) + 1
        name = owner or "Unassigned"
        rep = reps.setdefault(name, RepEstimate(name=name))
        setattr(rep, plan.mode, getattr(rep, plan.mode) + 1)
        if plan.status != eligibility.PLANNED:
            continue
        waiting += 1 if plan.waits_for_sheet else 0
        used = expected(plan.mode, plan.detail or {}, employees, budgets)
        records, tokens, searches = records + used[0], tokens + used[1], searches + used[2]
        rep.moltsets_records += used[0]
        rep.moltsets_phone_tokens += used[1]
        rep.exa_searches += used[2]
        spends.append(AccountSpend(company_id=plan.company_id, company=company, owner=name, mode=plan.mode, moltsets_records=used[0], moltsets_phone_tokens=used[1], exa_searches=used[2]))
    spends.sort(key=lambda item: (item.moltsets_records, item.exa_searches, item.moltsets_phone_tokens), reverse=True)
    per_window, per_day = budgets["moltsets_records_per_5_hours"], budgets["exa_per_day"]
    return ProspectingEstimate(
        moltsets_tokens_left=await guards.tokens_left(session), eligible=sum(modes.values()), skip=modes[eligibility.SKIP], fill=modes[eligibility.FILL], new=modes[eligibility.NEW], waiting_for_sheet=waiting, moltsets_records=records, moltsets_phone_tokens=tokens, exa_searches=searches,
        hours_at_records_budget=round(records / per_window * 5, 1) if per_window else None, days_at_exa_budget=round(searches / per_day, 1) if per_day else None, by_rep=[reps[name] for name in sorted(reps)], largest=spends[:SHOWN_ACCOUNTS],
    )  # fmt: skip
