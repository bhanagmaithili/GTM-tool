"""POST /marketing/control/metrics/import: CSV of outside-tool numbers, dry run first. Marketing admins only."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from gtm.modules.marketing_plan import metrics_import
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.db import DbSession

router = APIRouter()


@router.post("/metrics/import", response_model=metrics_import.MetricImportResult, status_code=201)
async def control_import_metrics(
    session: DbSession,
    actor: MarketingAdmin,
    file: UploadFile = File(...),
    dry_run: Annotated[bool, Form(description="Check every row and report what would be stored; store nothing. Default true.")] = True,
) -> metrics_import.MetricImportResult:
    """Headings: source, key, value, as_of (date); optional unit, motion, note. Run it as a dry run, read the list, then run it again with dry_run=false."""
    return await metrics_import.run(session, actor.user_id, await file.read(metrics_import.MAX_BYTES + 1), dry_run)
