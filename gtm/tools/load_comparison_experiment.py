"""Enter the Control panel experiment 'Comparison vs category pages' (marketing 52 ask A2-3). DRY RUN BY DEFAULT; Data applies on Rakesh's word.

    python -m gtm.tools.load_comparison_experiment --out /data/out/w8_comparison_experiment.csv
    python -m gtm.tools.load_comparison_experiment --apply --confirm-write-experiment --by-word-of rakesh --journal /data/out/w8_journal.jsonl

Writes one CSV row of what would be created, already exists by name, or is refused, and one row per gap. Creates at most one experiment; never edits or deletes one.
--apply is refused without --confirm-write-experiment.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from datetime import datetime, timezone

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.marketing_plan import experiment_loader
from gtm.platform.db import get_engine, get_session_factory


def write_report(result: dict, path: str, applied: bool) -> None:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["kind", "name", "action", "reason_or_gap", "metric", "channel"])
        out.writerow(["experiment", result["name"], ("created" if applied and result["action"] == "create" else result["action"] if applied or result["action"] != "create" else "would create"),
                      result["reason"], result["metric"], result["channel"] or ""])
        for gap in result["gaps"]:
            out.writerow(["gap", result["name"], "", gap, "", ""])


async def main(args: argparse.Namespace) -> int:
    if args.apply and not (args.confirm_write_experiment and args.by_word_of):
        print("Refused: --apply needs --confirm-write-experiment and --by-word-of NAME. Nothing written.", file=sys.stderr)
        return 2
    async with get_session_factory()() as session:
        result = await experiment_loader.apply(session, dry_run=not args.apply)
        if args.apply and result["action"] == "create":
            await session.commit()
            if args.journal:
                with open(args.journal, "a") as handle:
                    handle.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "by_word_of": args.by_word_of, "created": "mp_experiment", "id": result.get("experiment_id"), "name": result["name"]}) + "\n")
        else:
            await session.rollback()
    await get_engine().dispose()
    write_report(result, args.out, args.apply)
    print(json.dumps({k: v for k, v in result.items() if k not in ("hypothesis", "change")}, indent=1))
    return 1 if result["action"] == "refuse" else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-write-experiment", action="store_true")
    parser.add_argument("--by-word-of", default="")
    parser.add_argument("--journal", default="")
    parser.add_argument("--out", default="w8_comparison_experiment.csv")
    sys.exit(asyncio.run(main(parser.parse_args())))
