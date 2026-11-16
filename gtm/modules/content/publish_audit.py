"""The before-publish audit hook: when a piece first goes to 'publishing', start every audit that an admin set to run "before publish" (M3, X-7).

The audit module may not be on every build, so the call is import-tolerant: if `gtm.modules.marketing_plan.audits_schedule` is absent this does nothing and returns []. It never blocks the publish (any failure is
logged and answers []), it does not send anything, and it is called once per attempt: `publish_flow.begin` calls it only when a new attempt key is made, never on a repeat of the same key.
"""
from __future__ import annotations

import importlib
import logging

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
MODULE = "gtm.modules.marketing_plan.audits_schedule"
MOMENT = "before_publish"


async def trigger_before_publish(session: AsyncSession) -> list[str]:
    """Start the audits set to run before a publish; returns the audit keys started ([] while audit runs are off, none is set that way, the module is absent, or it failed)."""
    try:
        schedule = importlib.import_module(MODULE)
    except ImportError:
        return []
    try:
        return [str(key) for key in await schedule.trigger(session, MOMENT)]
    except Exception:  # noqa: BLE001 - an audit problem must never stop a page going to the website
        logger.exception("The before-publish audit trigger failed; the publish goes on")
        return []
