"""The call sites for the audits that run at an event moment (X-7). Events code calls these; nothing else is needed.

    from gtm.modules.marketing_plan import audit_hooks
    await audit_hooks.before_event(session)   # an event is about to start (Events beat / reminder): starts the audits set to run before_event (the capture audit)
    await audit_hooks.after_import(session)   # after an event list import or a new Proposed event: audits set to run after_import (event_fit_score)
    await audit_hooks.after_event(session)    # an event is Done plus 5 days: audits set to run after_event (event_review)

Each returns the audit keys started. They never raise, never block the event, never send anything, start nothing while audit runs are off, and are for a transition: call once per event moment, not on every page load.
"""
from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_schedule

logger = logging.getLogger(__name__)


EVENT_KEYS = ("id", "name", "date_start", "date_end")  # the only event facts an audit is told: no people, accounts, website or costs


def event_context(context: dict | None) -> dict | None:
    """The event an audit is about, cut to EVENT_KEYS (text, never anything else). None when there is nothing usable."""
    kept = {k: str(context[k]) for k in EVENT_KEYS if context and context.get(k) not in (None, "")}
    return kept or None


async def fire(session: AsyncSession, moment: str, context: dict | None = None) -> list[str]:
    try:
        return [str(key) for key in await audits_schedule.trigger(session, moment, event=event_context(context))]
    except Exception:  # noqa: BLE001 - an audit problem must never stop an event
        logger.exception("The %s audit trigger failed; the event goes on", moment)
        return []


async def before_event(session: AsyncSession, context: dict | None = None) -> list[str]:
    return await fire(session, "before_event", context)


async def after_import(session: AsyncSession, context: dict | None = None) -> list[str]:
    return await fire(session, "after_import", context)


async def after_event(session: AsyncSession, context: dict | None = None) -> list[str]:
    return await fire(session, "after_event", context)
