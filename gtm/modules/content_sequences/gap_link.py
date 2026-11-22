"""The AI answers gap a slot was made for. Add to Plan on a gap (marketing_organic.writes_gap) keeps the slot in the gap's ``meta.slot_id``; the piece the slot makes carries that gap as its ``finding_id`` so the published list ('Answer pages we published') links the piece to its gap
instead of 'Not linked to a gap'. The audit models are found by name: where they are absent, or no gap names this run, the answer is None. Reads only."""
from __future__ import annotations

import importlib
import uuid
from typing import Any

from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession


async def of_run(session: AsyncSession, run: Any) -> uuid.UUID | None:
    try:
        finding = importlib.import_module("gtm.modules.marketing_plan.audit_models").FindingRecord
    except ImportError:
        return None
    try:
        return await session.scalar(select(finding.id).where(cast(finding.meta["slot_id"], String).like(f'%{run.id}%')).limit(1))
    except Exception:  # noqa: BLE001 - a broken audit table must not stop a piece from being made
        return None
