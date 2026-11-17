"""Exclude companies from Sales and reject the people already ready at them: DRY RUN unless ``--apply`` (a production write: Data, on Rakesh's typed word only).

    python -m gtm.tools.exclude_companies --add rocketlane.com:competitor --add salesforce.com:partner_led [--reason "..."] [--apply]

For each entry it prints one line (domain, code, in the CRM or not, people it would reject) and, with ``--out file.csv``, one row per person. Rejected people get their own
reason ("Excluded company: <code>") and NO suppression date; it is not Not a fit. An entry already excluded is only checked for people still open. Removing an entry on the
Settings card puts back exactly the people this rejected. Deals, history and Partnerships are never touched.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import sys
import uuid

from sqlalchemy import func, select

from gtm.modules.accounts import excluded
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing.names import root_domain
import gtm.app  # noqa: F401  so every table is known
from gtm.platform.db import get_session_factory
from gtm.platform.types import utc_now_naive


async def run(entries: list[str], reason: str | None, apply: bool, out: str | None) -> int:
    now, rows_out, total = utc_now_naive(), [], 0
    async with get_session_factory()() as session:
        for entry in entries:
            domain, _, code = entry.partition(":")
            host = root_domain(domain)
            if not host or code not in excluded.CODES:
                print(f"SKIP {entry}: use domain:code with code in {', '.join(excluded.CODES)}")
                continue
            row = await session.scalar(select(excluded.ExcludedRecord).where(excluded.live(), func.lower(excluded.ExcludedRecord.domain) == host))
            existing = row is not None
            if row is None:
                account = await session.scalar(select(AccountRecord).where(AccountRecord.deleted_at.is_(None), func.lower(AccountRecord.domain) == host).limit(1))
                row = excluded.ExcludedRecord(id=uuid.uuid4(), domain=host, company_id=account.id if account else None, name=account.name if account else host, code=code, reason=reason, rejected=[], created_at=now)
            found = await excluded.people(session, row)
            print(f"{'EXISTS' if existing else 'ADD'} {host} [{code}] {'in the CRM as ' + row.name if row.company_id else 'not in the CRM'}: {len(found)} people would be rejected")
            rows_out += [(host, code, row.name, str(p.id), p.name if hasattr(p, 'name') else '', p.title or '', p.prospect_status or '') for p in found]
            total += len(found)
            if apply:
                if not existing:
                    session.add(row)
                    await session.flush()
                await excluded.reject_people(session, row, now)
        if apply:
            await session.commit()
        else:
            await session.rollback()
    if out:
        with open(out, "w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["domain", "code", "company", "prospect_id", "name", "title", "status_now"])
            writer.writerows(rows_out)
    print(f"{'APPLIED' if apply else 'DRY RUN (nothing written)'}: {total} people")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--add", action="append", default=[], metavar="DOMAIN:CODE")
    parser.add_argument("--reason")
    parser.add_argument("--out")
    parser.add_argument("--apply", action="store_true", help="write (held for Rakesh's typed word)")
    args = parser.parse_args()
    if not args.add:
        parser.error("give at least one --add domain:code")
    return asyncio.run(run(args.add, args.reason, args.apply, args.out))


if __name__ == "__main__":
    sys.exit(main())
