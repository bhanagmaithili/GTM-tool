"""What each Studio audit is told to look at, and when there is nothing to look at.

``build(session, audit, subject, event)`` finds the module ``audits_in_<audit key>`` and calls its ``inputs(session, subject, event)``, which answers ``(data, skip)``:
``data`` is merged into the audit's query, ``skip`` is a plain reason ("No data yet: ...") when the audit has nothing to send. A skipped run makes no paid Studio call and closes nothing
(``audits_run.start`` saves it as succeeded with the reason). An audit with no such module sends what it always sent. Read-only, nothing is sent from here.

``subject`` is the one thing a trigger is about (live_page: {"asset_id": ...}); ``event`` is the Events hook's {id, name, date_start, date_end}. Either is None for a timed or manual run.
Adding an audit's inputs = adding one module; nothing here changes.
"""
from __future__ import annotations

import importlib
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
PREFIX = "gtm.modules.marketing_plan.audits_in_"


async def build(session: AsyncSession, key: str, subject: dict | None = None, event: dict | None = None) -> tuple[dict[str, Any], str | None]:
    try:
        module = importlib.import_module(PREFIX + key)
    except ImportError:
        return {}, None  # this audit has no inputs of its own
    try:
        data, skip = await module.inputs(session, subject, event)
    except Exception:  # noqa: BLE001 - a builder that breaks means the audit is not run blind
        logger.exception("The inputs of audit %s could not be built", key)
        return {}, "Could not read the data to send. Ask an admin to check the audit settings."
    return data, skip
