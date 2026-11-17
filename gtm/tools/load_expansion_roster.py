"""Load go-live dates from the client roster as expansion milestones (D42-4). Shows what it would do unless told to apply; the apply is Data's, on Rakesh's word.

    python -m gtm.tools.load_expansion_roster roster.csv            # what would change, changing nothing
    python -m gtm.tools.load_expansion_roster roster.csv --apply    # write the milestones
    python -m gtm.tools.load_expansion_roster roster.csv --report out.csv   # also write the per-row report

Columns: account and/or domain, go_live (YYYY-MM-DD), optional renewal (YYYY-MM-DD), optional notes. Loaded milestones raise no play card by themselves.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
from pathlib import Path

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.expansion import roster
from gtm.platform.db import get_engine, get_session_factory


async def main(path: Path, apply: bool, report: Path | None) -> None:
    rows = roster.parse(path.read_text())
    async with get_session_factory()() as session:
        results = await roster.load(session, rows, apply=apply)
        if apply:
            await session.commit()
        else:
            await session.rollback()
    counts: dict[str, int] = {}
    for r in results:
        counts[r.result] = counts.get(r.result, 0) + 1
    print(f"{'Applied' if apply else 'Would apply, nothing changed'}: {counts}")
    for r in results:
        print(f"  line {r.line} | {r.account} | {r.result} | {r.detail}")
    if report:
        with report.open("w", newline="") as handle:
            out = csv.writer(handle)
            out.writerow(["line", "account", "result", "detail"])
            out.writerows([r.line, r.account, r.result, r.detail] for r in results)
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("roster", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    asyncio.run(main(args.roster, args.apply, args.report))
