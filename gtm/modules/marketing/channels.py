"""Marketing channels: the list Marketing Inbound leads and marketing deals are filed under.

The legacy app keeps it in ``workspace_settings.channel_options`` (NULL means
the built-in list) and checks every new marketing lead against it, so Settings
reads and writes that same column instead of a ``picklists`` row, and both
apps always offer, check and label the same channels:

- an entry is ``{"value", "label", "items"}``. A channel's key never changes,
  only its label, so renaming a channel touches no records;
- ``items`` are the channel's own options (a campaign, an ad set), picked in a
  second dropdown and stored on records as ``"<key>:<option>"``. Renaming one
  carries through to the deals, accounts, prospects and inbox leads using it;
- a removed channel stays in the column, marked ``hidden``, so records keep
  their label;
- Events and Other have no options of their own: they ask for the event, or a
  description (``"events:<name>"``, ``"other:<text>"``).
"""
from __future__ import annotations

import uuid
from typing import Any, get_args

from sqlalchemy import JSON, Integer, String, case, column, false, func, insert, null, or_, select, table, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import picklists
from gtm.platform.audit import bind_actor
from gtm.platform.picklists import Color, PicklistOption, RenamedItem

ENTITY, FIELD = "deal", "marketing_source"
COLORS = frozenset(get_args(Color))
DETAIL_FLAGS = ("needs_detail", "needs_event")

_settings = table("workspace_settings", column("id", Integer), column("channel_options", JSON))
# Every column that stores a channel value, so a renamed option follows everywhere.
_USES = [
    table(name, column(col, String)).c[col]
    for name, col in (
        ("deals", "marketing_source"), ("companies", "marketing_channel"), ("contacts", "marketing_channel"),
        ("inbound_leads", "channel"), ("integration_keys", "channel"),
    )
]  # fmt: skip


def asks_detail(option: PicklistOption | None) -> bool:
    """Events and Other: picking them asks for the event or a description, not one of their own options."""
    return bool(option and any(option.flags.get(flag) for flag in DETAIL_FLAGS))


def _defaults() -> dict[str, PicklistOption]:
    # The deal vocabulary registers the built-in channels with this store, so it's imported here, not at the top.
    from gtm.modules.deals import vocabulary  # noqa: F401

    return {option.value: option for option in picklists.defaults(ENTITY, FIELD)}


async def _stored(session: AsyncSession) -> list[dict[str, Any]] | None:
    raw = await session.scalar(select(_settings.c.channel_options).where(_settings.c.id == 1))
    if not isinstance(raw, list):
        return None
    seen: set[str] = set()
    entries = []
    for entry in raw:
        if isinstance(entry, dict) and entry.get("value") and str(entry["value"]) not in seen:
            seen.add(str(entry["value"]))
            entries.append(dict(entry))
    return entries


def _option(entry: dict[str, Any], default: PicklistOption | None) -> PicklistOption:
    value = str(entry["value"])
    color = entry.get("color", default.color if default else "gray")
    hint = entry["hint"] if "hint" in entry else (default.hint if default else None)
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    return PicklistOption(
        value=value,
        label=str(entry.get("label") or (default.label if default else value)),
        color=color if color in COLORS else "gray",
        hint=str(hint) if hint else None,
        flags=dict(default.flags) if default else {},
        items=None if asks_detail(default) else [str(item) for item in items if str(item).strip()],
    )


def _entry(option: PicklistOption) -> dict[str, Any]:
    entry: dict[str, Any] = {"value": option.value, "label": option.label, "color": option.color, "hint": option.hint}
    if option.items is not None:
        entry["items"] = list(option.items)
    return entry


class MarketingChannels:
    """The ``deal.marketing_source`` picklist, kept where the legacy app keeps it."""

    async def load(self, session: AsyncSession) -> list[PicklistOption] | None:
        stored = await _stored(session)
        if stored is None:
            return None
        known = _defaults()
        shown = [_option(entry, known.get(str(entry["value"]))) for entry in stored if not entry.get("hidden")]
        present = {option.value for option in shown}
        # Events and Other always stay, even in a list edited by hand.
        return shown + [option for option in known.values() if asks_detail(option) and option.value not in present]

    async def save(self, session: AsyncSession, options: list[PicklistOption], renames: list[RenamedItem], actor_id: uuid.UUID) -> None:
        before = await _stored(session)
        entries = [_entry(option) for option in options]
        kept = {entry["value"] for entry in entries}
        old = before if before is not None else [_entry(option) for option in _defaults().values()]
        entries += [{**entry, "hidden": True} for entry in old if entry["value"] not in kept]
        await _move(session, renames, actor_id)
        await _write(session, entries)

    async def reset(self, session: AsyncSession) -> None:
        await _write(session, None)

    async def retired(self, session: AsyncSession) -> set[str]:
        """Removed channels' keys: their records keep them, so a new channel with the same name gets ``<key>_2``."""
        return {str(entry["value"]) for entry in await _stored(session) or [] if entry.get("hidden")}


async def _move(session: AsyncSession, renames: list[RenamedItem], actor_id: uuid.UUID) -> None:
    """Records follow their renamed options, every rename at once: swapping two names, or renaming A to B and C to A,
    must not merge them, as applying the renames one after another would."""
    moves = {f"{rename.value}:{rename.before}": f"{rename.value}:{rename.after}" for rename in renames}
    if not moves:
        return
    await bind_actor(session, actor_id)
    for use in _USES:
        await session.execute(update(use.table).where(use.in_(list(moves))).values({use.name: case(moves, value=use, else_=use)}))


async def labels(session: AsyncSession) -> dict[str, str]:
    """Every channel's label by key, removed ones included, so older records keep reading as they did."""
    known = {value: option.label for value, option in _defaults().items()}
    for entry in await _stored(session) or []:
        if entry.get("label"):
            known[str(entry["value"])] = str(entry["label"])
    return known


async def _write(session: AsyncSession, entries: list[dict[str, Any]] | None) -> None:
    value = null() if entries is None else entries
    if await session.scalar(select(_settings.c.id).where(_settings.c.id == 1)) is None:
        await session.execute(insert(_settings).values(id=1, channel_options=value))
    else:
        await session.execute(update(_settings).where(_settings.c.id == 1).values(channel_options=value))


def channel_clause(col: Any, values: tuple[str, ...]):
    """A list filter on a stored channel: a bare key ("linkedin_ads") matches the channel with any of its options, and
    "key:option" matches that option alone. Case-insensitive, since older records hold a bare "Events"."""
    clauses = []
    lowered = func.lower(col)
    for value in values:
        text = value.strip().lower()
        if not text:
            continue
        clauses.append(lowered == text if ":" in text else or_(lowered == text, lowered.like(f"{text}:%")))
    return or_(*clauses) if clauses else false()
