"""Open manual LinkedIn tasks with no note. Shows what it would do unless told to apply. Applying starts the writer on each, so it spends Studio credits.

    python -m gtm.tools.draft_manual_linkedin            # what would change, changing nothing
    python -m gtm.tools.draft_manual_linkedin --apply    # write the notes
"""
from __future__ import annotations

import argparse
import asyncio

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.outreach import linkedin_backlog
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        done = await linkedin_backlog.convert(session, apply=apply, now=utc_now_naive())
        if apply:
            await session.commit()
    print(f"{'Changed' if apply else 'Would change, nothing changed'}: {sum(done.values())}")
    for (rep, what), count in sorted(done.items()):
        print(f"{count:5}  {rep}: {what}")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
