"""What a pause tells the agents (spec 30.5): `pauses` in the context API, and `rep_notes` for the intent agent."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.outreach.vocabulary import PAUSE_REASONS

_p = CampaignPauseRecord
# What a pause means to the intent agent.
FOR_INTENT = {"replied_not_now": "keep_watching_re_engage", "do_not_contact": "stop_tracking_person", "meeting_booked": "engaged", "in_active_conversation_elsewhere": "engaged"}


def _note(row: CampaignPauseRecord) -> dict[str, Any]:
    return {
        "reason": row.reason, "reason_label": PAUSE_REASONS.get(row.reason, row.reason), "comment": row.comment, "contact_id": str(row.contact_id), "paused_at": row.created_at.isoformat(), "resume_on": row.resume_on.isoformat() if row.resume_on else None,
        "resumed_at": row.resumed_at.isoformat() if row.resumed_at else None, "resume_comment": row.resume_comment, "effect": FOR_INTENT.get(row.reason),
    }  # fmt: skip


async def for_context(session: AsyncSession, contact_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    if not contact_ids:
        return []
    return [_note(row) for row in (await session.scalars(select(_p).where(_p.contact_id.in_(contact_ids)).order_by(_p.created_at.desc()).limit(50))).all()]


async def rep_notes(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    if not company_ids:
        return {}
    found: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for row in (await session.scalars(select(_p).where(_p.account_company_id.in_(company_ids)).order_by(_p.created_at.desc()))).all():
        found.setdefault(row.account_company_id, []).append(_note(row))
    return found
