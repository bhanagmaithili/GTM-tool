"""Asset and author metrics: /marketing/assets/metrics/* and /marketing/assets/{id}/metrics. Marketing roles and admins; the check lives in the service."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, UploadFile

from gtm.modules.marketing_assets import metrics_service as service
from gtm.modules.marketing_assets.metrics_models import InboundMessages, MetricsSummary, MetricSeries, MetricUploadResult, MetricWrite
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter()


@router.post("/metrics/upload", response_model=MetricUploadResult, status_code=201)
async def upload_asset_metrics(
    session: DbSession,
    actor: CurrentActor,
    file: UploadFile = File(...),
    source: Annotated[str | None, Form(description="search_console or linkedin; read from the headings when not given.")] = None,
    week_start: Annotated[date | None, Form(description="The week the file covers, when it has no date column.")] = None,
    preview: Annotated[bool, Form(description="Check the file and match it, store nothing.")] = False,
) -> MetricUploadResult:
    """A Search Console pages CSV or a LinkedIn analytics CSV. Rows are matched to assets by address; the rest are listed with a reason. The same week again replaces it."""
    data = await file.read(service.MAX_BYTES + 1)
    return await service.upload(session, actor, data=data, file_name=file.filename or "upload.csv", source=source, week=week_start, preview=preview)


@router.get("/metrics/uploads", response_model=list[MetricUploadResult])
async def list_metric_uploads(session: DbSession, actor: CurrentActor) -> list[MetricUploadResult]:
    return await service.uploads(session, actor)


@router.get("/metrics/summary", response_model=MetricsSummary)
async def metrics_summary(session: DbSession, actor: CurrentActor, weeks: Annotated[int, Query(ge=1, le=104)] = 8) -> MetricsSummary:
    return await service.summary(session, actor, weeks)


@router.get("/{asset_id}/metrics", response_model=MetricSeries)
async def asset_metric_series(asset_id: uuid.UUID, session: DbSession, actor: CurrentActor, weeks: Annotated[int, Query(ge=1, le=104)] = 12) -> MetricSeries:
    return await service.series(session, actor, asset_id, weeks)


@router.post("/{asset_id}/metrics", response_model=MetricSeries, status_code=201)
async def write_asset_metrics(asset_id: uuid.UUID, body: MetricWrite, session: DbSession, actor: CurrentActor) -> MetricSeries:
    """Type in a week's numbers for one asset, or credit them to an author on it. The same week again replaces it."""
    return await service.write(session, actor, asset_id, body)


@router.post("/{asset_id}/inbound-messages", response_model=MetricSeries, status_code=201)
async def log_inbound_messages(asset_id: uuid.UUID, body: InboundMessages, session: DbSession, actor: CurrentActor) -> MetricSeries:
    """Quick log of the messages a post brought in. Each log adds to the week's count."""
    return await service.log_inbound(session, actor, asset_id, body)
