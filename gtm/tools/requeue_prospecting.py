"""Queue one single-account 'new' prospecting run for each account in a list whose first request failed and was never asked again (11 Nov: 37 accounts, 60 runs ended no_result).

An account is asked once (prospect_requested_at is set at the first request), so nothing retries these. Dry run by default: for each account, what would be queued, whether
phones would be left out (skip_phone_lookup: MoltSets tokens at or below the floor, the same availability every run is built with), and the worst case (Exa searches, and Apollo credits per account both typical, from what
the last 30 days of runs really spent, and worst, a full target of people at an email and a phone each; Apollo fills only after the identity check). Nothing is changed.

    python -m gtm.tools.requeue_prospecting LIST [--sheet NAME] [--plan-csv FILE]                                   # the dry run
    python -m gtm.tools.requeue_prospecting LIST --apply --started-by EMAIL [--journal FILE] [--in-flight 4]        # on Rakesh's typed word only

LIST: a txt of company ids, a csv or an .xlsx sheet (--sheet, default "Main list") with a company_id or account_id column.
An account that has people already, was deleted, is not a fit or has a run going is skipped, and one whose migration plan row failed is left to Retry on Settings > Migration.
--apply keeps at most --in-flight runs going, waits while MoltSets' hourly record limit is used up, and stops, saying why, after 3 failed runs in a row.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import providers, spend
from gtm.modules.migration import guards
from gtm.modules.migration.models import MigrationAccountPlanRecord
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive
from gtm.tools.enrich_list_files import _xlsx_rows

EXA_PER_ACCOUNT = 15
POLL, WAIT_LIMIT, FAILURES_IN_A_ROW = 30, timedelta(hours=3), 3
FAILED = ("failed", "failed_to_start", "no_result")


@dataclass
class Row:
    company_id: uuid.UUID
    name: str = ""
    people: int = 0
    verdict: str = "queue"
    skip_phone_lookup: bool = False


def read_ids(path: str, sheet: str = "Main list") -> list[uuid.UUID]:
    if path.lower().endswith(".xlsx"):
        rows: list[Any] = [row.get("company_id") or row.get("account_id") or "" for row in _xlsx_rows(path, sheet)]
    elif path.lower().endswith(".csv"):
        with open(path, newline="") as handle:
            rows = [row.get("company_id") or row.get("account_id") or "" for row in csv.DictReader(handle)]
    else:
        with open(path) as handle:
            rows = [line.strip() for line in handle if line.strip() and not line.startswith("#")]
    seen: dict[uuid.UUID, None] = {}
    for value in rows:
        try:
            seen[uuid.UUID(str(value).strip())] = None
        except ValueError:
            continue
    return list(seen)


async def plan(session: Any, ids: list[uuid.UUID], now: datetime) -> list[Row]:
    """What each account would get. Reads only."""
    phones_off = not (await providers.availability(session, now))["phone"]
    out = []
    for company_id in ids:
        company = await session.get(AccountRecord, company_id)
        row = Row(company_id, company.name if company else "", skip_phone_lookup=phones_off)
        out.append(row)
        if company is None or company.deleted_at is not None:
            row.verdict = "skip: not found or deleted"
            continue
        row.people = int(await session.scalar(select(func.count()).select_from(ProspectRecord).where(ProspectRecord.company_id == company_id)) or 0)
        found = await session.get(MigrationAccountPlanRecord, company_id)
        if found is not None and found.status == "failed":
            row.verdict = "skip: its migration plan row failed: use Retry on Settings > Migration"
        elif row.people:
            row.verdict = f"skip: already has {row.people} people"
        elif await queueing._active(session, company_id, "new", None):
            row.verdict = "skip: a run is already going"
    return out


def summary(rows: list[Row], typical: int, worst: int) -> list[str]:
    queue = [row for row in rows if row.verdict == "queue"]
    skipped: dict[str, int] = {}
    for row in rows:
        if row.verdict != "queue":
            skipped[row.verdict] = skipped.get(row.verdict, 0) + 1
    return [
        f"{len(rows)} accounts in the list: {len(queue)} would each get one single-account 'new' run, {len(rows) - len(queue)} skipped" + (" (" + "; ".join(f"{count} {why}" for why, count in sorted(skipped.items())) + ")" if skipped else "") + ".",
        f"Phones: {'left out of every run (skip_phone_lookup true: MoltSets tokens at or below the floor), Apollo fills them after for Director and above' if queue and queue[0].skip_phone_lookup else 'asked of MoltSets while its tokens are above the floor'}.",
        f"Exa: up to {len(queue) * EXA_PER_ACCOUNT} searches ({EXA_PER_ACCOUNT} an account).",
        f"Apollo is paid per contact (1 an email, 5 a phone for Director and above), so per account: typical {typical} credits (the last 30 days' real spend per account), worst {worst} (a full target of people, each email and phone). For these {len(queue)}: typical about {len(queue) * typical}, worst {len(queue) * worst}.",
    ]


def write_plan(rows: list[Row], path: str, typical: int, worst: int) -> None:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["company_id", "name", "people_now", "verdict", "skip_phone_lookup", "worst_case_exa", "typical_apollo_credits", "worst_case_apollo_credits"])
        for row in rows:
            queued = row.verdict == "queue"
            out.writerow([row.company_id, row.name, row.people, row.verdict, int(row.skip_phone_lookup), EXA_PER_ACCOUNT if queued else 0, typical if queued else 0, worst if queued else 0])


def _journal(path: str | None, entry: dict[str, Any]) -> None:
    line = json.dumps({"at": utc_now_naive().isoformat() + "Z", **entry}, default=str)
    print(line)
    if path:
        with open(path, "a") as handle:
            handle.write(line + "\n")


async def apply(path: str, sheet: str, *, started_by: str, journal: str | None, in_flight: int) -> int:
    async with get_session_factory()() as session:
        user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == started_by.lower()))
        if user is None:
            raise SystemExit(f"No user with the email {started_by}.")
        slot = await queueing.usable_slot(session, "new")
        if slot is None:
            raise SystemExit("The prospecting slot isn't ready (switched off or no webhook).")
        todo = [row for row in await plan(session, read_ids(path, sheet), utc_now_naive()) if row.verdict == "queue"]
    _journal(journal, {"event": "start", "list": path, "to_queue": len(todo), "in_flight": in_flight, "by": started_by})
    mine: list[uuid.UUID] = []
    ended: set[uuid.UUID] = set()
    failures = 0
    waited = utc_now_naive()
    while todo or len(ended) < len(mine):
        async with get_session_factory()() as session:
            states = {run.id: run.status for run in (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.id.in_(mine)))).all()} if mine else {}
            for run_id, status in states.items():
                if status not in ACTIVE_RUN_STATES and run_id not in ended:
                    ended.add(run_id)
                    failures = failures + 1 if status in FAILED else 0
                    _journal(journal, {"event": "ended", "run": str(run_id), "status": status})
            if failures >= FAILURES_IN_A_ROW:
                _journal(journal, {"event": "stopped", "why": f"{failures} runs in a row did not succeed"})
                return 1
            settings = await providers.load_settings(session)
            used = await guards.records_since(session, utc_now_naive() - timedelta(hours=1))
            room = used < settings.records_per_hour
            if todo and room and len(mine) - len(ended) < in_flight:
                row = todo.pop(0)
                run = await queueing.queue_run(session, slot, row.company_id, "new", utc_now_naive(), started_by=user.id)
                await session.commit()
                if run is None:
                    _journal(journal, {"event": "not queued", "company": str(row.company_id), "name": row.name, "why": "a run is going, or the account is gated or not a fit"})
                else:
                    mine.append(run.id)
                    _journal(journal, {"event": "queued", "company": str(row.company_id), "name": row.name, "run": str(run.id), "skip_phone_lookup": row.skip_phone_lookup})
                waited = utc_now_naive()
                continue
            if todo and not room and utc_now_naive() - waited > WAIT_LIMIT:
                _journal(journal, {"event": "stopped", "why": f"MoltSets' hourly limit ({used} of {settings.records_per_hour}) did not clear in 3 hours"})
                return 1
        await asyncio.sleep(POLL)
    _journal(journal, {"event": "finished", "queued": len(mine)})
    return 0


async def show(path: str, sheet: str, plan_csv: str | None) -> None:
    async with get_session_factory()() as session:
        now = utc_now_naive()
        rows = await plan(session, read_ids(path, sheet), now)
        typical, worst = await spend.per_account(session, now)
    print("\n".join(summary(rows, typical, worst)))
    if plan_csv:
        write_plan(rows, plan_csv, typical, worst)
        print(f"Per account: {plan_csv}")
    await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("list")
    parser.add_argument("--sheet", default="Main list")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--started-by", default="")
    parser.add_argument("--journal", default=None)
    parser.add_argument("--plan-csv", default=None)
    parser.add_argument("--in-flight", type=int, default=4)
    args = parser.parse_args()
    if args.apply:
        if not args.started_by:
            raise SystemExit("--apply needs --started-by EMAIL")

        async def go() -> int:
            code = await apply(args.list, args.sheet, started_by=args.started_by, journal=args.journal, in_flight=args.in_flight)
            await get_engine().dispose()
            return code

        raise SystemExit(asyncio.run(go()))
    asyncio.run(show(args.list, args.sheet, args.plan_csv))


if __name__ == "__main__":
    main()
