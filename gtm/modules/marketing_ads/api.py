"""Ads export upload. Marketing and admins only (the marketing_workspace power); every other role gets 403 on every route."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, File, Form, UploadFile, status

from gtm.modules.marketing_ads import parse, service
from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_ads.schemas import AdExport, AdExportResult, AdExportSummary, AdExportUploaded, AdsReviewSwitch, AdsReviewSwitchChange, Platform
from gtm.platform.auth import CurrentActor, require_capability
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

# Not under marketing's read-only Sales view: this one writes its own table.
router = APIRouter(prefix="/marketing/ads-exports", tags=["marketing-ads"], dependencies=[require_capability("marketing_workspace")])


def _summary(row: AdExportRecord) -> AdExportSummary:
    return AdExportSummary(
        id=row.id, platform=row.platform, period_from=row.period_from, period_to=row.period_to, file_name=row.file_name, status=row.status, totals=row.totals or {},
        uploaded_by=row.uploaded_by, created_at=row.created_at, has_review=row.review is not None,
    )  # fmt: skip


def _detail(row: AdExportRecord) -> AdExport:
    return AdExport(**_summary(row).model_dump(), rows=row.rows or [], review=row.review, studio_run_id=row.studio_run_id)


@router.post("", response_model=AdExportUploaded, status_code=status.HTTP_201_CREATED)
async def upload_ads_export(session: DbSession, actor: CurrentActor, file: UploadFile = File(...), platform: Platform | None = Form(None)) -> AdExportUploaded:
    """A CSV from LinkedIn Campaign Manager or Reddit Ads. The platform is read from the headings unless given. One unreadable row never rejects the file."""
    data = await file.read(service.MAX_BYTES + 1)
    if len(data) > service.MAX_BYTES:
        raise Unprocessable("That file is over 5 MB. Export a shorter period.")
    try:
        row, started, message = await service.store(session, data=data, file_name=file.filename or "export.csv", platform=platform, by=actor.user_id, now=utc_now_naive())
    except parse.ExportError as error:
        raise Unprocessable(str(error)) from error
    return AdExportUploaded(export=_detail(row), review_started=started, message=message)


@router.get("", response_model=list[AdExportSummary])
async def list_ads_exports(session: DbSession, _actor: CurrentActor) -> list[AdExportSummary]:
    return [_summary(row) for row in await service.listing(session)]


@router.get("/switch", response_model=AdsReviewSwitch)
async def get_ads_review_switch(session: DbSession, _actor: CurrentActor) -> AdsReviewSwitch:
    return AdsReviewSwitch(on=await service.switch_on(session), slot_ready=await service.slot_ready(session))


@router.put("/switch", response_model=AdsReviewSwitch)
async def set_ads_review_switch(body: AdsReviewSwitchChange, session: DbSession, actor: CurrentActor) -> AdsReviewSwitch:
    """Admins only: whether an upload starts the Studio ads review run (token spend). Off by default."""
    if not actor.is_admin:
        raise Forbidden("Only an admin can switch the ads review on.")
    await service.set_switch(session, body.on, actor.user_id, utc_now_naive())
    await session.commit()
    return AdsReviewSwitch(on=body.on, slot_ready=await service.slot_ready(session))


@router.get("/{export_id}", response_model=AdExport)
async def get_ads_export(export_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AdExport:
    row = await session.get(AdExportRecord, export_id)
    if row is None:
        raise NotFound("That export is not here any more.")
    return _detail(row)


@router.post("/{export_id}/result", response_model=AdExport)
async def post_ads_export_result(export_id: uuid.UUID, body: AdExportResult, session: DbSession, _actor: CurrentActor) -> AdExport:
    """Store the review (the Studio run's answer) on the export."""
    row = await session.get(AdExportRecord, export_id)
    if row is None:
        raise NotFound("That export is not here any more.")
    service.record_result(row, status=body.status, review=body.review, error=body.error)
    await session.commit()
    return _detail(row)
