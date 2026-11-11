"""Clear the Deal cycle cards already open that the rep has since acted on (Rakesh, 11 Nov 2026). Lists them unless told to apply.

From the deploy on, the minute tick and each email filed on a deal do this as it happens (gtm.modules.dealcycle.rep_acted). This is for what was
open before. The dry run is read-only (SELECTs) and writes a CSV: card, type, deal, which rule matched, the activity, when, and the sentence the card will
show. --apply waits for Rakesh's own typed word. Nothing is sent and no AI is used.

    python -m gtm.tools.clear_cards_rep_acted --csv /tmp/cards.csv     # the list, changing nothing
    python -m gtm.tools.clear_cards_rep_acted --apply                  # clear them, each with its sentence
"""
from __future__ import annotations

import argparse
import asyncio
import csv
from collections import Counter

from sqlalchemy import select

from gtm.modules.dealcycle import rep_acted
from gtm.modules.deals.models import DealRecord
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def main(apply: bool, csv_path: str | None) -> None:
    async with get_session_factory()() as session:
        now = utc_now_naive()
        found = await rep_acted.find(session, now)
        names = dict((await session.execute(select(DealRecord.id, DealRecord.name).where(DealRecord.id.in_({hit.deal_id for hit in found})))).tuples().all()) if found else {}
        clears = [hit for hit in found if not hit.flag_only]
        print(f"{len(clears)} open cards would clear: " + ", ".join(f"{count} by {rule}" for rule, count in sorted(Counter(hit.rule for hit in clears).items())))
        print(f"{len(found) - len(clears)} more have only someone outside the deal's team acting: listed, not cleared.")
        if csv_path:
            with open(csv_path, "w", newline="") as handle:
                out = csv.writer(handle)
                out.writerow(["card_id", "card_type", "card", "deal", "rule", "activity_id", "when", "shown_as", "would_clear"])
                for hit in found:
                    out.writerow([hit.card_id, hit.card_type, hit.label, names.get(hit.deal_id, hit.deal_id), hit.rule, hit.activity_id or "", hit.at.isoformat(), hit.sentence, "no: someone to judge" if hit.flag_only else "yes"])
            print(f"Written to {csv_path}")
        if apply:
            print(f"Cleared {await rep_acted.apply(session, found, now)} cards.")
            await session.commit()
        else:
            await session.rollback()
            print("Dry run: nothing changed. --apply clears them, on Rakesh's word.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Clear them (only on Rakesh's typed word).")
    parser.add_argument("--csv", help="Write the list here.")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.csv))
