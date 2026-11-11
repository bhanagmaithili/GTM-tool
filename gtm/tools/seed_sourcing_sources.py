"""Load the sourcing catalog from a CSV into sourcing_sources. Shows what it would do unless told to apply (source-state plan, step 2).

Why: the table starts empty and is never filled from anything but an approved list (Rakesh, 10 Nov; Verify's seed CSVs). This reads one such file, checks every row, and
shows what would be created, what would change, and what is refused and why. Nothing is invented: a row that fails a check is refused, not repaired.

    python -m gtm.tools.seed_sourcing_sources FILE.csv --offline          # checks the file only, no database (the default report below, without create/update)
    python -m gtm.tools.seed_sourcing_sources FILE.csv                    # the dry run against the database: new, changed, unchanged, refused
    python -m gtm.tools.seed_sourcing_sources FILE.csv --apply            # does it; every new row is added DISABLED

The CSV: source_id, channel, motion, name, url_or_query are required; geo, date, params (JSON) and status are read when there. A row needs a status (the note that
says it was checked, such as "verified 200 10 Nov"), kept on the row as params.verified. The date goes in params.date. A motion written "M1/M2" is one row for the first
motion, with all of them in params.motions, and is listed so someone can say if it should be another. An existing row (same source_id) has its catalog fields brought in
line (name, channel, motion, address, geo, params), and keeps its enabled setting and all of its state, unless the address changed: then it starts again from page 1.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.sourcing.source_models import CHANNELS, MOTIONS, SourcingSourceRecord
from gtm.modules.sourcing.source_state import MAX_PARAMS_BYTES, MAX_URL
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,79}$")
REQUIRED = ("source_id", "channel", "motion", "name", "url_or_query")


@dataclass
class Row:
    line: int
    source_id: str = ""
    channel: str = ""
    motion: str = ""
    name: str = ""
    url_or_query: str = ""
    geo: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    action: str = ""  # new, changed, unchanged, refused


def read_rows(path: str) -> list[Row]:
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in REQUIRED if name not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit(f"The file has no {', '.join(missing)} column.")
        rows = [_read(line, raw) for line, raw in enumerate(reader, start=2)]
    seen: dict[str, int] = {}
    for row in rows:
        if row.source_id in seen:
            row.problems.append(f"the same source_id as line {seen[row.source_id]}")
        seen.setdefault(row.source_id, row.line)
    return rows


def _read(line: int, raw: dict[str, str]) -> Row:
    row = Row(line, (raw.get("source_id") or "").strip(), (raw.get("channel") or "").strip(), (raw.get("motion") or "").strip(), (raw.get("name") or "").strip(), (raw.get("url_or_query") or "").strip(), (raw.get("geo") or "").strip() or None)
    if not _ID.match(row.source_id):
        row.problems.append("the source_id is not 2 to 80 lower-case letters, digits, dots, dashes or underscores")
    if row.channel not in CHANNELS:
        row.problems.append(f"the channel {row.channel!r} is not one of {', '.join(CHANNELS)}")
    motions = [part.strip() for part in re.split(r"[/,]", row.motion) if part.strip()]
    if not motions or any(part not in MOTIONS for part in motions):
        row.problems.append(f"the motion {row.motion!r} is not M1, M2, M3 or M4 (or a list of them with /)")
    else:
        row.motion = motions[0]
        if len(motions) > 1:
            row.notes.append(f"several motions {'/'.join(motions)}: the row is for {motions[0]}")
    if not (1 <= len(row.url_or_query) <= MAX_URL):
        row.problems.append(f"the address or query needs 1 to {MAX_URL} characters")
    if not row.name:
        row.problems.append("no name")
    status = (raw.get("status") or "").strip()
    if not status:
        row.problems.append("no status: a row needs the note that says it was checked")
    try:
        params = json.loads(raw["params"]) if (raw.get("params") or "").strip() else {}
        if not isinstance(params, dict):
            raise ValueError
    except (ValueError, TypeError):
        row.problems.append("params is not a JSON object")
        params = {}
    params = {**params, **({"date": raw["date"].strip()} if (raw.get("date") or "").strip() else {}), **({"verified": status} if status else {}), **({"motions": motions} if len(motions) > 1 else {})}
    if len(json.dumps(params)) > MAX_PARAMS_BYTES:
        row.problems.append(f"the extra settings are over {MAX_PARAMS_BYTES} bytes")
    row.params = params
    return row


async def decide(session: Any, rows: list[Row]) -> None:
    """New, changed or unchanged for each row that passed its checks."""
    for row in rows:
        if row.problems:
            row.action = "refused"
            continue
        found = await session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == row.source_id))
        if found is None:
            row.action = "new"
        elif (found.channel, found.motion, found.name, found.url_or_query, found.geo, found.params or {}) == (row.channel, row.motion, row.name, row.url_or_query, row.geo, row.params):
            row.action = "unchanged"
        else:
            row.action = "changed"
            if found.url_or_query != row.url_or_query:
                row.notes.append("the address changed: it starts again from page 1")


async def apply(session: Any, rows: list[Row]) -> None:
    for row in rows:
        if row.action == "new":
            session.add(SourcingSourceRecord(source_id=row.source_id, channel=row.channel, motion=row.motion, name=row.name[:200], url_or_query=row.url_or_query, geo=row.geo, params=row.params, enabled=False))
        elif row.action == "changed":
            found = await session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == row.source_id))
            restart = found.url_or_query != row.url_or_query
            found.channel, found.motion, found.name, found.url_or_query, found.geo, found.params, found.updated_at = row.channel, row.motion, row.name[:200], row.url_or_query, row.geo, row.params, utc_now_naive()
            if restart:
                found.next_page, found.empty_streak, found.exhausted, found.exhausted_until, found.error_streak = 1, 0, False, None, 0
                found.last_mined_at, found.last_new_count, found.last_seen_count, found.last_status, found.last_error, found.last_run_id = None, 0, 0, None, None, None


def report(rows: list[Row], offline: bool, applied: bool) -> list[str]:
    counts: dict[str, int] = {}
    for row in rows:
        key = row.action or ("ok" if not row.problems else "refused")
        counts[key] = counts.get(key, 0) + 1
    verb = "done" if applied else "would be done" if not offline else "checked only"
    lines = [f"{len(rows)} rows in the file ({verb}): " + ", ".join(f"{count} {name}" for name, count in sorted(counts.items()))]
    for row in rows:
        mark = (row.action or ("ok" if not row.problems else "refused")).upper()
        lines.append(f"  line {row.line:>3} {mark:<9} {row.source_id or '(no id)':<34} {row.motion:<3} {row.channel:<11} {row.name[:48]}" + (f"  [{'; '.join(row.problems)}]" if row.problems else "") + (f"  ({'; '.join(row.notes)})" if row.notes else ""))
    return lines


async def run(path: str, *, apply_it: bool, offline: bool) -> list[str]:
    rows = read_rows(path)
    if not offline:
        async with get_session_factory()() as session:
            await decide(session, rows)
            if apply_it:
                await apply(session, rows)
                await session.commit()
            else:
                await session.rollback()
    return report(rows, offline, apply_it)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--offline", action="store_true", help="only check the file; no database")
    args = parser.parse_args()
    if args.apply and args.offline:
        raise SystemExit("--apply needs the database.")
    lines = asyncio.run(run(args.csv, apply_it=args.apply, offline=args.offline))
    print("\n".join(lines))
    if not args.offline:
        asyncio.run(get_engine().dispose())
    sys.exit(0)


if __name__ == "__main__":
    main()
