"""Settings → Agents & Workflows: the Studio IDs, each motion's research parameters and the exclusion windows."""
from __future__ import annotations

import re
import uuid
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import looks_like_id
from gtm.modules.sourcing.derive import DEFAULT_RATES
from gtm.modules.sourcing.models import SourcingSettingsRecord, StudioJobSlotRecord
from gtm.modules.sourcing.schemas import MotionChange, SlotChange, SlotCreate, WindowsChange
from gtm.modules.sourcing.vocabulary import DEFAULT_MOTION, DEFAULT_WINDOWS, MOTIONS, PARTNER_SLOT, RESEARCH_SLOT, WINDOW_KEYS
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

_RUN_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


async def _row(session: AsyncSession) -> SourcingSettingsRecord:
    row = await session.get(SourcingSettingsRecord, 1)
    if row is None:
        row = SourcingSettingsRecord(id=1, motions={m: dict(DEFAULT_MOTION) for m in MOTIONS}, windows=dict(DEFAULT_WINDOWS), intent={}, fx_rates=dict(DEFAULT_RATES))
        session.add(row)
        await session.flush()
    return row


def motion_of(row: SourcingSettingsRecord, motion: str) -> dict[str, Any]:
    return {**DEFAULT_MOTION, **(row.motions or {}).get(motion, {})}


def windows_of(row: SourcingSettingsRecord) -> dict[str, int]:
    return {**DEFAULT_WINDOWS, **(row.windows or {})}


def rates_of(row: SourcingSettingsRecord) -> dict[str, float]:
    """US dollars for one of each currency research reports money in."""
    return {**DEFAULT_RATES, **(row.fx_rates or {})}


async def load(session: AsyncSession) -> SourcingSettingsRecord:
    return await _row(session)


async def slots(session: AsyncSession) -> list[StudioJobSlotRecord]:
    return list((await session.scalars(select(StudioJobSlotRecord).order_by(StudioJobSlotRecord.key))).all())


async def slot_for_motion(session: AsyncSession, motion: str) -> StudioJobSlotRecord:
    """The slot a motion's research runs from: M3's own once it has an ID, otherwise the research workflow."""
    if motion == "M3":
        partner = await session.get(StudioJobSlotRecord, PARTNER_SLOT)
        if partner is not None and partner.studio_id:
            return partner
    found = await session.get(StudioJobSlotRecord, RESEARCH_SLOT)
    if found is None:
        raise Conflict(f"The {RESEARCH_SLOT} slot is missing from Settings → Agents & Workflows.")
    return found


async def save_motion(session: AsyncSession, actor_id: uuid.UUID, motion: str, change: MotionChange) -> None:
    row = await _row(session)
    updates = change.model_dump(exclude_unset=True)
    if "run_time" in updates and not _RUN_TIME.fullmatch(updates["run_time"]):
        raise Unprocessable("Run time must look like 09:00.")
    if "timezone" in updates:
        try:
            ZoneInfo(updates["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            raise Unprocessable(f"{updates['timezone']} isn't a time zone.") from None
    if "sources" in updates:
        updates["sources"] = [source.strip() for source in updates["sources"] if source.strip()]
    # A new dict: changing the JSONB value in place wouldn't be saved.
    row.motions = {**(row.motions or {}), motion: {**motion_of(row, motion), **updates}}
    row.updated_by_id, row.updated_at = actor_id, utc_now_naive()
    await session.commit()


async def save_windows(session: AsyncSession, actor_id: uuid.UUID, change: WindowsChange) -> None:
    row = await _row(session)
    updates = {key: value for key, value in change.model_dump(exclude_unset=True).items() if key in WINDOW_KEYS}
    row.windows = {**windows_of(row), **updates}
    row.updated_by_id, row.updated_at = actor_id, utc_now_naive()
    await session.commit()


async def save_rates(session: AsyncSession, actor_id: uuid.UUID, rates: dict[str, float]) -> None:
    """Used for accounts researched from now on. Figures already worked out keep the rate they had."""
    row = await _row(session)
    row.fx_rates = {**rates_of(row), **rates}
    row.updated_by_id, row.updated_at = actor_id, utc_now_naive()
    await session.commit()


async def _slot(session: AsyncSession, key: str) -> StudioJobSlotRecord:
    found = await session.get(StudioJobSlotRecord, key)
    if found is None:
        raise NotFound(f"No slot called {key}.")
    return found


def _clean_id(value: str | None) -> str | None:
    cleaned = (value or "").strip() or None
    if cleaned and not looks_like_id(cleaned):
        raise Unprocessable("A Studio ID is 24 letters and numbers, as in Studio's address bar.")
    return cleaned


async def save_slot(session: AsyncSession, actor_id: uuid.UUID, key: str, change: SlotChange) -> None:
    found = await _slot(session, key)
    updates = change.model_dump(exclude_unset=True)
    if "studio_id" in updates:
        found.studio_id = _clean_id(updates["studio_id"])
    if "enabled" in updates:
        found.enabled = updates["enabled"]
    if "schedule" in updates:
        found.schedule = (updates["schedule"] or "").strip()
    if "kind" in updates:
        found.kind = updates["kind"]
    found.updated_by_id, found.updated_at = actor_id, utc_now_naive()
    await session.commit()


async def add_slot(session: AsyncSession, actor_id: uuid.UUID, body: SlotCreate) -> None:
    key = body.key.strip()
    if await session.get(StudioJobSlotRecord, key) is not None:
        raise Conflict(f"There's already a slot called {key}.")
    session.add(StudioJobSlotRecord(key=key, kind=body.kind, studio_id=_clean_id(body.studio_id), enabled=True, schedule=(body.schedule or "").strip(), updated_by_id=actor_id, updated_at=utc_now_naive()))
    await session.commit()


async def get_slot(session: AsyncSession, key: str) -> StudioJobSlotRecord:
    return await _slot(session, key)
