"""Fill attribution on old inbox leads from the UTM fields senders already sent (kept in ``inbound_leads.raw``), and carry it to the
lead's account and prospect where theirs is empty (first touch wins; nothing already set is ever changed).

The dry run is read-only (SELECTs) and writes the review sheet. --apply waits for Rakesh's own typed word, after he's read it.

    python -m gtm.tools.backfill_attribution --csv attribution.csv    # the review sheet and the counts, changing nothing
    python -m gtm.tools.backfill_attribution --apply                  # write only the "would fill" rows
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from collections import Counter

from sqlalchemy import text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.intake.attribution import ATTRIBUTION_KEYS, normalise
from gtm.platform.db import get_engine, get_session_factory

COLUMNS = ("lead_id", "email", "channel", "form", *ATTRIBUTION_KEYS, "account_id", "account_fill", "prospect_id", "prospect_fill", "flag")
_ROWS = text(
    """
    SELECT l.id, l.email, l.channel, l.form, l.raw, l.account_id, l.prospect_id,
           (c.id IS NOT NULL AND c.marketing_attribution IS NULL) AS account_empty,
           (p.id IS NOT NULL AND p.marketing_attribution IS NULL) AS prospect_empty
    FROM inbound_leads l
    LEFT JOIN companies c ON c.id = l.account_id
    LEFT JOIN contacts p ON p.id = l.prospect_id
    WHERE l.attribution IS NULL OR l.attribution = '{}'::jsonb
    """
)
_LEAD = text("UPDATE inbound_leads SET attribution = CAST(:value AS jsonb) WHERE id = :id")
_ACCOUNT = text("UPDATE companies SET marketing_attribution = CAST(:value AS jsonb) WHERE id = :id AND marketing_attribution IS NULL")
_PROSPECT = text("UPDATE contacts SET marketing_attribution = CAST(:value AS jsonb) WHERE id = :id AND marketing_attribution IS NULL")


def review(rows: list) -> tuple[Counter, list[dict], list[tuple]]:
    counts: Counter = Counter()
    sheet: list[dict] = []
    writes: list[tuple] = []
    for row in rows:
        found = normalise(row.raw if isinstance(row.raw, dict) else {})
        if not found:
            counts["no attribution in raw"] += 1
            continue
        counts["would fill"] += 1
        sheet.append({"lead_id": str(row.id), "email": row.email or "", "channel": row.channel or "", "form": row.form or "", **{k: found.get(k, "") for k in ATTRIBUTION_KEYS},
                      "account_id": str(row.account_id or ""), "account_fill": "yes" if row.account_empty else "", "prospect_id": str(row.prospect_id or ""),
                      "prospect_fill": "yes" if row.prospect_empty else "", "flag": "would fill"})  # fmt: skip
        writes.append((row.id, found, row.account_id if row.account_empty else None, row.prospect_id if row.prospect_empty else None))
    return counts, sheet, writes


async def main(csv_path: str | None, apply: bool) -> int:
    async with get_session_factory()() as session:
        counts, sheet, writes = review((await session.execute(_ROWS)).all())
        print(json.dumps(dict(counts)))
        if csv_path:
            with open(csv_path, "w", newline="") as handle:
                out = csv.DictWriter(handle, fieldnames=COLUMNS)
                out.writeheader()
                out.writerows(sheet)
        if apply:
            for lead_id, found, account_id, prospect_id in writes:
                value = json.dumps(found)
                await session.execute(_LEAD, {"id": lead_id, "value": value})
                if account_id:
                    await session.execute(_ACCOUNT, {"id": account_id, "value": value})
                if prospect_id:
                    await session.execute(_PROSPECT, {"id": prospect_id, "value": value})
            await session.commit()
            print(f"applied {len(writes)}")
    await get_engine().dispose()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", help="write the review sheet here")
    parser.add_argument("--apply", action="store_true", help="write the changes (Rakesh's typed word first)")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.csv, args.apply)))
