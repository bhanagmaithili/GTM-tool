"""Settings > Migration > Partnerships (spec 46.17). Admins only. The template and the dry run: nothing here writes."""
from __future__ import annotations

from fastapi import APIRouter, File, Response, UploadFile

from gtm.modules.migration.service import require_admin
from gtm.modules.migration.sheets import MAX_BYTES
from gtm.modules.partner_import import plan, template
from gtm.modules.partner_import.schemas import PartnerImportDryRun
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable

router = APIRouter(prefix="/migration/partnerships", tags=["migration"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/template")
async def get_partnerships_template(actor: CurrentActor) -> Response:
    """The blank template to fill in: the tabs, the required columns in red and an example row on each."""
    require_admin(actor)
    return Response(template.template_file(), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="partnerships-migration-template.xlsx"'})


@router.post("/dry-run", response_model=PartnerImportDryRun)
async def dry_run_partnerships_import(session: DbSession, actor: CurrentActor, file: UploadFile = File(...)) -> PartnerImportDryRun:
    """What the import would create or update, and every row it would refuse. Nothing is kept or created."""
    require_admin(actor)
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise Unprocessable("That file is too big. The template should be well under 25 MB.")
    return await plan.dry_run(session, content)
