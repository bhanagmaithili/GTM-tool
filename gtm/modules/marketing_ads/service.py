from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.enrichment.models import EnrichmentSettingsRecord
from gtm.modules.marketing_ads import parse
from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

SLOT = "marketing.ads_review"
RUN_TYPE = "ads_review"
SWITCH_KEY = "ads_review_on"  # in the enrichment settings row's ``blocked`` map, like the other switches: no migration
MAX_BYTES = 5 * 1024 * 1024


async def switch_on(session: AsyncSession) -> bool:
    row = await session.get(EnrichmentSettingsRecord, 1)
    return bool(row is not None and (row.blocked or {}).get(SWITCH_KEY))


async def slot_ready(session: AsyncSession) -> bool:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot is not None and slot.ready


async def set_switch(session: AsyncSession, on: bool, by: uuid.UUID | None, now: datetime) -> None:
    row = await session.get(EnrichmentSettingsRecord, 1)
    if row is None:
        row = EnrichmentSettingsRecord(id=1, provider_order={}, blocked={})
        session.add(row)
    row.blocked = {**(row.blocked or {}), SWITCH_KEY: bool(on)}
    row.updated_at, row.updated_by_id = now, by


async def store(session: AsyncSession, *, data: bytes, file_name: str, platform: str | None, by: uuid.UUID | None, now: datetime) -> tuple[AdExportRecord, bool, str]:
    """Read the file, keep it, and start the review only when the switch is on and the slot is ready. Returns (row, review_started, message)."""
    parsed = parse.parse(data, platform)
    row = AdExportRecord(
        id=uuid.uuid4(), platform=parsed.platform, uploaded_by=by, period_from=parsed.period_from, period_to=parsed.period_to, file_name=file_name[:300] or "export.csv",
        rows=parsed.rows, totals=parse.totals(parsed), status="stored",
    )  # fmt: skip
    session.add(row)
    note = f"Stored {len(parsed.rows)} rows" + (f"; {len(parsed.bad)} could not be read (see the list)" if parsed.bad else "") + "."
    if not await switch_on(session):
        await session.commit()
        return row, False, f"{note} Stored, review not started: the ads review is switched off."
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready:
        await session.commit()
        return row, False, f"{note} Stored, review not started: the ads review slot is not ready in Studio."
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, started_by_id=by, queued_at=now, counts={"rows": len(parsed.rows)}, skipped=[],
        request={"run_type": RUN_TYPE, "export_id": str(row.id)},
    )  # fmt: skip
    session.add(run)
    row.studio_run_id, row.status = run.id, "review_queued"
    await session.commit()
    return row, True, f"{note} Review started."


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """The payload Studio's ads review agent gets."""
    export = await session.get(AdExportRecord, uuid.UUID(str((run.request or {}).get("export_id"))))
    if export is None:
        raise StudioError("That ads export has gone since this was queued.")
    return {"run_type": RUN_TYPE, "export_id": str(export.id), "platform": export.platform, "period_from": export.period_from and export.period_from.isoformat(), "period_to": export.period_to and export.period_to.isoformat(),
            "totals": export.totals.get("by_currency", {}), "rows": export.rows}  # fmt: skip


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    run.status, run.ended_at, run.error = status, now, error
    export = await session.get(AdExportRecord, uuid.UUID(str((run.request or {}).get("export_id"))))
    if export is not None:
        record_result(export, status=status, review=output, error=error)
    run.ingested_at = now


def record_result(export: AdExportRecord, *, status: str, review: dict[str, Any] | None, error: str | None) -> None:
    if status == "succeeded":
        export.review, export.status = review or {}, "reviewed"
    else:
        export.review, export.status = {"error": error or "The review did not finish."}, "review_failed"


async def listing(session: AsyncSession, limit: int = 50) -> list[AdExportRecord]:
    return list((await session.scalars(select(AdExportRecord).order_by(AdExportRecord.created_at.desc()).limit(limit))).all())
