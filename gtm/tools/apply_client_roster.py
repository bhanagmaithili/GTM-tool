"""Client roster (D37-2): fill each client's permission record from a CSV. DRY RUN BY DEFAULT; Data applies it only on Rakesh's word.

    python -m gtm.tools.apply_client_roster ROSTER.csv --by EMAIL --keeper NAME --out REPORT.csv                                  # dry run: reads the CRM, writes the report, changes nothing
    python -m gtm.tools.apply_client_roster ROSTER.csv --by EMAIL --keeper NAME --out REPORT.csv --apply --confirm-sha <sha>      # write it, with a journal

CSV columns: client (account name or domain), permission status (named / anonymised / none / unknown), display name, sign-off link, signed-off date, account owner, notes
(optional: agreed by, kind). Only EMPTY fields of the matching permission record are filled; no account is created; a value a person set is never overwritten. Naming is
never written (it lives on Approved facts): a roster that disagrees with them is reported as a conflict and the row is left out. Clients with no owner, or two, are
flagged in the report, not guessed. --apply needs the sha the dry run printed for this same file. Nothing is sent.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
from pathlib import Path

from sqlalchemy import func, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.advocacy import roster_import as service
from gtm.platform.audit import bind_actor
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

COLUMNS = ["line", "client", "account", "action", "reason", "new_status", "fields_filled", "kept_existing", "naming_check", "owners_found", "owner_flag"]


def write_report(report: service.Report, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for o in report.outcomes:
            writer.writerow([o.line, o.client, o.account or "", o.action, o.reason or "", o.new_status or "", ", ".join(o.fills), ", ".join(o.kept), o.naming_check, "; ".join(o.owners_found), o.owner_flag])


async def run(path: Path, by: str, keeper: str, out: Path | None, apply: bool, confirm_sha: str | None, journal_path: Path | None, factory=None) -> service.Report:
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    factory = factory or get_session_factory()
    async with factory() as session:
        user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == by.lower()))
        if user is None:
            raise SystemExit(f"Nobody has the email {by}.")
        report = await service.check(session, data, keeper)
        await session.rollback()
    if out:
        write_report(report, out)
    print(f"Dry run of {path.name} (sha {sha}; keeper asked for: {keeper}): create {report.count('create')}, fill {report.count('fill')}, left as is {report.count('skip_exists')}, refused {report.count('refuse')}; keeper {report.keeper}")
    flagged = [o for o in report.outcomes if o.owner_flag]
    print(f"  owner flags: {len(flagged)} " + "; ".join(f"{o.client}: {o.owner_flag}" for o in flagged))
    if not apply:
        print("Nothing changed (no --apply).")
        return report
    if confirm_sha != sha:
        raise SystemExit("Refused: --apply needs --confirm-sha with the sha of this exact file (printed above by the dry run).")
    journal = journal_path.open("a", encoding="utf-8") if journal_path else None

    def note(kind: str, table: str, row_id, **extra) -> None:
        if journal:
            journal.write(json.dumps({"kind": kind, "table": table, "id": str(row_id), "at": utc_now_naive().isoformat(), **extra}, default=str) + "\n")
            journal.flush()

    async with factory() as session:
        await bind_actor(session, user.id)
        done = await service.apply(session, user.id, data, confirm_sha, keeper, journal=note)
    if out:
        write_report(done, out)
    print(f"Applied: created {done.count('create')}, filled {done.count('fill')}, refused {done.count('refuse')}.")
    return done


async def _cli(*a) -> None:
    await run(*a)
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("roster", type=Path)
    parser.add_argument("--by", required=True, help="Email of the user the run is recorded as.")
    parser.add_argument("--keeper", required=True, help="Name (or the start of the name) of the one active user who keeps the permission records.")
    parser.add_argument("--out", type=Path, help="The report (CSV).")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-sha", help="The sha of this file, printed by the dry run: the explicit confirmation --apply needs.")
    parser.add_argument("--journal", type=Path, help="Default: client-roster-journal-<time>.jsonl beside the file.")
    args = parser.parse_args()
    asyncio.run(_cli(args.roster, args.by, args.keeper, args.out, args.apply, args.confirm_sha, (args.journal or args.roster.with_name(f"client-roster-journal-{utc_now_naive():%Y%m%d-%H%M%S}.jsonl")) if args.apply else None))
