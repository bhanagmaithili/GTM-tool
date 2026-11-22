"""Run now: the one gate in front of both the real run and a dry run, so a preview can never say yes where the real run says no. It answers the exact screen-6 words, or None when a run may start. The run itself goes through the existing audits_run.start (its switches, its Studio gate); nothing here spends or sends."""
from __future__ import annotations

from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_organic import common, refusals
from gtm.modules.marketing_plan import audits_in_ai_answers, audits_preflight, audits_run
from gtm.modules.marketing_plan.audit_models import AuditRecord

Kind = Literal["ai", "site"]
KEYS = {"ai": "ai_answers", "site": "site"}


async def switch_refusal(session: AsyncSession, kind: Kind) -> str | None:
    """The two switches in front of an audit, in screen 6's words: the whole-site switch, then this audit's own. The ONE place both the run gate and the screens' banners read them; None when both are on (or the audit is not set up: that is the run gate's own line)."""
    if not await audits_run.enabled(session):
        return refusals.AUDITS_OFF
    audit = await common.audit_of(session, KEYS[kind])
    if audit is not None and not audit.enabled:
        return refusals.OWN_OFF_MONITOR if kind == "ai" else refusals.OWN_OFF_SITE
    return None


async def refusal(session: AsyncSession, kind: Kind) -> str | None:
    """Why this audit cannot run now, in the words a person reads; None when it can. The site audit's answer is hand C's own preflight (the gate the real run uses); the AI answers monitor's is hand B's own dry run (a plain refusal string), after the two switches."""
    off = await switch_refusal(session, kind)
    if off:
        return off
    if kind == "site":
        said = (await audits_preflight.dry_run(session, "site"))["refusal"]
        return said["text"] if said else None
    audit = await common.audit_of(session, KEYS[kind])
    if audit is None:
        return "This audit is not set up yet."
    why = audits_run.blocked(audit, True)
    if why:
        return why
    if kind == "ai":  # hand B's monitor gate: BeaconTrack connected, competitors set, answers for the week, a usable answer list (the same function its real run uses)
        return (await audits_in_ai_answers.dry_run(session))["refusal"]
    return None


async def dry_run(session: AsyncSession, kind: Kind) -> dict:
    """The preview: the same gate (``refusal``), nothing started."""
    why = await refusal(session, kind)
    return {"would_run": why is None, "refusal": why}


async def audit_for(session: AsyncSession, kind: Kind) -> AuditRecord:
    audit = await common.audit_of(session, KEYS[kind])
    assert audit is not None  # refusal() already said so
    return audit
