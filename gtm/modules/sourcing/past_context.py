"""What a returning company's card shows first (spec 5.5): its deals and how they ended, and what sourcing decided before."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stage_notes, stages as deal_stages
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.identity import UserRecord

_NOTE_CHARS = 500
_STAGES_KEPT = 10


def _day(value: Any) -> str | None:
    return value.date().isoformat() if value is not None else None


def _note(value: str | None) -> str | None:
    text = (value or "").strip()
    return text[:_NOTE_CHARS] or None


async def build(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """Past context per company, for these companies only."""
    if not company_ids:
        return {}
    pipeline = await deal_stages.load(session)
    deals = list((await session.scalars(select(DealRecord).where(DealRecord.company_id.in_(company_ids), DealRecord.deleted_at.is_(None)).order_by(DealRecord.created_at))).all())
    history = (
        await session.scalars(select(StageHistoryRecord).where(StageHistoryRecord.deal_id.in_([deal.id for deal in deals])).order_by(StageHistoryRecord.changed_at))
    ).all() if deals else []
    stages_by_deal: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for move in history:
        stages_by_deal.setdefault(move.deal_id, []).append({"stage": pipeline.label(move.to_stage), "date": _day(move.changed_at), "reason": move.reason})
    owners = {deal.assigned_to_id for deal in deals if deal.assigned_to_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(owners)))).tuples().all()) if owners else {}
    rows = (await session.scalars(select(SourcingAccountRecord).where(SourcingAccountRecord.company_id.in_(company_ids), SourcingAccountRecord.is_test.is_(False)))).all()

    notes = await stage_notes.for_agents(session, company_ids)
    found: dict[uuid.UUID, dict[str, Any]] = {company_id: {"deals": [], "sourcing": [], "stage_notes": notes.get(company_id, [])} for company_id in company_ids}
    for deal in deals:
        qualification = deal.qualification if isinstance(deal.qualification, dict) else {}
        found[deal.company_id]["deals"].append({
            "name": deal.name,
            "stage": pipeline.label(deal.stage),
            "stage_entered": _day(deal.stage_entered_at),
            "stages": stages_by_deal.get(deal.id, [])[-_STAGES_KEPT:],
            "owner": names.get(deal.assigned_to_id),
            "last_activity": _day(deal.last_activity_at),
            "lost_reason": qualification.get("close_reason"),
            "lost_reason_detail": _note(qualification.get("close_reason_detail")),
            "notes": _note(deal.description),
            "next_step": _note(deal.next_step),
            "do_not_target": bool(deal.do_not_target),
        })  # fmt: skip
    for row in rows:
        found[row.company_id]["sourcing"].append({
            "motion": row.motion, "status": row.status, "ignore_reason": row.ignore_reason,
            "review_after": row.review_after.isoformat() if row.review_after else None, "reviewed": _day(row.reviewed_at),
        })  # fmt: skip
    return found
