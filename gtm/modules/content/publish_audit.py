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
FINDINGS = "gtm.modules.marketing_plan.findings"  # X-10: open_blocking_findings(session, *, urls=(), asset_ids=()) -> list of findings (high severity, claims or website sanity)


async def trigger(session: AsyncSession, moment: str) -> list[str]:
    """Start the audits set to run at this moment ('before_publish', 'after_deploy', 'after_posted'); returns the audit keys started ([] while audit runs are off, none is set that way, the module is absent, or it failed).
    Call it on the transition only (a repeat starts the audit again). It never blocks and never sends."""
    try:
        schedule = importlib.import_module(MODULE)
    except ImportError:
        return []
    try:
        return [str(key) for key in await schedule.trigger(session, moment)]
    except Exception:  # noqa: BLE001 - an audit problem must never stop a page going to the website
        logger.exception("The %s audit trigger failed; the publish goes on", moment)
        return []


async def trigger_before_publish(session: AsyncSession) -> list[str]:
    return await trigger(session, MOMENT)


def _words(finding: object) -> str:
    for name in ("title", "summary", "message", "reason", "text"):
        if text := getattr(finding, name, None) or (finding.get(name) if isinstance(finding, dict) else None):
            return " ".join(str(text).split())[:200]
    return " ".join(str(finding).split())[:200]


async def blockers(session: AsyncSession, piece: object) -> list[str]:
    """What blocks 'Staged - ready to go live' (X-10): the open high-severity claims or website-sanity findings about this page, in plain words. [] when none, the module is absent, or it failed (never blocks, never raises).
    It only shows a reason; it never deletes the staged copy, never fixes anything, and a person can still deploy by hand."""
    try:
        findings = importlib.import_module(FINDINGS)
    except ImportError:
        return []
    urls = [u for u in (getattr(piece, "staging_url", None), getattr(piece, "live_url", None)) if u]
    asset_ids = [str(a) for a in (getattr(piece, "asset_id", None),) if a]
    try:
        return [_words(f) for f in await findings.open_blocking_findings(session, urls=urls, asset_ids=asset_ids)]
    except Exception:  # noqa: BLE001 - a findings problem must never hide or block a staged page
        logger.exception("Reading the open findings for a staged page failed; it shows as unblocked")
        return []
