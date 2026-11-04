"""Deal documents (spec 53.2): the one-off 12-month backfill of email attachments, and the 180-day offload. Both only count
unless told to apply; the first real run of each waits for Rakesh's word.

    python -m gtm.tools.deal_documents backfill             # read Gmail and count, change nothing
    python -m gtm.tools.deal_documents backfill --apply     # file the attachments on their deals
    python -m gtm.tools.deal_documents offload              # count stored email attachments past 180 days
    python -m gtm.tools.deal_documents offload --apply      # take their stored copies out (they open from Gmail)
"""
from __future__ import annotations

import argparse
import asyncio
import json

import gtm.app  # noqa: F401  so every table is known
from app.services import deal_documents_gmail
from gtm.modules.deals import documents
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def main(command: str, apply: bool, months: int) -> dict:
    now = utc_now_naive()
    async with get_session_factory()() as session:
        if command == "backfill":
            result: dict = dict(await deal_documents_gmail.backfill(session, now, apply=apply, months=months))
        else:
            count = await documents.offload(session, now, apply=apply)
            result = {"files": count.files, "bytes": count.bytes}
        if apply:
            await session.commit()
        else:
            await session.rollback()
    await get_engine().dispose()
    return {"command": command, "applied": apply, **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["backfill", "offload"])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--months", type=int, default=deal_documents_gmail.BACKFILL_MONTHS)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(main(args.command, args.apply, args.months)), indent=2))
