"""The Events side of the marketing audits' event moments (X-7): which event an audit is about, and a call that can never hurt the event.

``event_ctx`` is the only thing an audit is told about an event: its id, name and two dates, as text (marketing_plan.audit_hooks cuts anything else). No people, accounts, website or cost.
``after_import`` is called once per real change to an event's list (an import that added rows, a sweep add, a good sweep). It starts nothing while audit runs are off, never sends, and a failure
is only logged: the import or sweep it follows is already done.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.models import EventRecord

logger = logging.getLogger(__name__)


def event_ctx(event: EventRecord) -> dict[str, str | None]:
    return {
        "id": str(event.id),
        "name": event.name,
        "date_start": event.date_start.isoformat() if event.date_start else None,
        "date_end": event.date_end.isoformat() if event.date_end else None,
    }


async def after_import(session: AsyncSession, event: EventRecord | None) -> list[str]:
    """Start the audits set to run after an import or sweep, for this event. Never raises; [] where the hook is not there or nothing is on."""
    if event is None:
        return []
    try:
        from gtm.modules.marketing_plan import audit_hooks

        return list(await audit_hooks.after_import(session, event_ctx(event)))
    except ImportError:
        return []
    except Exception:  # noqa: BLE001 - an audit that can't start never undoes an import
        logger.warning("after-import audits not started for %s", getattr(event, "id", None), exc_info=True)
        return []


def context_for(event: EventRecord | None) -> dict[str, Any] | None:
    return event_ctx(event) if event is not None else None
