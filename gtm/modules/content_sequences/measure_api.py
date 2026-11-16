"""S3 Measure: the card for one posted piece (read only). Marketing only, the same permission as Review and send."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.content import service
from gtm.modules.content_sequences import measure
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(tags=["content"])  # included by gtm.modules.content.api


@router.get("/{piece_id}/measure", response_model=measure.MeasureCard)
async def get_content_piece_measure(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> measure.MeasureCard:
    """What a posted piece has earned so far, from the numbers Marketing uploaded for its asset. 'No data yet' where nothing was uploaded; never a zero for missing data, never a verdict."""
    service.require_marketing(actor)
    return await measure.measure_card(session, await service.get(session, piece_id))
