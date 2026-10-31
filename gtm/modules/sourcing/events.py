"""What Studio tells the CRM directly (spec 8.6, Phase 2). Built now so Phase 2 is a Studio-side change only.

Polling and these events can both report a run's end: whichever comes first takes the results in, the other changes nothing.
"""
from __future__ import annotations

import hmac
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import loop, runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.platform.config import get_settings
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive


def authorized(secret: str | None) -> bool:
    """Whether a request carries the shared secret. With none configured, nothing does."""
    expected = get_settings().studio_events_secret
    return bool(expected and secret) and hmac.compare_digest(expected.encode(), (secret or "").encode())


async def _resubmitted(session: AsyncSession, event: dict[str, Any]) -> dict[str, Any]:
    execution_id = str(event.get("execution_id") or "")
    row = await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.review_execution_id == execution_id).with_for_update()) if execution_id else None
    if row is None:
        raise NotFound("No account with that review execution.")
    found = loop.parse_resubmission(event, execution_id)
    rates = sourcing_settings.rates_of(await sourcing_settings.load(session))
    applied = bool(found) and loop.apply_resubmission(row, found[0], found[1], found[2], utc_now_naive(), rates)
    await session.commit()
    return {"handled": True, "event": "account.resubmitted", "applied": applied}


async def handle(session: AsyncSession, event: dict[str, Any]) -> dict[str, Any]:
    name = event.get("event")
    if name == "account.resubmitted":
        return await _resubmitted(session, event)
    if name not in ("run.completed", "run.failed"):
        # intent.* start being handled with intent tracking.
        return {"handled": False, "event": name}
    execution_id = event.get("execution_id") or event.get("run_id")
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.execution_id == str(execution_id or "")).with_for_update()) if execution_id else None
    if run is None:
        raise NotFound("No run with that execution ID.")
    if run.status in ("succeeded", "failed"):
        return {"handled": True, "event": name, "already_ended": True}
    now = utc_now_naive()
    if name == "run.completed":
        await runs.finish(session, run, status="succeeded", output=event, error=None, now=now)
    else:
        await runs.finish(session, run, status="failed", output=event, error=str(event.get("error") or "Studio marked the run failed."), now=now, partial=True)
    await session.commit()
    return {"handled": True, "event": name}
