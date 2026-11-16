"""Load the marketing plan into the Control panel (CP1). Shows what it would do unless told to apply; --apply is a production write, held for Rakesh's word.

    python -m gtm.tools.control_panel_seed            # dry run: counts and the owners kept as notes
    python -m gtm.tools.control_panel_seed --apply
"""
from __future__ import annotations

import argparse
import asyncio
import json

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.marketing_plan import seed, seed_sources
from gtm.platform.db import get_engine, get_session_factory


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        print(json.dumps(await seed.apply(session, dry_run=not apply), indent=1))
        print(json.dumps(await seed_sources.apply(session, dry_run=not apply), indent=1))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
