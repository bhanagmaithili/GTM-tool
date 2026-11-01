"""Credit guards (spec 31.10): what Studio reports it used, against the budgets, and what counts as something going wrong."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration.models import MigrationSettingsRecord
from gtm.modules.sourcing.models import StudioRunRecord

RECORDS, TOKENS, EXA, HEYREACH, FULLENRICH = "moltsets_records", "moltsets_phone_tokens", "exa_searches", "heyreach_actions", "fullenrich_credits"
PROVIDERS = (RECORDS, TOKENS, EXA, HEYREACH, FULLENRICH)
TOKENS_LEFT = "moltsets_tokens_left"
DEFAULT_BUDGETS: dict[str, int] = {
    "moltsets_records_per_5_hours": 12_000, "moltsets_records_per_account_stop": 400, "moltsets_tokens_floor": 10,
    "exa_per_account": 6, "exa_per_account_stop": 8, "exa_per_day": 2_000, "heyreach_actions": 0,
    "fullenrich_per_day": 5_000, "fullenrich_per_account_stop": 300,
}  # fmt: skip
_RECENT_USAGE = text("SELECT usage FROM studio_run_log WHERE usage IS NOT NULL AND coalesce(ended_at, started_at, queued_at) >= :since")
_LATEST_TOKENS = text("SELECT usage FROM studio_run_log WHERE usage ? :key ORDER BY coalesce(ended_at, started_at, queued_at) DESC LIMIT 1")


def budgets_of(state: MigrationSettingsRecord) -> dict[str, int]:
    return {**DEFAULT_BUDGETS, **(state.budgets or {})}


def number(value: Any) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def add_usage(total: dict[str, Any], usage: dict[str, Any] | None) -> dict[str, Any]:
    found = dict(total or {})
    for name in PROVIDERS:
        used = number((usage or {}).get(name))
        if used:
            found[name] = number(found.get(name)) + used
    return found


async def _used_since(session: AsyncSession, since: datetime, name: str) -> int:
    rows = (await session.execute(_RECENT_USAGE, {"since": since})).all()
    return sum(number((row.usage or {}).get(name)) for row in rows)


async def tokens_left(session: AsyncSession) -> int | None:
    """The last count Studio reported, if it has."""
    latest = await session.scalar(_LATEST_TOKENS, {"key": TOKENS_LEFT})
    return number(latest.get(TOKENS_LEFT)) if latest is not None else None


async def out_of_room(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> str | None:
    """Why no new batch can start right now. Running batches finish, and the job picks up when the window allows."""
    budgets = budgets_of(state)
    records = await _used_since(session, now - timedelta(hours=5), RECORDS)
    if records >= budgets["moltsets_records_per_5_hours"]:
        return f"MoltSets: {records} records in the last 5 hours, at the budget of {budgets['moltsets_records_per_5_hours']}."
    searches = await _used_since(session, now - timedelta(days=1), EXA)
    if searches >= budgets["exa_per_day"]:
        return f"Exa: {searches} searches in the last day, at the budget of {budgets['exa_per_day']}."
    credits = await _used_since(session, now - timedelta(days=1), FULLENRICH)
    if credits >= budgets["fullenrich_per_day"]:
        return f"FullEnrich: {credits} credits in the last day, at the budget of {budgets['fullenrich_per_day']}."
    latest = await session.scalar(_LATEST_TOKENS, {"key": TOKENS_LEFT})
    if latest is not None and number(latest.get(TOKENS_LEFT)) <= budgets["moltsets_tokens_floor"]:
        return f"MoltSets: {number(latest.get(TOKENS_LEFT))} phone tokens left, at the floor of {budgets['moltsets_tokens_floor']}."
    return None


def abnormal(run: StudioRunRecord, budgets: dict[str, int]) -> str | None:
    """What says a run went wrong: a result that used far more than it could have needed. The job stops, and someone's told."""
    usage = run.usage or {}
    counts = run.counts or {}
    if number(usage.get(HEYREACH)) > budgets["heyreach_actions"]:
        return f"Run {run.id} used {number(usage.get(HEYREACH))} HeyReach actions, and none are allowed before go-live."
    per_account = counts.get("account_usage") if isinstance(counts.get("account_usage"), dict) else {}
    accounts = len((run.request or {}).get("company_ids") or []) or 1
    for company_id, used in per_account.items():
        if number(used.get(RECORDS)) > budgets["moltsets_records_per_account_stop"]:
            return f"Run {run.id} used {number(used.get(RECORDS))} MoltSets records on account {company_id}, over the line of {budgets['moltsets_records_per_account_stop']}."
        if number(used.get(EXA)) > budgets["exa_per_account_stop"]:
            return f"Run {run.id} used {number(used.get(EXA))} Exa searches on account {company_id}, over the line of {budgets['exa_per_account_stop']}."
        if number(used.get(FULLENRICH)) > budgets["fullenrich_per_account_stop"]:
            return f"Run {run.id} used {number(used.get(FULLENRICH))} FullEnrich credits on account {company_id}, over the line of {budgets['fullenrich_per_account_stop']}."
    if not per_account:
        # Studio only gave a total, so this is the most it could be over on average.
        if number(usage.get(RECORDS)) > budgets["moltsets_records_per_account_stop"] * accounts:
            return f"Run {run.id} used {number(usage.get(RECORDS))} MoltSets records on {accounts} accounts, over the line of {budgets['moltsets_records_per_account_stop']} each."
        if number(usage.get(EXA)) > budgets["exa_per_account_stop"] * accounts:
            return f"Run {run.id} used {number(usage.get(EXA))} Exa searches on {accounts} accounts, over the line of {budgets['exa_per_account_stop']} each."
        if number(usage.get(FULLENRICH)) > budgets["fullenrich_per_account_stop"] * accounts:
            return f"Run {run.id} used {number(usage.get(FULLENRICH))} FullEnrich credits on {accounts} accounts, over the line of {budgets['fullenrich_per_account_stop']} each."
    directors = counts.get("directors_sent")
    created = number(counts.get("created"))
    if directors is not None and number(usage.get(TOKENS)) > number(directors) + created:
        return f"Run {run.id} used {number(usage.get(TOKENS))} phone tokens with {number(directors)} Director-and-above contacts sent and {created} found."
    return None
