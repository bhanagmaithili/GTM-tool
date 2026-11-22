"""Run now: the one gate in front of both the real run and a dry run, so a preview can never say yes where the real run says no. It answers the exact screen-6 words, or None when a run may start. The run itself goes through the existing audits_run.start (its switches, its Studio gate); nothing here spends or sends."""
from __future__ import annotations

from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_organic import common, reads_ai, refusals
from gtm.modules.marketing_plan import audits_preflight, audits_run, audits_words
from gtm.modules.marketing_plan.audit_models import AuditRecord
from gtm.modules.tool_sync.models import ToolConnection

Kind = Literal["ai", "site"]
KEYS = {"ai": "ai_answers", "site": "site"}


async def refusal(session: AsyncSession, kind: Kind) -> str | None:
    """Why this audit cannot run now, in the words a person reads; None when it can. The site audit's answer is hand C's own preflight (the gate the real run uses); the AI answers monitor adds its own three checks first."""
    if kind == "site":
        said = (await audits_preflight.dry_run(session, "site"))["refusal"]
        return said["text"] if said else None
    if not await audits_run.enabled(session):
        return refusals.AUDITS_OFF
    audit = await common.audit_of(session, KEYS[kind])
    if audit is None:
        return "This audit is not set up yet."
    if not audit.enabled:
        return audits_words.AUDIT_OFF[1]  # hand C's words (the mock names only the whole-site switch)
    why = audits_run.blocked(audit, True)
    if why:
        return why
    if kind == "ai":
        bt = await session.get(ToolConnection, "beacontrack")
        if bt is None or not bt.enabled:
            return refusals.NO_BEACONTRACK
        channel = await common.channel_of(session, common.AI_TYPE)
        if not reads_ai._competitors(channel.setup if channel else {}):  # noqa: SLF001 - the same reading the screen uses
            return refusals.NO_COMPETITORS
        said = (await audits_preflight.dry_run(session, "ai_answers"))["refusal"]  # the monitor's own input gate (hand B), when it has one
        return said["text"] if said else None
    return None


async def dry_run(session: AsyncSession, kind: Kind) -> dict:
    """The preview: the same gate (``refusal``), nothing started."""
    why = await refusal(session, kind)
    return {"would_run": why is None, "refusal": why}


async def audit_for(session: AsyncSession, kind: Kind) -> AuditRecord:
    audit = await common.audit_of(session, KEYS[kind])
    assert audit is not None  # refusal() already said so
    return audit
