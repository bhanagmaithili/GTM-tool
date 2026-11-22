"""What the real Studio calls behind a piece cost, shown on the piece page: one line per call (draft, check, package), its model calls and its dollars, from the usage Studio sent back. Display only.

Studio's own dollar figure is used when it sent one. A call with no figure shows its model-call count and no dollars (never a made-up number); the in-CRM stub is never listed, it costs nothing and calls nobody."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent_binding
from gtm.modules.content_sequences.agent_spend import _number, _usages
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord

STAGE = {"draft": "Draft", "redraft": "Draft", "research": "Research", "recheck": "Check", "package": "Package"}


def _figures(row: StudioRunRecord) -> tuple[int | None, float | None]:
    calls = dollars = None
    for usage in _usages(row):
        if calls is None and _number(usage.get("agent_calls")):
            calls = int(usage["agent_calls"])
        for name in ("cost_usd", "total_cost_usd"):
            if dollars is None and _number(usage.get(name)) and usage[name] >= 0:
                dollars = round(float(usage[name]), 4)
    return calls, dollars


async def lines(session: AsyncSession, piece_id: uuid.UUID) -> list[dict[str, Any]]:
    """The finished real calls made for this piece, oldest first: {stage, agent, calls, cost_usd, at}."""
    ids = [str(i) for i in (await session.scalars(select(Run.id).where(or_(Run.piece_id == piece_id, Run.agent_piece_ids.contains([str(piece_id)]))))).all()]
    if not ids:
        return []
    rows = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["content_run_id"].astext.in_(ids), StudioRunRecord.job_slot != agent_binding.STUB_SLOT, StudioRunRecord.ended_at.is_not(None)).order_by(StudioRunRecord.queued_at, StudioRunRecord.id))).all()
    out = []
    for row in rows:
        request = row.request or {}
        if request.get("piece_id") not in (None, str(piece_id)):
            continue  # another piece's check or package of the same run
        calls, dollars = _figures(row)
        out.append({"stage": STAGE.get(str(request.get("stage")), str(request.get("stage") or "Call").title()), "agent": request.get("studio_agent") or "pipeline", "calls": calls, "cost_usd": dollars, "at": row.ended_at})
    return out
