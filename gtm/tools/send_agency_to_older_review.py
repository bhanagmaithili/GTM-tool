"""Put every live sales account Agency owns into Annie's "Older accounts to review" (Rakesh, 5 Nov: "All the agency accounts
should be sent to Annie's review"). Shows what it would do unless told to apply.

Each goes in as the older accounts already there do: its prospecting mode and what its people are missing, worked out as
eligibility does, and the note "Owned by Agency; assign an AE and SDR". Owners don't change: Annie approves it into the
Account Backlog and picks its AE and SDR there, or nudges, or drops it. One already in the queue is skipped, and so is one
whose plan has moved on (approved, queued, running, done or dropped), with why. Agency is a sales owner, so none of these
is a Partnerships-only account. The dry run only reads. --apply waits for Rakesh's own word in Deploy's session.

    python -m gtm.tools.send_agency_to_older_review            # the list, changing nothing
    python -m gtm.tools.send_agency_to_older_review --apply    # put them in Annie's queue
"""
from __future__ import annotations

import argparse
import asyncio

import gtm.app  # noqa: F401  so every table is known
from gtm.platform.db import get_engine, get_session_factory
from gtm.tools import send_to_older_review

NOTE = send_to_older_review.AGENCY_NOTE


async def run(session, *, apply: bool) -> list[str]:
    """The Agency case of send_to_older_review, which also takes a list and a no-owner rule."""
    return await send_to_older_review.run(session, apply=apply, rule="agency")


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        out = await run(session, apply=apply)
        if not apply:
            await session.rollback()
    print("\n".join(out))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Put them in Annie's queue. Only on Rakesh's word.")
    asyncio.run(main(parser.parse_args().apply))
