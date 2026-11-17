"""C25-2: the ABM tier on the accounts the daily Recotap push already sends. Behind a switch that is OFF by default (marketing_tool_connections, tool ``recotap_abm_tier``).

Nothing here is a new push: the classic push (app/services/recotap.py push_crm_status) already upserts every live account every day. With the switch on, an account that has an ABM tier
also carries it, as a Recotap custom field "Beacon ABM tier" when Recotap lets us define one, else as a tag "ABM Tier 1". Accounts with no tier get nothing added (a tier that is removed
is not cleared in v1). With the switch off, the payloads are exactly what they were. A dry run (push_crm_status(dry_run=True, with_tier=True)) shows the payloads and never creates the field.
"""

from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.recotap import RecotapClient
from app.models.settings import WorkspaceSettings
from app.services.sync_settings import merge_sync_settings_keys

logger = logging.getLogger(__name__)
TOOL = "recotap_abm_tier"
TIER_FIELD_LABEL = "Beacon ABM tier"
TIER_FIELD_OPTIONS = ["Tier 1", "Tier 2", "Tier 3"]
TIER_FIELD_SETTING = "recotap_abm_tier_field_key"
TIER_LABELS = {"tier_1": "Tier 1", "tier_2": "Tier 2", "tier_3": "Tier 3"}


async def enabled(session: AsyncSession) -> bool:
    """The switch. False when the table or row is missing."""
    try:
        async with (
            session.begin_nested()
        ):  # a savepoint: a failure here undoes only this read, never the live push's own work
            return bool(
                await session.scalar(
                    text("SELECT enabled FROM marketing_tool_connections WHERE tool = :t"), {"t": TOOL}
                )
            )
    except Exception:  # noqa: BLE001 - a missing table must not touch the push
        return False


async def tier_by_company(session: AsyncSession) -> dict[UUID, str]:
    """Company id to "Tier 1" / "Tier 2" / "Tier 3" for accounts that have a tier."""
    async with session.begin_nested():  # a savepoint, so a failing read cannot abort the live push's transaction
        rows = (
            await session.execute(
                text("SELECT id, abm_tier FROM companies WHERE abm_tier IS NOT NULL AND deleted_at IS NULL")
            )
        ).all()
    return {cid: TIER_LABELS[tier] for cid, tier in rows if tier in TIER_LABELS}


async def resolve_tier_field_key(session: AsyncSession, client: RecotapClient, *, create: bool) -> Optional[str]:
    """The Recotap custom-field key for the tier: env pin none, the cached key, a lookup by label, else create it (only when ``create``). None = the tier is left out of the push (there is NO tag fallback: a tag set could replace the tags Recotap's own team set)."""
    async with session.begin_nested():
        row = (await session.execute(select(WorkspaceSettings).where(WorkspaceSettings.id == 1))).scalar_one_or_none()
    if row is not None and isinstance(row.sync_schedule_settings, dict):
        if cached := (row.sync_schedule_settings.get(TIER_FIELD_SETTING) or "").strip():
            return cached

    def match(fields: list[dict]) -> Optional[str]:
        for field in fields:
            if str(field.get("label") or "").strip().lower() == TIER_FIELD_LABEL.lower():
                return str(field.get("key") or "").strip() or None
        return None

    try:
        if not client.configured():
            return None
        key = match(await client.list_account_custom_fields())
        if key is None and create:
            created = await client.create_account_custom_field(
                label=TIER_FIELD_LABEL,
                label_type="singleSelection",
                options=TIER_FIELD_OPTIONS,
                description="ABM tier set in Beacon (read only here).",
            )
            key = str((created or {}).get("key") or "").strip() or match(await client.list_account_custom_fields())
    except Exception as exc:  # noqa: BLE001 - the tier is left out; the push goes on
        logger.warning("recotap: could not resolve the ABM tier custom field: %s", str(exc)[:200])
        return None
    if key and create and row is not None:
        await merge_sync_settings_keys(session, {TIER_FIELD_SETTING: key})
        await session.commit()
    return key


def apply_tier(acct: dict, tier: Optional[str], field_key: Optional[str]) -> None:
    """Add the tier to one account payload, as the custom field only. No tier or no field key: no change. Never a tag (a tag list replaces what Recotap's team set)."""
    if tier and field_key:
        acct.setdefault("customFields", {})[field_key] = tier


def left_out(tiers: dict, field_key: Optional[str], dry_run: bool) -> Optional[str]:
    """Why the tier is not in the payloads, in words, or None when it is (or there is nothing to send)."""
    if not tiers or field_key:
        return None
    if dry_run:
        return "the field would be created on the first live run; nothing is sent until then"
    return "no custom field in Recotap"
