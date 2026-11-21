"""Reads the existing connection records and says, in three words, where each stands. Writes nothing and never touches a secret: only 'is it saved' and a short list of non-secret ids."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_connections import catalog
from gtm.modules.marketing_connections.schemas import ConnectionCapability, ConnectionList, ConnectionRow
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tool_sync import service as tools
from gtm.modules.tool_sync.models import ToolConnection
from gtm.modules.tool_sync.registry import SPECS

CONNECTED, NEEDS_SIGN_IN, NOT_CONNECTED = "connected", "needs_sign_in", "not_connected"
SHORT = 160


def _short(text: str | None) -> str | None:
    text = " ".join((text or "").split())
    return (text[: SHORT - 1] + "…") if len(text) > SHORT else text or None


def _status(saved: bool, enabled: bool, last_status: str | None, last_error: str | None, synced: bool) -> tuple[str, str | None]:
    """Not connected = nothing saved, or saved but switched off. Needs sign-in = switched on and the last read was refused or failed. Connected = on, saved and the last read was fine."""
    if not saved:
        return NOT_CONNECTED, "Nothing saved yet."
    if not enabled:
        return NOT_CONNECTED, "Saved, switched off."
    if last_status == "failed":
        return NEEDS_SIGN_IN, _short(last_error) or "The last read failed."
    return CONNECTED, None if synced else "Switched on, not read yet."


def _capabilities(entry: catalog.Entry) -> list[ConnectionCapability]:
    return [ConnectionCapability(key=k, label=label, available=k in entry.can) for k, label in catalog.CAPABILITIES]


def _used_by(entry: catalog.Entry, names: list[str]) -> list[str]:
    return [n for n in names if any(w in n.lower() for w in entry.channels)]


async def _tool_row(session: AsyncSession, entry: catalog.Entry, names: list[str]) -> ConnectionRow:
    spec = SPECS.get(entry.tool or "")
    if spec is None:
        return ConnectionRow(key=entry.key, tool=entry.name, kind=entry.kind, status=NOT_CONNECTED, note="Not available in this build.", capabilities=_capabilities(entry))
    row = await session.get(ToolConnection, spec.tool) or ToolConnection(tool=spec.tool, enabled=False, settings={})
    values = tools._values(spec, row)
    status, note = _status(tools._ready(spec, row), bool(row.enabled), row.last_status, row.last_error, row.last_synced_at is not None)
    account = None
    if entry.account_field and entry.account_field not in spec.secret_names:
        account = _short(values.get(entry.account_field))
    return ConnectionRow(
        key=entry.key, tool=entry.name, kind=entry.kind, account=account, status=status, note=note, last_sync=row.last_synced_at,
        used_by=_used_by(entry, names), capabilities=_capabilities(entry),
    )  # fmt: skip


async def _google_row(session: AsyncSession, entry: catalog.Entry, names: list[str]) -> ConnectionRow:
    row = await session.scalar(select(GoogleSyncSettings).limit(1))
    saved = bool(row and row.service_account_key)
    status, note = _status(saved, bool(row and row.enabled), row.last_status if row else None, row.last_error if row else None, bool(row and row.last_synced_at))
    account = (row.gsc_site if entry.key == catalog.GOOGLE_SEARCH else row.ga4_property) if row else None
    return ConnectionRow(
        key=entry.key, tool=entry.name, kind=entry.kind, account=_short(account) if saved else None, status=status, note=note,
        last_sync=row.last_synced_at if row else None, used_by=_used_by(entry, names), capabilities=_capabilities(entry),
    )  # fmt: skip


async def listing(session: AsyncSession) -> ConnectionList:
    names = sorted(set((await session.scalars(select(ChannelRecord.name))).all()))
    items = []
    for entry in catalog.ENTRIES:
        google = entry.key in (catalog.GOOGLE_SEARCH, catalog.GOOGLE_ANALYTICS)
        items.append(await (_google_row if google else _tool_row)(session, entry, names))
    return ConnectionList(items=items)
