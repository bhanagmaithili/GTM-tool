"""Load the live blog articles (A3-4) as marketing assets, kind article, each with its tracked link. A DRY RUN unless told to apply.

The CSV needs a url column; title, published date, author and topic/keyword are optional and header variants are accepted (see gtm.modules.marketing_assets.articles_import.ALIASES).
An article whose address (normalised: lower case, no www, no query, no fragment, no trailing slash) already belongs to an asset is SKIPPED, never changed or deleted. Bad rows are reported
and refused, not guessed; a repeat of an address inside the file is refused as a duplicate. Nothing is sent.

    python -m gtm.tools.marketing_articles_import --csv FILE --report OUT.csv                                   # the dry run (read only, rolled back)
    python -m gtm.tools.marketing_articles_import --csv FILE --apply --confirm-production-write --as EMAIL --journal J.jsonl --report OUT.csv
        # writes: Data session only, after Rakesh's typed word. Journal: one JSON line per asset made (undo = delete those ids).
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from sqlalchemy import select, text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.marketing_assets import articles_import as ai
from gtm.platform.auth import Actor
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.tools.apply_partner_import import Journal


async def run(args: argparse.Namespace) -> None:
    parsed = ai.parse(Path(args.csv).read_bytes())
    if parsed.problems:
        raise SystemExit("; ".join(parsed.problems))
    async with get_session_factory()() as session:
        if not args.apply:
            await session.execute(text("SET TRANSACTION READ ONLY"))
        lines = await ai.build_plan(session, parsed.rows)
        print("plan:", ai.counts(lines))
        if args.apply:
            user = await session.scalar(select(UserRecord).where(UserRecord.email.ilike(args.as_email), UserRecord.is_active.is_(True)))
            if user is None:
                raise SystemExit(f"--as {args.as_email}: not an active user")
            journal = Journal(Path(args.journal) if args.journal else None)
            print("applied:", await ai.apply(session, Actor(user_id=user.id, email=user.email, name=user.name, role=user.role), lines, journal))
        else:
            await session.rollback()
            print("dry run: nothing written")
        if args.report:
            with open(args.report, "w", newline="", encoding="utf-8") as handle:
                ai.write_report(lines, handle)
    await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--report", help="write the per-row report CSV here")
    parser.add_argument("--apply", action="store_true", help="create the assets (a production write: only on Rakesh's typed word)")
    parser.add_argument("--confirm-production-write", action="store_true", help="required with --apply")
    parser.add_argument("--as", dest="as_email", default="", help="with --apply: the active marketing or admin user the assets are created by")
    parser.add_argument("--journal", help="with --apply: file the created asset ids are logged to")
    args = parser.parse_args()
    if args.apply and not (args.confirm_production_write and args.as_email):
        parser.error("--apply needs --confirm-production-write and --as EMAIL")
    if not args.apply and (args.confirm_production_write or args.journal):
        parser.error("--confirm-production-write and --journal only go with --apply")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
