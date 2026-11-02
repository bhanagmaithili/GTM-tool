"""Recordings marked held before anyone checked who spoke. Shows which it would change unless told to apply.

    python -m gtm.tools.recheck_recordings            # what would change, changing nothing
    python -m gtm.tools.recheck_recordings --apply    # mark them no-shows
"""
from __future__ import annotations

import argparse
import asyncio

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.meetings import attendance
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        lines = await attendance.recheck_recordings(session, apply=apply, now=utc_now_naive())
        if apply:
            await session.commit()
    print(f"{'Marked as no-shows' if apply else 'Would mark as no-shows, nothing changed'}: {len(lines)}")
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
