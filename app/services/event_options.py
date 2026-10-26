"""The shared, editable list of events offered in the deal "Marketing lead →
Events" dropdown and the Marketing Inbound forms. Stored in workspace settings;
NULL means the built-in default list below (the original hard-coded one)."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_EVENT_OPTIONS = [
    "Bangalore Round Table",
    "TSIA WBN Live",
    "CS Summit, San Francisco",
    "CCO Summit, San Francisco",
    "Gainsight Pulse EU, London",
    "Ortus Club, London",
    "CS Summit, London",
    "CCO Summit, London",
    "Virtual RT Sept3",
    "Virtual RT Oct 15",
    "TSW Event",
]

MAX_EVENT_NAME_LEN = 200


def clean_options(values: list[str]) -> list[str]:
    """Trim, drop blanks, dedupe case-insensitively (first spelling wins)."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in values or []:
        name = " ".join((raw or "").split())[:MAX_EVENT_NAME_LEN]
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append(name)
    return out


async def rename_event_everywhere(session: AsyncSession, old: str, new: str) -> dict[str, int]:
    """Carry an event rename through every record that uses the old name."""
    if not old or not new or old == new:
        return {}
    params = {"old": old, "new": new, "old_src": f"events:{old}", "new_src": f"events:{new}"}
    counts: dict[str, int] = {}
    res = await session.execute(
        text("UPDATE deals SET marketing_source = :new_src WHERE marketing_source = :old_src"), params
    )
    counts["deals"] = res.rowcount or 0
    for table in ("companies", "contacts"):
        res = await session.execute(
            text(f"UPDATE {table} SET marketing_channel = :new WHERE marketing_channel = :old"), params
        )
        counts[f"{table}_channel"] = res.rowcount or 0
        res = await session.execute(
            text(f"UPDATE {table} SET marketing_channel = :new_src WHERE marketing_channel = :old_src"), params
        )
        counts[f"{table}_channel_events"] = res.rowcount or 0
        # Event tags: swap the name, keeping order and dropping duplicates.
        res = await session.execute(
            text(
                f"""
                UPDATE {table} SET events = ARRAY(
                    SELECT e FROM unnest(array_replace(events, :old, :new)) WITH ORDINALITY AS u(e, o)
                    GROUP BY e ORDER BY min(o)
                )
                WHERE :old = ANY(events)
                """
            ),
            params,
        )
        counts[f"{table}_tags"] = res.rowcount or 0
    return counts


async def current_event_names(session: AsyncSession) -> list[str]:
    """The saved event list (or the built-in default when never edited)."""
    from app.services.permissions import get_workspace_settings_row

    row = await get_workspace_settings_row(session)
    return clean_options(row.event_options) if row.event_options is not None else list(DEFAULT_EVENT_OPTIONS)
