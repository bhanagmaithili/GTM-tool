"""The AI answers gap a piece closes (Add to Plan on a gap keeps it as the piece's ``finding_id``): the question, the engine, who is cited instead, since when. ONE query for a whole list. The audit models are found by name, so where they are absent a piece still reads (no gap). Reads only."""
from __future__ import annotations

import importlib
import re
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.piece_gap_schema import PieceGap

KEY, URL = "ai_answers", "/marketing/organic/ai-answers"
ENGINE_LINE = re.compile(r"engine:\s*([^.\n]+)", re.I)
INSTEAD_LINE = re.compile(r"cited instead:\s*([^\n]+)", re.I)


def _gap(found: object) -> PieceGap:
    meta = getattr(found, "meta", None) or {}
    detail = getattr(found, "detail", None) or ""
    said = ENGINE_LINE.search(detail)
    engine = str(meta.get("engine") or "").strip() or (said.group(1).strip() if said else None)
    cited = meta.get("cited_instead")
    if not isinstance(cited, list):
        line = INSTEAD_LINE.search(detail)
        cited = [x.strip() for x in line.group(1).strip().rstrip(".").split(",") if x.strip()] if line else []
    seen, last = found.first_seen_at, found.last_seen_at  # type: ignore[attr-defined]
    return PieceGap(id=found.id, question=found.title, engine=engine, cited_instead=[str(x) for x in cited], first_seen=(seen + timedelta(hours=5, minutes=30)).date() if seen else None,  # type: ignore[attr-defined]
                    seen_weeks=max(1, (last - seen).days // 7 + 1) if seen and last else None, url=URL)


async def of_pieces(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, PieceGap]:
    """finding id -> its gap, for the pieces whose finding is a finding of the AI answers audit (a Website fix's finding is not)."""
    ids = {p.finding_id for p in pieces if p.finding_id}
    if not ids:
        return {}
    try:
        models = importlib.import_module("gtm.modules.marketing_plan.audit_models")
        async with session.begin_nested():  # a failure here rolls back to this point only
            rows = (await session.execute(select(models.FindingRecord).join(models.AuditRecord, models.AuditRecord.id == models.FindingRecord.audit_id).where(models.FindingRecord.id.in_(ids), models.AuditRecord.key == KEY))).scalars().all()
    except Exception:  # noqa: BLE001 - a broken or absent audit table must not stop a piece from showing
        return {}
    return {f.id: _gap(f) for f in rows}
