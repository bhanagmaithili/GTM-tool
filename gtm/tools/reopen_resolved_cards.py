"""Put back Deal cycle cards that cleared themselves on the rep's activity (rep_acted) and should not have (Rakesh, 11 Nov 2026). Lists them unless told to apply.

Pick them with --since (a UTC time: cards resolved at or after it) and/or --ids (a file with one card id per line). The dry run is read-only and shows each card, the
rule's sentence and the activity that cleared it, and writes a CSV with --csv. --apply reopens them: the card waits again, its reminder comes back with a fresh
clock, and the time it was resolved stays as the marker, so only something that happens after it can clear the card again. --apply waits for Rakesh's own typed word.

    python -m gtm.tools.reopen_resolved_cards --since 2026-11-11T14:19 --csv /tmp/resolved.csv
    python -m gtm.tools.reopen_resolved_cards --ids ids.txt --apply
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import uuid
from datetime import datetime

from sqlalchemy import select

from gtm.modules.dealcycle import rep_acted
from gtm.modules.dealcycle.models import DealDocumentRecord, DealDraftRecord
from gtm.modules.deals.models import DealRecord
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def find(session, since: datetime | None, ids: set[uuid.UUID] | None) -> list[tuple[str, object, str]]:
    found: list[tuple[str, object, str]] = []
    for kind, model in (("draft", DealDraftRecord), ("document", DealDocumentRecord)):
        query = select(model).where(model.status == rep_acted.RESOLVED, model.resolved_reason.is_not(None))
        if since is not None:
            query = query.where(model.resolved_at >= since)
        if ids is not None:
            query = query.where(model.id.in_(ids))
        found += [(kind, row, row.subject if kind == "draft" else row.title) for row in (await session.scalars(query.order_by(model.resolved_at))).all()]
    return found


async def main(since: datetime | None, ids_file: str | None, csv_path: str | None, apply: bool) -> None:
    if since is None and ids_file is None:
        raise SystemExit("Give --since or --ids: this will not pick every resolved card by default.")
    ids = {uuid.UUID(line.strip()) for line in open(ids_file) if line.strip()} if ids_file else None
    async with get_session_factory()() as session:
        now = utc_now_naive()
        found = await find(session, since, ids)
        names = dict((await session.execute(select(DealRecord.id, DealRecord.name).where(DealRecord.id.in_({row.deal_id for _, row, _ in found})))).tuples().all()) if found else {}
        print(f"{len(found)} resolved cards match.")
        if csv_path:
            with open(csv_path, "w", newline="") as handle:
                out = csv.writer(handle)
                out.writerow(["card_id", "card_type", "card", "deal", "resolved_at_utc", "shown_as", "activity_id"])
                for kind, row, label in found:
                    out.writerow([row.id, kind, label or row.prompt_key, names.get(row.deal_id, row.deal_id), row.resolved_at.isoformat() if row.resolved_at else "", row.resolved_reason, row.resolved_activity_id or ""])
            print(f"Written to {csv_path}")
        if apply:
            done = 0
            for kind, row, _ in found:
                done += int(await rep_acted.reopen(session, kind, row.id, now))
            await session.commit()
            print(f"Reopened {done} cards.")
        else:
            await session.rollback()
            print("Dry run: nothing changed. --apply reopens them, on Rakesh's typed word.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", type=datetime.fromisoformat, help="Cards resolved at or after this UTC time, e.g. 2026-11-11T14:19.")
    parser.add_argument("--ids", help="A file with one card id per line.")
    parser.add_argument("--csv", help="Write the list here.")
    parser.add_argument("--apply", action="store_true", help="Reopen them (only on Rakesh's typed word).")
    args = parser.parse_args()
    asyncio.run(main(args.since, args.ids, args.csv, args.apply))
