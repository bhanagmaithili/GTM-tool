"""Where the marketing lead leak is, by cause. READ-ONLY: it runs selects and prints counts, never writes and never prints a secret.

For the Marketing dashboard's cohort (last 30 days by default) it prints: accounts added, unassigned (no SDR and no owner),
assigned but untouched, touched; the lead routing rotation per territory and the pickup rule; active integration keys and inbound
leads by status; the lead automation switches and whether the Studio slots they need are ready.

    python -m gtm.tools.marketing_leak_report              # 30 days
    python -m gtm.tools.marketing_leak_report --days 60
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.intake import location, qualify_leads, routing
from gtm.modules.intake.models import InboundLeadRecord, IntegrationKeyRecord, LeadAutomationRecord
from gtm.modules.marketing import cohort
from gtm.modules.outreach.vocabulary import DRAFTER_SLOT
from gtm.modules.sourcing import qualify
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.db import get_session_factory
from gtm.platform.types import utc_now_naive

SWITCHES = ("qualify_on", "location_on", "auto_accept_on", "chat_post_on", "sequence_on", "unassigned_notice_on")
SLOTS = {"sourcing.qualify": qualify.SLOT, "marketing.qualify": qualify_leads.SLOT, "marketing.location": location.SLOT, "outreach drafter": DRAFTER_SLOT}


async def funnel(session: AsyncSession, days: int) -> dict[str, Any]:
    now = utc_now_naive()
    leads = await cohort.leads(session, days)
    states = Counter(lead.pickup(now) for lead in leads)
    touched = sum(1 for lead in leads if lead.first_touch_at)
    return {
        "added": len(leads), "touched": touched, "needs_first_touch": len(leads) - touched,
        "unassigned": sum(1 for lead in leads if not lead.assigned and not lead.first_touch_at),
        "assigned_untouched": sum(1 for lead in leads if lead.assigned and not lead.first_touch_at),
        "pickup": {k: states.get(k, 0) for k in ("unassigned", "waiting", "overdue", "picked_up")},
    }


async def routing_state(session: AsyncSession) -> dict[str, Any]:
    _, settings = await routing.load(session)
    return {
        "pickup_rule_on": settings.pickup_rule_on, "pickup_hours": settings.pickup_hours, "escalate_hours": settings.escalate_hours,
        "approvers": len(settings.approver_ids),
        "rotation_members_by_territory": {t: len(routing.pool(settings, t)) for t in routing.TERRITORIES},
    }


async def inbox_state(session: AsyncSession) -> dict[str, Any]:
    keys = await session.scalar(select(func.count()).select_from(IntegrationKeyRecord).where(IntegrationKeyRecord.revoked_at.is_(None)))
    by_status = (await session.execute(select(InboundLeadRecord.status, func.count()).group_by(InboundLeadRecord.status))).all()
    return {"active_integration_keys": int(keys or 0), "inbound_leads_by_status": {status: int(n) for status, n in by_status}}


async def automation_state(session: AsyncSession) -> dict[str, Any]:
    cfg = await session.get(LeadAutomationRecord, 1)
    switches = {name: bool(getattr(cfg, name, False)) if cfg is not None else False for name in SWITCHES}
    slots = {}
    for label, key in SLOTS.items():
        slot = await session.get(StudioJobSlotRecord, key)
        slots[label] = {"key": key, "exists": slot is not None, "enabled": bool(slot and slot.enabled), "ready": bool(slot and slot.ready)}
    return {"switches": switches, "active_since": cfg.active_since.isoformat() if cfg is not None and cfg.active_since else None, "slots": slots}


async def report(session: AsyncSession, days: int = 30) -> dict[str, Any]:
    return {"days": days, "cohort": await funnel(session, days), "routing": await routing_state(session),
            "inbox": await inbox_state(session), "automation": await automation_state(session)}  # fmt: skip


async def main(days: int) -> None:
    async with get_session_factory()() as session:
        print(json.dumps(await report(session, days), indent=2, sort_keys=True))
        await session.rollback()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=30)
    asyncio.run(main(parser.parse_args().days))
