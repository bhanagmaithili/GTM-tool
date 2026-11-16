"""Standing rule: Rakesh is never the named sender in anything a prospect sees (R3 item 7). Finds sequence steps whose subject or body names him as the sign-off and
changes the sign-off line to the merge field {{sender_first_name}} (the assigned SDR or AE; "The Beacon team" when there is none). Lists them unless told to apply.

    python -m gtm.tools.fix_sequence_signatures --csv /tmp/signatures.csv   # the list: every step, its sequence and version, and the exact change; changes nothing
    python -m gtm.tools.fix_sequence_signatures --apply                     # make the change (one transaction); a second run finds nothing

Only a line that is just the name (e.g. "Rakesh" or "Rakesh Kumar", optionally after "Thanks,"/"Best,") is replaced. Any other mention of the name is listed as
"review by hand" and never changed. Covers every step of every sequence and version, drafts included. Nothing is sent. A production write: --apply waits for the owner's typed word.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import re

from sqlalchemy import select

from gtm.modules.sequences.models import SequenceRecord, StepRecord, VersionRecord
from gtm.platform.db import get_engine, get_session_factory

NAME = re.compile(r"\bRakesh\b", re.I)
SIGN_LINE = re.compile(r"^[ \t]*Rakesh(?:[ \t]+[A-Z][a-z]+)?[ \t]*$", re.I | re.M)
FIELD = "{{sender_first_name}}"
COLUMNS = ["sequence", "sequence_status", "version", "version_status", "step_order", "step_kind", "what", "change"]


def plan(text: str | None) -> tuple[str | None, bool]:
    """The text with the sign-off lines changed, and whether another mention of the name is left for a person to review."""
    if not text:
        return text, False
    changed = SIGN_LINE.sub(FIELD, text)
    return changed, bool(NAME.search(changed))


async def main(apply: bool, csv_path: str | None) -> None:
    rows: list[list[str]] = []
    async with get_session_factory()() as session:
        found = (await session.execute(select(StepRecord, SequenceRecord, VersionRecord).join(SequenceRecord, SequenceRecord.id == StepRecord.sequence_id).outerjoin(VersionRecord, VersionRecord.id == StepRecord.version_id))).all()
        for step, sequence, version in found:
            for field in ("subject", "body", "title", "notes"):
                before = getattr(step, field)
                after, left = plan(before)
                if after != before:
                    rows.append([sequence.name, sequence.status, str(version.number) if version else "", version.status if version else "", str(step.order), step.kind, field, "sign-off -> {{sender_first_name}}"])
                    if apply:
                        setattr(step, field, after)
                if left:
                    rows.append([sequence.name, sequence.status, str(version.number) if version else "", version.status if version else "", str(step.order), step.kind, field, "review by hand: the name is mentioned elsewhere"])
        if apply:
            await session.commit()
    changes = sum(1 for r in rows if r[-1].startswith("sign-off"))
    print(f"{changes} fields {'changed' if apply else 'would change'}; {len(rows) - changes} mentions left to review by hand.")
    if csv_path:
        with open(csv_path, "w", newline="") as handle:
            out = csv.writer(handle)
            out.writerow(COLUMNS)
            out.writerows(rows)
        print(f"Written to {csv_path}")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--csv")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.csv))
