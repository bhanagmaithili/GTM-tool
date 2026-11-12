"""Settle, once, every LinkedIn step waiting on Watchtower on the rep's word (Rakesh, 12 Nov 2026). Lists them unless told to apply.

The steps are the ones the catch-up card and Review & send's "Waiting for Watchtower" show as unconfirmed, for every rep: marked sent (checking), approved
(queued or not), or Open link clicked. Held (Not a fit) steps and a message waiting on an acceptance are not touched. Each is done through the same code as a
Mark sent check settled after 7 days: "Marked done on the rep's word (<day>)", dated by its Mark sent (else the click, else the approval), a connect counted once
per rep and person, the queue row and check closed, the campaign moved on. Nothing is sent and no AI is used. --apply waits for the owner's typed word.

    python -m gtm.tools.settle_waiting_on_word --csv /tmp/settle.csv   # the list and totals, changing nothing
    python -m gtm.tools.settle_waiting_on_word --apply                 # settle them: one transaction per rep, committed per rep; a second run finds nothing
    python -m gtm.tools.settle_waiting_on_word --clicked-only --csv /tmp/settle.csv   # only the steps with an Open link click (dry run); add --apply to settle just those

In the deployed backend pod (the way the repo's other gtm/tools scripts run; check the deployment name with `kubectl -n gtm-prod get deploy`):

    kubectl -n gtm-prod exec deploy/gtm-backend -- python -m gtm.tools.settle_waiting_on_word --csv /tmp/settle.csv
    kubectl -n gtm-prod cp gtm-prod/<backend-pod>:/tmp/settle.csv ./settle.csv
    kubectl -n gtm-prod exec deploy/gtm-backend -- python -m gtm.tools.settle_waiting_on_word --apply
"""
from __future__ import annotations

import argparse
import asyncio
import csv
from collections import Counter

from gtm.modules.linkedin_send import settle_on_word
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

COLUMNS = ["rep", "person", "account", "kind", "channel_state", "has_open_link_click", "date_it_will_carry", "source_of_date", "counts_a_new_activity", "what_changes"]


def _totals(plans: list[settle_on_word.Plan]) -> None:
    print(f"{len(plans)} steps would be settled.")
    for label, counter in (("rep", Counter(plan.rep or str(plan.rep_id) for plan in plans)), ("state", Counter(plan.state for plan in plans))):
        print(f"By {label}: " + ", ".join(f"{name} {count}" for name, count in sorted(counter.items())))


async def main(apply: bool, csv_path: str | None, clicked_only: bool = False) -> None:
    async with get_session_factory()() as session:
        plans = await settle_on_word.find(session, clicked_only=clicked_only)
    _totals(plans)
    if csv_path:
        with open(csv_path, "w", newline="") as handle:
            out = csv.writer(handle)
            out.writerow(COLUMNS)
            for plan in plans:
                out.writerow([plan.rep, plan.person, plan.account, plan.kind, plan.state, "yes" if plan.has_click else "no", plan.at.date().isoformat(), plan.source, "yes" if plan.counts else "no", plan.what_changes])
        print(f"Written to {csv_path}")
    if apply:
        changed: Counter[str] = Counter()
        for rep_id in sorted({plan.rep_id for plan in plans}, key=str):
            async with get_session_factory()() as session:  # one transaction per rep, found again inside it
                now = utc_now_naive()
                mine = await settle_on_word.find(session, rep_id, clicked_only=clicked_only)
                done = await settle_on_word.apply(session, mine, now)
                await session.commit()
            name = next((plan.rep for plan in plans if plan.rep_id == rep_id), "") or str(rep_id)
            changed[name] += done
            print(f"{name}: settled {done} of {len(mine)} steps ({sum(1 for plan in mine if plan.counts)} new touches logged).")
        print(f"Settled {sum(changed.values())} steps in all.")
    else:
        print("Dry run: nothing changed. --apply settles them, on the owner's typed word.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Settle them (only on the owner's typed word).")
    parser.add_argument("--csv", help="Write the list here.")
    parser.add_argument("--clicked-only", action="store_true", help="Only steps with an Open link click (Mark sent or not); dated Mark sent, else the click; the rest are left as they are.")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.csv, args.clicked_only))
