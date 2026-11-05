"""Put every prospect's saved phone numbers in international (E.164) form, the way new ones are saved now
(gtm.modules.prospects.phones). Shows what it would change unless told to apply.

The country comes from the number's own code, else where the prospect is, else the account's headquarters. A number with
no country to read, or that isn't a real number for its country, is left as it is and counted, never guessed. Only the
numbers change: a number's invalid or verified mark, the person's time zone and everything else stay. The dry run is
read-only (SELECTs). --apply waits for Rakesh's own word.

    python -m gtm.tools.normalise_phones            # the counts and a sample, changing nothing
    python -m gtm.tools.normalise_phones --apply    # rewrite the numbers that can be told
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.calling.route import country_of_number
from gtm.modules.prospects.phones import normalised_extras, to_e164
from gtm.modules.prospects.timezones import location_of
from gtm.platform.db import get_engine, get_session_factory

SAMPLE = 40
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
class Tally:
    counts: Counter = field(default_factory=Counter)
    by_country: Counter = field(default_factory=Counter)
    changes: list[tuple[Any, str, str, str]] = field(default_factory=list)
    unresolved: list[tuple[str, str]] = field(default_factory=list)

    def number(self, raw: str | None, places: tuple[str | None, ...]) -> str | None:
        """Count one number; its E.164 form when it changes."""
        if not (raw or "").strip():
            return None
        e164 = to_e164(raw, *places)
        if e164 is None:
            self.counts["cant_tell"] += 1
            return None
        self.by_country[country_of_number(e164) or "?"] += 1
        if e164 == raw:
            self.counts["already_e164"] += 1
            return None
        self.counts["would_change"] += 1
        return e164


class _Row:
    def __init__(self, row: Any):
        self.enrichment_data = row.enrichment_data


async def run(session: Any, *, apply: bool) -> Tally:
    tally = Tally()
    for row in (await session.execute(_ROWS)).all():
        tally.counts["prospects"] += 1
        places = (location_of(_Row(row)), row.headquarters)
        who = f"{row.name or 'No name'} ({row.account or 'no account'})"
        main = tally.number(row.phone, places)
        if main:
            tally.changes.append((row.id, who, row.phone, main))
        elif (row.phone or "").strip() and to_e164(row.phone, *places) is None:
            tally.unresolved.append((who, row.phone))
        extras = row.additional_phones if isinstance(row.additional_phones, list) else None
        changed_extras = False
        for item in extras or []:
            if isinstance(item, dict) and (new := tally.number(item.get("number"), places)):
                tally.changes.append((row.id, who, item.get("number"), new))
                changed_extras = True
        if apply and (main or changed_extras):
            await session.execute(_SAVE, {"id": row.id, "phone": main or row.phone, "extras": json.dumps(normalised_extras(extras, *places)) if extras is not None else None})
            tally.counts["prospects_changed"] += 1
    if apply:
        await session.commit()
    return tally


def report(tally: Tally, *, apply: bool) -> str:
    c = tally.counts
    lines = [
        f"{'APPLIED' if apply else 'DRY RUN'}: {c['prospects']} prospects with a number.",
        f"  numbers already in E.164: {c['already_e164']}",
        f"  numbers {'changed' if apply else 'that would change'}: {c['would_change']}" + (f" (on {c['prospects_changed']} prospects)" if apply else ""),
        f"  numbers left as they are (no country to read, or not a real number): {c['cant_tell']}",
        "  by country: " + ", ".join(f"{code} {n}" for code, n in tally.by_country.most_common()),
        f"Sample of changes (first {SAMPLE}):",
        *(f"  {who}: {old!r} -> {new}" for _, who, old, new in tally.changes[:SAMPLE]),
        f"Sample left as they are (first {SAMPLE}):",
        *(f"  {who}: {old!r}" for who, old in tally.unresolved[:SAMPLE]),
    ]
    return "\n".join(lines)


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        print(report(await run(session, apply=apply), apply=apply))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Rewrite the numbers. Only on Rakesh's word.")
    parser.add_argument("--dry-run", action="store_true", help="The default: counts and a sample, changing nothing.")
    args = parser.parse_args()
    asyncio.run(main(args.apply and not args.dry_run))
