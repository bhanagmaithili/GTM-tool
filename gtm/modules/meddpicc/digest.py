"""Each morning, one reminder per AE: "MEDDPICC pending on 4 deals", each deal with what's short, by bell and email.

It repeats every day until a deal's MEDDPICC has what its stage asks, and Open in CRM goes to the first deal. Before it
goes, the notes of deals that changed since their last read are read again, so the list says what's true this morning.
Deals after Demo scheduled and before Closed Won count, whoever moved them. It's the alert rule "MEDDPICC is pending" in
Settings → Alerts (on from the start), and its email is the deal cycle reminder's in Settings → Notifications.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts import rules as alert_rules
from gtm.modules.dealcycle import store, tell
from gtm.modules.dealcycle.vocabulary import DAILY_WATCH_HOUR, FIRST_DEAL_STAGES, WATCH_TIMEZONE
from gtm.modules.deals.meddpicc import as_object
from gtm.modules.deals.models import DealRecord
from gtm.modules.meddpicc import evidence, readiness
from gtm.platform.clock import zone_for

RULE = KIND = "meddpicc_pending"
MOST_READS = 40  # the first morning reads every watched deal; after that only what changed, about ten a day
READ_WAIT = 30.0
DEDUPE = "meddpicc-pending:"


async def _watched(session: AsyncSession, gates: readiness.Gates) -> list[DealRecord]:
    stages = [stage for stage in gates.order if gates.watched(stage)]
    deals = (await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None), DealRecord.pipeline_type == "deal", DealRecord.stage.in_(stages)))).all()
    # The furthest along first: more rides on them.
    return sorted(deals, key=lambda deal: (-gates.order.index(deal.stage), deal.name.lower()))


async def pending_by_owner(session: AsyncSession, gates: readiness.Gates) -> dict[uuid.UUID, list[tuple[DealRecord, list[readiness.Check]]]]:
    found: dict[uuid.UUID, list[tuple[DealRecord, list[readiness.Check]]]] = {}
    for deal in await _watched(session, gates):
        if deal.assigned_to_id and (short := readiness.pending(deal.qualification, gates, deal.stage)):
            found.setdefault(deal.assigned_to_id, []).append((deal, short))
    return found


def message(gates: readiness.Gates, rows: list[tuple[DealRecord, list[readiness.Check]]]) -> tuple[str, str]:
    count = len(rows)
    lines = [f"- {deal.name} ({gates.label(deal.stage)}): {'; '.join(item.problem() for item in short)}" for deal, short in rows]
    return f"MEDDPICC pending on {count} {'deal' if count == 1 else 'deals'}", "\n".join(lines) + "\n\nOpen in CRM starts with the first one."


async def _to_read(session: AsyncSession, gates: readiness.Gates) -> list[DealRecord]:
    """The watched deals, then those in Demo scheduled: nobody's reminded about them, but their move to Demo done is checked
    against the read, so it should be current before the AE tries (P0, 4 Nov)."""
    first = (await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None), DealRecord.pipeline_type == "deal", DealRecord.stage.in_(FIRST_DEAL_STAGES)))).all()
    return [*await _watched(session, gates), *sorted(first, key=lambda deal: deal.name.lower())]


async def refresh(session: AsyncSession, gates: readiness.Gates, now: datetime) -> int:
    """Read again the deals whose notes changed since their last read, up to the morning's limit. Returns how many were read."""
    read = 0
    for deal in await _to_read(session, gates):
        if read >= MOST_READS:
            break
        text = await evidence.inputs(session, deal, now)
        stored = as_object(deal.qualification).get(readiness.EVIDENCE_KEY)
        if isinstance(stored, dict) and stored.get("key") == evidence.key_of(text) and not readiness.stale(deal.qualification):
            continue
        if await evidence.read(session, deal, now, user_id=None, wait=READ_WAIT, text=text) is None:
            read += 1
        await session.commit()
    return read


async def morning(session: AsyncSession, now: datetime, *, allowed: bool) -> dict[str, int]:
    """Once a day from 06:00 PT, where the schedule's allowed. ``now`` is naive UTC."""
    settings = await store.settings_of(session)
    today = now.replace(tzinfo=timezone.utc).astimezone(zone_for(WATCH_TIMEZONE))
    if not allowed or settings.meddpicc_digest_on == today.date() or today.hour < DAILY_WATCH_HOUR:
        return {"reads": 0, "sent": 0}
    sent = reads = 0
    if await alert_rules.settings_if_on(session, RULE) is not None:
        gates = await readiness.load(session)
        reads = await refresh(session, gates, now)
        # Yesterday's list is out of date; today's replaces it.
        await tell.clear_bells(session, DEDUPE, now, keep_ending=f":{today.date()}")
        for owner, rows in (await pending_by_owner(session, gates)).items():
            title, body = message(gates, rows)
            first = rows[0][0]
            await tell.nudge(session, owner, KIND, title, body, first, now, dedupe=f"{DEDUPE}{owner}:{today.date()}", path=f"/deals/{first.id}?tab=meddpicc&pending=1")
            sent += 1
    (await store.settings_of(session)).meddpicc_digest_on = today.date()
    await session.commit()
    return {"reads": reads, "sent": sent}
