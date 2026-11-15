"""Heads-ups before a provider runs dry, and when it stops returning anything (M2 ask 7). Off until an admin turns it on.

``check`` is a tick step next to ``spend.check``. It sends nothing new: only the existing provider-problem mail, to the same alert people, once a day per kind and provider.
- Low balance: MoltSets phone tokens at or below ``moltsets_low_at`` (default 3 x the floor) but above the floor, and Exa credits at or below ``exa_low_at`` when Studio reports ``exa_credits_left``.
- No success: the last ``no_success_runs`` finished runs of the jobs that use the provider all failed or found nothing.
It never blocks anything, and an error inside it is logged and swallowed so it cannot break the tick.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import providers
from gtm.modules.intake.models import LeadActivityRecord
from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.prospect_runs.vocabulary import SLOTS
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

log = logging.getLogger(__name__)

ON_KEY, MOLTSETS_LOW_KEY, EXA_LOW_KEY, RUNS_KEY = "provider_alerts_on", "moltsets_low_at", "exa_low_at", "no_success_runs"
DEFAULT_RUNS, DEFAULT_EXA_LOW = 5, 50
LOW_MULTIPLE = 3
EXA_LEFT = "exa_credits_left"
LOCATION_SLOT = "marketing.location"
# The Studio jobs that depend on each provider. Exa runs inside Studio agents; the only job known to use it is the lead location fallback.
PROVIDER_SLOTS: dict[str, tuple[str, ...]] = {"moltsets": (*SLOTS, LOCATION_SLOT), "exa": (LOCATION_SLOT,)}
FAILED = ("failed", "failed_to_start", "no_result")
_LATEST_EXA = text("SELECT usage, coalesce(ended_at, started_at, queued_at) AS at FROM studio_run_log WHERE usage IS NOT NULL AND jsonb_exists(usage, 'exa_credits_left') ORDER BY coalesce(ended_at, started_at, queued_at) DESC LIMIT 20")


def _whole(value: Any, default: int, low: int = 1) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= low else default


def settings_of(blocked: dict[str, Any] | None, floor: int = 10) -> dict[str, Any]:
    """The switch and the levels as stored (all in the settings row's ``blocked`` map, so no migration)."""
    stored = blocked or {}
    return {"on": stored.get(ON_KEY) is True, "moltsets_low_at": _whole(stored.get(MOLTSETS_LOW_KEY), LOW_MULTIPLE * floor, 0), "exa_low_at": _whole(stored.get(EXA_LOW_KEY), DEFAULT_EXA_LOW, 0), "no_success_runs": _whole(stored.get(RUNS_KEY), DEFAULT_RUNS)}


async def exa_credits(session: AsyncSession, now: datetime, stale_hours: int) -> int | None:
    """The newest ``exa_credits_left`` a run reported (-1 or junk says nothing), None when none was reported lately. Studio doesn't send one yet."""
    for row in (await session.execute(_LATEST_EXA)).all():
        try:
            found = int(float((row.usage or {}).get(EXA_LEFT)))
        except (TypeError, ValueError):
            continue
        if found >= 0:
            return found if row.at >= now - timedelta(hours=stale_hours) else None
    return None


async def _tell(session: AsyncSession, kind: str, provider: str, problem: str, now: datetime) -> int:
    """Once a day per kind and provider, deduped through the send log like spend.check."""
    key = f"provider:{kind}:{now.date()}:{provider}"
    if await session.scalar(select(NotificationSendRecord.id).where(NotificationSendRecord.dedupe_key == key).limit(1)) is not None:
        return 0
    return await notification_events.provider_problem(session, provider, problem, None, key, (await providers.load_settings(session)).alert_emails, now)


async def low_balance(session: AsyncSession, now: datetime, levels: dict[str, Any]) -> int:
    settings = await providers.load_settings(session)
    told = 0
    tokens = await providers.phone_tokens(session, now)
    # At or below the floor MoltSets is already off and the failure mail says so; this is the warning before that.
    if tokens.value is not None and settings.phone_token_floor < tokens.value <= levels["moltsets_low_at"]:
        told += await _tell(session, "low", "moltsets", f"MoltSets has {tokens.value} phone tokens left (heads-up level {levels['moltsets_low_at']}, it stops being asked for phones at {settings.phone_token_floor}). Nothing is stopped yet: top it up before it runs out.", now)
    left = await exa_credits(session, now, settings.tokens_stale_hours)
    if left is not None and left <= levels["exa_low_at"]:
        told += await _tell(session, "low", "exa", f"Exa has {left} credits left (heads-up level {levels['exa_low_at']}). Nothing is stopped: top it up before it runs out.", now)
    return told


async def _found_nothing(session: AsyncSession, run: StudioRunRecord) -> bool:
    """A finished run that failed, or honestly returned nothing. A run whose result can't be read counts as neither, so it ends the streak."""
    if run.status in FAILED or run.error:
        return True
    if run.status != "succeeded":
        return False
    if run.job_slot == LOCATION_SLOT:
        ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("lead_ids") or []]
        if not ids:
            return False
        found = await session.scalar(select(LeadActivityRecord.id).where(LeadActivityRecord.lead_id.in_(ids), LeadActivityRecord.kind == "location_found").limit(1))
        return found is None
    counts = run.counts or {}
    if "created" not in counts:
        return False
    return sum(int(counts.get(name) or 0) for name in ("created", "updated", "kept", "to_review")) == 0


async def no_success(session: AsyncSession, now: datetime, wanted: int) -> int:
    told = 0
    for provider, slots in PROVIDER_SLOTS.items():
        recent = (await session.scalars(
            select(StudioRunRecord).where(StudioRunRecord.job_slot.in_(slots), StudioRunRecord.is_test.is_(False), StudioRunRecord.status.not_in(ACTIVE_RUN_STATES), StudioRunRecord.ended_at.is_not(None)).order_by(StudioRunRecord.ended_at.desc()).limit(wanted)
        )).all()  # fmt: skip
        if len(recent) < wanted:
            continue
        results = [await _found_nothing(session, run) for run in recent]
        if all(results):
            name = "MoltSets" if provider == "moltsets" else "Exa"
            told += await _tell(session, "nosuccess", provider, f"The last {wanted} finished {name} runs ({', '.join(sorted(slots))}) all failed or found nothing. Check the provider's balance and the Studio agent. Nothing is stopped.", now)
    return told


async def check(session: AsyncSession, now: datetime) -> int:
    """Tell the alert people about a low balance or a streak of runs that found nothing. Returns how many mails it sent. Never raises, never blocks."""
    told = 0
    try:
        settings = await providers.load_settings(session)
        levels = settings_of(settings.blocked, settings.phone_token_floor)
        if not levels["on"]:
            return 0
        for step in (lambda: low_balance(session, now, levels), lambda: no_success(session, now, levels["no_success_runs"])):
            try:
                async with session.begin_nested():
                    told += await step()
            except Exception:  # noqa: BLE001 - an alert must never break the tick
                log.exception("provider alert step failed")
    except Exception:  # noqa: BLE001
        log.exception("provider alerts failed")
    return told
