"""Reads the existing connection records and says, in three words, where each stands. Writes nothing and never touches a secret: only 'is it saved' and a short list of non-secret ids."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_connections import catalog
from gtm.modules.marketing_connections.schemas import ConnectionCapability, ConnectionList, ConnectionRow
from gtm.modules.marketing_plan import channel_types, setup_spec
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


def _chosen(channel: ChannelRecord, ctype: channel_types.ChannelType | None, section: str, key: str) -> list[str]:
    """What the channel's setup says for one field (a string or a list as saved); the field's own default when nothing is saved and the channel type has that section."""
    saved = ((channel.setup or {}).get("sections") or {}).get(section) or {}
    if key in saved:
        value = saved[key]
    elif ctype is not None and section in ctype.sections:
        value = next((f.default for f in setup_spec.SECTIONS.get(section, ()) if f.key == key), None)
    else:
        value = None
    return [str(v) for v in value] if isinstance(value, list) else [str(value)] if value else []


def _uses(entry: catalog.Entry, channel: ChannelRecord) -> bool:
    """A channel uses a connection when the registry says what it is for it (YouTube is the YouTube connection's), or its own setup names it: Destination, Research sources, Communities."""
    found = channel_types.entry_of(channel.name)
    ctype = channel_types.BY_KEY[found.type] if found else None
    if found and found.name in entry.registry:
        return True
    return any(
        set(wanted) & set(_chosen(channel, ctype, section, key))
        for wanted, section, key in ((entry.destination, "Destination and publishing", "destination"), (entry.source, "Research inputs", "sources"), (entry.where, "Communities", "where"))
        if wanted
    )


def _used_by(entry: catalog.Entry, channels: list[ChannelRecord]) -> list[str]:
    return sorted({c.name for c in channels if _uses(entry, c)})


async def _tool_row(session: AsyncSession, entry: catalog.Entry, channels: list[ChannelRecord]) -> ConnectionRow:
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
        key=entry.key, tool=entry.name, kind=entry.kind, account=account, account_name=_short(values.get("display_name")), status=status, note=note, last_sync=row.last_synced_at,
        used_by=_used_by(entry, channels), capabilities=_capabilities(entry),
    )  # fmt: skip


async def _google_row(session: AsyncSession, entry: catalog.Entry, channels: list[ChannelRecord]) -> ConnectionRow:
    row = await session.scalar(select(GoogleSyncSettings).limit(1))
    saved = bool(row and row.service_account_key)
    status, note = _status(saved, bool(row and row.enabled), row.last_status if row else None, row.last_error if row else None, bool(row and row.last_synced_at))
    account = (row.gsc_site if entry.key == catalog.GOOGLE_SEARCH else row.ga4_property) if row else None
    return ConnectionRow(
        key=entry.key, tool=entry.name, kind=entry.kind, account=_short(account) if saved else None, status=status, note=note,
        last_sync=row.last_synced_at if row else None, used_by=_used_by(entry, channels), capabilities=_capabilities(entry),
    )  # fmt: skip


async def listing(session: AsyncSession) -> ConnectionList:
    channels = list((await session.scalars(select(ChannelRecord).order_by(ChannelRecord.name))).all())
    items = []
    for entry in catalog.ENTRIES:
        google = entry.key in (catalog.GOOGLE_SEARCH, catalog.GOOGLE_ANALYTICS)
        items.append(await (_google_row if google else _tool_row)(session, entry, channels))
    return ConnectionList(items=items)
