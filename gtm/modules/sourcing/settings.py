"""Settings → Agents & Workflows: the Studio webhooks and agent IDs, each motion's research parameters and the exclusion windows."""
from __future__ import annotations

import re
import uuid
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import looks_like_id
from gtm.modules.sourcing.derive import DEFAULT_RATES
from gtm.modules.sourcing.models import REQUIRED_SLOT_KIND, WRONG_KIND_MESSAGE, SourcingSettingsRecord, StudioJobSlotRecord
from gtm.modules.sourcing.schemas import MotionChange, SlotChange, SlotCreate, WindowsChange
from gtm.modules.sourcing.vocabulary import DEFAULT_AGENT_MAX_RUN_MINUTES, DEFAULT_MAX_RUN_MINUTES, DEFAULT_MOTION, DEFAULT_WINDOWS, MOTIONS, PARTNER_SLOT, RESEARCH_SLOT, WINDOW_KEYS
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.secrets import seal, unseal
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
    """The slot a motion's research runs from. M3 (partner research) runs from its own slot only: until that has a webhook it
    waits, and never falls back to the shared sourcing slot, so no partner account is researched by Sales' workflow (12 Nov)."""
    if motion == "M3":
        partner = await session.get(StudioJobSlotRecord, PARTNER_SLOT)
        if partner is None:
            raise Conflict(f"The {PARTNER_SLOT} slot is missing from Settings → Agents & Workflows.")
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


async def save_partner_sdr(session: AsyncSession, actor_id: uuid.UUID, sdr_id: uuid.UUID | None) -> None:
    """The SDR a partner account gets when it has none. Empty clears it. Applies from the next assignment; nothing existing changes."""
    from gtm.modules.deals import owners as deal_owners
    from gtm.platform.identity import UserRecord, capabilities_for
    from gtm.platform.workspace import CAPABILITY

    if sdr_id is not None:
        person = await session.get(UserRecord, sdr_id)
        if person is None or not person.is_active or person.role not in deal_owners.CAN_OWN:
            raise Unprocessable("That person isn't an active teammate who can be an SDR.")
        if CAPABILITY not in await capabilities_for(session, person.role, person.id):
            raise Unprocessable(f"{person.name} doesn't work in Partnerships. Pick someone who does.")
    row = await _row(session)
    row.partner_default_sdr_id, row.updated_by_id, row.updated_at = sdr_id, actor_id, utc_now_naive()
    await session.commit()


async def _slot(session: AsyncSession, key: str) -> StudioJobSlotRecord:
    found = await session.get(StudioJobSlotRecord, key)
    if found is None:
        raise NotFound(f"No slot called {key}.")
    return found


def _clean_id(value: str | None) -> str | None:
    cleaned = (value or "").strip() or None
    if cleaned and not looks_like_id(cleaned):
        raise Unprocessable("An agent ID is 24 letters and numbers, as in Studio's address bar.")
    return cleaned


def webhook_pattern() -> re.Pattern[str]:
    bases = "|".join(re.escape(base.strip().rstrip("/")) for base in get_settings().studio_webhook_bases.split(",") if base.strip())
    return re.compile(rf"(?:{bases})/api/v1/(?:external/)?webhook/([^/?#\s]+)/runWorkflow\?apiKey=[^\s#]+")


def _seal_webhook(value: str | None) -> str | None:
    """Only an address on Studio's own host, so a mistyped or planted one can't send a payload anywhere else. The message never repeats what was typed."""
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    if not webhook_pattern().fullmatch(cleaned):
        raise Unprocessable("Use the webhook address from Agent Studio's Triggers page: it starts https://edge.beacon.li/api/v1/external/webhook/ and ends with its apiKey.")
    return seal(cleaned)


def webhook_hint(slot: StudioJobSlotRecord) -> str | None:
    """The webhook's own ID, shortened. Never its key."""
    if not slot.webhook_sealed:
        return None
    found = webhook_pattern().fullmatch(unseal(slot.webhook_sealed) or "")
    return f"…{found.group(1)[-4:]}" if found else "Set"


def default_max_minutes(key: str) -> int:
    return DEFAULT_MAX_RUN_MINUTES.get(key, DEFAULT_AGENT_MAX_RUN_MINUTES)


async def save_slot(session: AsyncSession, actor_id: uuid.UUID, key: str, change: SlotChange) -> None:
    found = await _slot(session, key)
    updates = change.model_dump(exclude_unset=True)
    required = REQUIRED_SLOT_KIND.get(found.key)
    if required and updates.get("kind", found.kind) != required and updates.get("enabled") is not False:
        raise Unprocessable(WRONG_KIND_MESSAGE)  # nothing is saved: a workflow's ID in an agent slot would start nothing
    if "studio_id" in updates:
        found.studio_id = _clean_id(updates["studio_id"])
    if "webhook_url" in updates:
        found.webhook_sealed = _seal_webhook(updates["webhook_url"])
    if "max_run_minutes" in updates:
        found.max_run_minutes = updates["max_run_minutes"]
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
