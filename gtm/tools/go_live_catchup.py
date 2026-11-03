"""The go-live day catch-up (spec 40.8). Shows what it would do unless told to apply. Applying puts failed LinkedIn steps back on Watchtower's queue, so they go out once the rep is on a current version.

    python -m gtm.tools.go_live_catchup            # what would change, changing nothing
    python -m gtm.tools.go_live_catchup --apply    # change it
"""
from __future__ import annotations

import argparse
import asyncio

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.outreach import catchup, delivery
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


def _print(report: catchup.Report, apply: bool) -> None:
    print(f"{'Changed' if apply else 'Would change, nothing changed'}: {len(report.changes)}")
    print("\nRep, status: before -> after")
    for rep in sorted({key[0] for key in (*report.before, *report.after)}):
        print(f"  {rep}")
        for state in delivery.STATES:
            was, now = report.before[(rep, state)], report.after[(rep, state)]
            if was or now:
                print(f"    {state:13} {was:4} -> {now:4}")
    print("\nWhat changes")
    for one in report.changes:
        print(f"  {one.rep} | {one.person} | {one.channel} | {one.before} -> {one.after} | {one.why} | {one.ref}")
    if report.left:
        print("\nLeft for the rep")
        for one in report.left:
            print(f"  {one.rep} | {one.person} | {one.channel} | {one.before} | {one.why} | {one.ref}")


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        report = await catchup.run(session, apply=apply, now=utc_now_naive())
        if apply:
            await session.commit()
        else:
            await session.rollback()
    _print(report, apply)
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
