"""Put prospects' saved phone numbers in international (E.164) form where the country is certain, the way new ones are saved
(gtm.modules.prospects.phones.decide). Lists every number for review unless told to apply.

A typed +code (or 00) is used as typed. Without one, only a confirmed country: where the prospect is, else the account's
headquarters, when it names a country. A number that could also be a mobile in another likely country is ambiguous; one with
no country, or that isn't a real number there, is invalid or has no country. Those are all left exactly as typed. Only
"would change" rows are ever written, and only the number: its invalid or verified mark, the time zone and everything else
stay. The dry run is read-only (SELECTs) and writes the review sheet. --apply waits for Rakesh's own word, after he's read it.

    python -m gtm.tools.normalise_phones --csv phones.csv    # the review sheet and the counts, changing nothing
    python -m gtm.tools.normalise_phones --apply             # rewrite only the "would change" numbers
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.calling.route import country_of_place
from gtm.modules.prospects.phones import Decision, decide, normalised_extras
from gtm.modules.prospects.timezones import location_of
from gtm.platform.db import get_engine, get_session_factory

COLUMNS = ("contact_id", "name", "account", "account_hq_country", "prospect_country", "raw", "proposed", "country_used", "how_decided", "flag")
_ROWS = text(
    """
    SELECT c.id, trim(concat_ws(' ', c.first_name, c.last_name)) AS name, c.phone, c.additional_phones, c.enrichment_data, co.name AS account,
           co.headquarters
    FROM contacts c LEFT JOIN companies co ON co.id = c.company_id
    WHERE nullif(trim(coalesce(c.phone, '')), '') IS NOT NULL OR jsonb_typeof(c.additional_phones) = 'array'
    """
)
_SAVE = text("UPDATE contacts SET phone = :phone, additional_phones = CAST(:extras AS jsonb), updated_at = now() WHERE id = :id")


@dataclass
class Review:
    counts: Counter = field(default_factory=Counter)
    rows: list[dict[str, Any]] = field(default_factory=list)

    def add(self, row: Any, raw: str, decision: Decision, prospect_place: str | None, hq_place: str | None) -> None:
        self.counts[decision.flag] += 1
        self.rows.append({
            "contact_id": str(row.id), "name": row.name, "account": row.account or "", "account_hq_country": country_of_place(hq_place) or "",
            "prospect_country": country_of_place(prospect_place) or "", "raw": raw, "proposed": decision.proposed if decision.flag == "would change" else "",
            "country_used": decision.country or "", "how_decided": decision.how, "flag": decision.flag,
        })  # fmt: skip


class _Row:
    def __init__(self, row: Any):
        self.enrichment_data = row.enrichment_data


async def run(session: Any, *, apply: bool) -> Review:
    review = Review()
    for row in (await session.execute(_ROWS)).all():
        places = (location_of(_Row(row)), row.headquarters)
        changed = False
        main = row.phone
        if (row.phone or "").strip():
            decision = decide(row.phone, *places)
            review.add(row, row.phone, decision, *places)
            if decision.flag == "would change":
                main, changed = decision.proposed, True
        extras = row.additional_phones if isinstance(row.additional_phones, list) else None
        for item in extras or []:
            if isinstance(item, dict) and (number := str(item.get("number") or "").strip()):
                decision = decide(number, *places)
                review.add(row, number, decision, *places)
                changed |= decision.flag == "would change"
        if apply and changed:
            await session.execute(_SAVE, {"id": row.id, "phone": main, "extras": json.dumps(normalised_extras(extras, *places)) if extras is not None else None})
            review.counts["prospects_changed"] += 1
    if apply:
        await session.commit()
    return review


def write_csv(review: Review, out: Any) -> None:
    writer = csv.DictWriter(out, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(review.rows)


def report(review: Review, *, apply: bool) -> str:
    c = review.counts
    flags = ", ".join(f"{flag} {c[flag]}" for flag in ("would change", "already E.164", "ambiguous", "no country", "invalid"))
    return f"{'APPLIED' if apply else 'DRY RUN'}: {len(review.rows)} numbers: {flags}" + (f"; {c['prospects_changed']} prospects changed" if apply else "")


async def main(apply: bool, csv_path: str | None) -> None:
    async with get_session_factory()() as session:
        review = await run(session, apply=apply)
    if csv_path == "-":
        write_csv(review, sys.stdout)
    elif csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as out:
            write_csv(review, out)
    print(report(review, apply=apply), file=sys.stderr)
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Rewrite only the 'would change' numbers. Only on Rakesh's word, after the review sheet.")
    parser.add_argument("--dry-run", action="store_true", help="The default: the review sheet and counts, changing nothing.")
    parser.add_argument("--csv", help="Where to write the review sheet, one row per number ('-' for stdout).")
    args = parser.parse_args()
    asyncio.run(main(args.apply and not args.dry_run, args.csv))
