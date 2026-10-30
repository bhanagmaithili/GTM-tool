"""Move deals in the Backlog stage to Account Backlog, then retire the stage. Shows what it would do unless told to apply.

    python -m gtm.tools.migrate_backlog_deals                 # what would happen, changing nothing
    python -m gtm.tools.migrate_backlog_deals --apply         # do it
    python -m gtm.tools.migrate_backlog_deals --motion M2     # the queue they belong to (default M1)
"""
from __future__ import annotations

import argparse
import asyncio

from gtm.modules.sourcing import backlog_migration
from gtm.modules.sourcing.vocabulary import MOTIONS
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def main(motion: str, apply: bool) -> None:
    async with get_session_factory()() as session:
        plan = await backlog_migration.run(session, motion=motion, apply=apply, now=utc_now_naive())
    print("Applied:" if apply else "Dry run, nothing changed:")
    print("\n".join(plan.lines()))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--motion", choices=MOTIONS, default="M1")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.motion, arguments.apply))
