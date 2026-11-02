"""Set accounts aside by hand, by id. Shows what it would do unless told to apply.

    python -m gtm.tools.set_aside_accounts --by someone@beacon.li --do-not-target ID ID                    # what would happen, changing nothing
    python -m gtm.tools.set_aside_accounts --by someone@beacon.li --review-later ID ID --on 2027-02-01     # likewise
    add --apply to do it
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from datetime import date

from sqlalchemy import select

from gtm.modules.migration import set_aside
from gtm.platform.audit import bind_actor
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive


async def main(by: str, marked: list[uuid.UUID], later: list[uuid.UUID], on: date | None, apply: bool) -> None:
    now = utc_now_naive()
    async with get_session_factory()() as session:
        actor = await session.scalar(select(UserRecord.id).where(UserRecord.email == by))
        if actor is None:
            raise SystemExit(f"Nobody has the email {by}.")
        await bind_actor(session, actor)
        names = await set_aside.do_not_target(session, marked, now)
        done, skipped = await set_aside.review_later(session, actor, later, on, now) if later and on else ([], [])
        await (session.commit() if apply else session.rollback())
    print("Applied:" if apply else "Dry run, nothing changed:")
    print(f"Do not target: {', '.join(names) or 'none'}")
    print(f"Review later on {on}: {', '.join(done) or 'none'}")
    print(f"Skipped: {'; '.join(skipped) or 'none'}")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--by", required=True, help="Whose word it is, for the audit trail.")
    parser.add_argument("--do-not-target", nargs="*", type=uuid.UUID, default=[])
    parser.add_argument("--review-later", nargs="*", type=uuid.UUID, default=[])
    parser.add_argument("--on", type=date.fromisoformat, help="The review date, for --review-later.")
    parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args()
    if arguments.review_later and not arguments.on:
        parser.error("--review-later needs --on")
    asyncio.run(main(arguments.by, arguments.do_not_target, arguments.review_later, arguments.on, arguments.apply))
