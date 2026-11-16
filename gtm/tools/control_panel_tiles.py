"""Load the Control panel's Results tiles and lead-source "Counted by" rules. Shows what it would do unless told to apply; --apply is a production write, held for Rakesh's typed word.

    python -m gtm.tools.control_panel_tiles            # dry run: per tile and per rule what would be created, left alone, refused or is waiting
    python -m gtm.tools.control_panel_tiles --apply    # production write: only after Rakesh's word in the Data session

A tile that needs the CRM record kind is listed as waiting and not created. An unknown metric key refuses the whole apply before anything is written.
"""
from __future__ import annotations

import argparse
import asyncio
import json

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.marketing_plan import seed_tiles
from gtm.platform.db import get_engine, get_session_factory


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        print(json.dumps(await seed_tiles.apply(session, dry_run=not apply), indent=1))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
