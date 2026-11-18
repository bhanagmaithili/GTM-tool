"""The before-publish audit hook: when a piece first goes to 'publishing', start every audit that an admin set to run "before publish" (M3, X-7).

The audit module may not be on every build, so the call is import-tolerant: if `gtm.modules.marketing_plan.audits_schedule` is absent this does nothing and returns []. It never blocks the publish (any failure is
logged and answers []), it does not send anything, and it is called once per attempt: `publish_flow.begin` calls it only when a new attempt key is made, never on a repeat of the same key.
"""
from __future__ import annotations

import importlib
import logging
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
MODULE = "gtm.modules.marketing_plan.audits_schedule"
MOMENT = "before_publish"
FINDINGS = "gtm.modules.marketing_plan.findings"  # G10: gate(session, *, urls=(), asset_ids=()) -> {"status": assured|blocked|unchecked, "reason", "findings"}; older builds: open_blocking_findings(...) -> list


async def trigger(session: AsyncSession, moment: str, subject: dict | None = None) -> list[str]:
    """Start the audits set to run at this moment ('before_publish', 'after_deploy', 'after_posted'); returns the audit keys started ([] while audit runs are off, none is set that way, the module is absent, or it failed).
    Call it on the transition only (a repeat starts the audit again). It never blocks and never sends."""
    try:
        schedule = importlib.import_module(MODULE)
    except ImportError:
        return []
    try:
        return [str(key) for key in await (schedule.trigger(session, moment, subject=subject) if subject else schedule.trigger(session, moment))]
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


ASSURED, BLOCKED, UNCHECKED = "assured", "blocked", "unchecked"


class PublishGate(NamedTuple):
    """The claims and website audits' answer about one page (M3 gate G10), three ways: `blocked` (a serious finding is open: `blockers` says what), `assured` (checked lately, nothing serious open) or `unchecked` (nobody has looked, or the checks are not on).
    An empty list of findings is NOT 'assured'. Only `blocked` stops 'Staged - ready to go live'; `unchecked` is shown as 'Not yet checked' and does not stop anything until the claims and website agents are switched on."""
    status: str
    reason: str
    blockers: list[str]


UNKNOWN = PublishGate(UNCHECKED, "The claims and website checks are not set up.", [])


async def gate(session: AsyncSession, piece: object) -> PublishGate:
    """X-10 / G10: is this staged page assured, blocked or unchecked? Import-tolerant: the module absent, an older build with only open_blocking_findings, or any failure answers `unchecked` (never raises, never blocks, never says assured on its own).
    It only shows a reason; it never deletes the staged copy or fixes anything, and a person can still deploy by hand."""
    try:
        findings = importlib.import_module(FINDINGS)
    except ImportError:
        return UNKNOWN
    if not hasattr(findings, "gate") and not hasattr(findings, "open_blocking_findings"):
        return UNKNOWN  # the module is there but has neither call yet (the audits are not wired in): not yet checked, nothing to log
    urls = [u for u in (getattr(piece, "staging_url", None), getattr(piece, "live_url", None)) if u]
    asset_ids = [str(a) for a in (getattr(piece, "asset_id", None),) if a]
    try:
        if hasattr(findings, "gate"):
            answer = await findings.gate(session, urls=urls, asset_ids=asset_ids)
            status = str(answer.get("status") if isinstance(answer, dict) else getattr(answer, "status", ""))
            reason = " ".join(str((answer.get("reason") if isinstance(answer, dict) else getattr(answer, "reason", "")) or "").split())[:200]
            found = (answer.get("findings") if isinstance(answer, dict) else getattr(answer, "findings", None)) or []
            words = [_words(f) for f in found]
            if status == BLOCKED:
                return PublishGate(BLOCKED, reason or "A serious finding is open about this page.", words or [reason or "A serious finding is open about this page."])
            if status == ASSURED:
                return PublishGate(ASSURED, reason, [])
            return PublishGate(UNCHECKED, reason or UNKNOWN.reason, [])  # anything else (or a status we do not know) is not assured
        found = await findings.open_blocking_findings(session, urls=urls, asset_ids=asset_ids)  # an older build: findings mean blocked, an empty list proves nothing
        return PublishGate(BLOCKED, "A serious finding is open about this page.", [_words(f) for f in found]) if found else UNKNOWN
    except Exception:  # noqa: BLE001 - a findings problem must never hide or block a staged page
        logger.exception("Reading the findings gate for a staged page failed; it shows as not yet checked")
        return UNKNOWN


async def blockers(session: AsyncSession, piece: object) -> list[str]:
    """What blocks 'Staged - ready to go live', in plain words: the blocking findings of `gate` ([] for assured, unchecked, the module absent or a failure: never raises)."""
    return (await gate(session, piece)).blockers
