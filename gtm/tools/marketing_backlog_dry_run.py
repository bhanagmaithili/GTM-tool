"""READ-ONLY dry run for the marketing leads still waiting for a first touch (the "57 need a first touch" on the Marketing dashboard).

For every account in the dashboard cohort (gtm.modules.marketing.cohort.leads: lead_origin marketing, or shared with a marketing prospect; added in the last
--days) that has no first touch, one row per marketing prospect on it (one row for the account if it has none): who, which SDR, the channel, and the verdict
sequences.rules.checks gives for starting that person in a reviewed campaign as their SDR would (reviewed=True, automatic=False, actor and sender = the SDR),
with the exact reason and every blocker. Accounts with no SDR or AE are listed in their own section as "needs an SDR first" and get no verdict.

Nothing is written: the session runs in a READ ONLY transaction and is rolled back, and there is no --apply in this file.

    DATABASE_URL=postgresql+asyncpg://... python -m gtm.tools.marketing_backlog_dry_run --out /data/out/marketing_backlog [--days 30]

Writes OUT.csv and, when openpyxl is installed, OUT.xlsx (sheets: Summary, Assigned, Unassigned).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import select, text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.marketing import cohort
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord

UNASSIGNED = "UNASSIGNED"
NEEDS_SDR = "needs an SDR first"
OK, HELD, NO_PROSPECT = "ok", "held", "no prospect on the account"
COLUMNS = [
    "section", "account", "domain", "prospect", "title", "email", "linkedin", "lead_origin", "channel", "sdr_or_owner", "added_at", "first_touch",
    "verdict", "reason", "blockers", "also", "note",
]


@dataclass
class Person:
    id: uuid.UUID
    company_id: uuid.UUID
    name: str = ""
    title: str = ""
    email: str = ""
    linkedin: str = ""
    lead_origin: str = ""


@dataclass
class Row:
    section: str
    account: str
    domain: str
    prospect: str = ""
    title: str = ""
    email: str = ""
    linkedin: str = ""
    lead_origin: str = ""
    channel: str = ""
    sdr_or_owner: str = UNASSIGNED
    added_at: str = ""
    first_touch: str = "none"
    verdict: str = ""
    reason: str = ""
    blockers: str = ""
    also: str = ""
    note: str = ""
    sdr: str = field(default="", repr=False)

    def cells(self) -> list[str]:
        data = asdict(self)
        return [data[name] for name in COLUMNS]


def sender_of(lead: Any) -> uuid.UUID | None:
    """The person who would send: the lead's SDR, else its AE; None when nobody has it."""
    return lead.sdr_id or lead.owner_id


def untouched(leads: list[Any]) -> list[Any]:
    return [lead for lead in leads if lead.first_touch_at is None]


def build_rows(leads: list[Any], domains: dict[uuid.UUID, str], people: dict[uuid.UUID, list[Person]], verdicts: dict[uuid.UUID, Any],
               users: dict[uuid.UUID, str], label: Any = lambda value: value) -> list[Row]:
    """One row per marketing prospect of each untouched lead (one for the account if none). ``verdicts`` maps a prospect id to a rules.Check.
    Pure: no database. An unassigned lead's rows carry the verdict NEEDS_SDR whatever ``verdicts`` holds."""
    rows: list[Row] = []
    for lead in untouched(leads):
        sender = sender_of(lead)
        base = dict(
            account=lead.name, domain=domains.get(lead.id, ""), channel=label(lead.channel), added_at=lead.added_at.strftime("%Y-%m-%d %H:%M") if lead.added_at else "",
            sdr_or_owner=users.get(sender, str(sender)) if sender else UNASSIGNED, section="Assigned" if sender else "Unassigned",
        )  # fmt: skip
        found = people.get(lead.id) or []
        if not found:
            rows.append(Row(**base, verdict=NEEDS_SDR if not sender else NO_PROSPECT, reason="" if not sender else "No marketing prospect on this account yet.", sdr=str(sender or "")))
            continue
        for person in found:
            row = Row(**base, prospect=person.name, title=person.title, email=person.email, linkedin=person.linkedin, lead_origin=person.lead_origin or ("marketing" if not lead.shared else ""), sdr=str(sender or ""))
            if not sender:
                row.verdict = NEEDS_SDR
            elif (check := verdicts.get(person.id)) is None:
                row.verdict, row.reason = HELD, "No verdict was computed."
            else:
                row.verdict = OK if check.ok else HELD
                row.reason = check.reason or ""
                row.blockers = ", ".join(check.blockers)
                row.also = " | ".join(check.also)
                row.note = check.note or ""
            rows.append(row)
    return rows


def _reason_key(row: Row) -> str:
    if row.verdict == HELD:
        return f"held: {row.reason}"
    return row.verdict


def summarise(rows: list[Row]) -> dict[str, Any]:
    """Counts by verdict and reason, SDR and channel, plus the people and accounts behind them."""
    return {
        "accounts": len({(row.account, row.domain) for row in rows}),
        "rows": len(rows),
        "by_verdict": dict(Counter(row.verdict for row in rows)),
        "by_reason": dict(Counter(_reason_key(row) for row in rows if row.verdict != NEEDS_SDR)),
        "by_blocker": dict(Counter(key for row in rows for key in row.blockers.split(", ") if key)),
        "by_sdr": dict(Counter(row.sdr_or_owner for row in rows)),
        "by_channel": dict(Counter(row.channel or "Unspecified" for row in rows)),
    }


def summary_lines(summary: dict[str, Any]) -> list[tuple[str, str, int]]:
    out: list[tuple[str, str, int]] = [("Total", "accounts", summary["accounts"]), ("Total", "people rows", summary["rows"])]
    for group, key in (("Verdict", "by_verdict"), ("Reason", "by_reason"), ("Blocker", "by_blocker"), ("SDR / owner", "by_sdr"), ("Channel", "by_channel")):
        out += [(group, name, count) for name, count in sorted(summary[key].items(), key=lambda item: (-item[1], item[0]))]
    return out


def write_csv(rows: list[Row], path: str) -> None:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(COLUMNS)
        # The assigned section first, the unassigned after it.
        for row in sorted(rows, key=lambda r: (r.section != "Assigned", r.sdr_or_owner, r.account, r.prospect)):
            out.writerow(row.cells())


def write_xlsx(rows: list[Row], summary: dict[str, Any], path: str) -> bool:
    """Summary, Assigned and Unassigned sheets. False when openpyxl is not installed."""
    try:
        from openpyxl import Workbook
    except ImportError:
        return False
    book = Workbook()
    sheet = book.active
    sheet.title = "Summary"
    sheet.append(["Group", "Name", "Count"])
    for line in summary_lines(summary):
        sheet.append(list(line))
    for title in ("Assigned", "Unassigned"):
        sheet = book.create_sheet(title)
        sheet.append(COLUMNS)
        for row in sorted((r for r in rows if r.section == title), key=lambda r: (r.sdr_or_owner, r.account, r.prospect)):
            sheet.append(row.cells())
        sheet.freeze_panes = "A2"
    book.save(path)
    return True


async def collect(session: Any, days: int) -> list[Row]:
    """Reads only. The caller opens the session in a read-only transaction."""
    leads = untouched(await cohort.leads(session, days))
    if not leads:
        return []
    labels = await cohort.channel_labels(session)
    ids = [lead.id for lead in leads]
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(ids)))).all()}
    shared = {lead.id: lead.shared for lead in leads}
    people: dict[uuid.UUID, list[Person]] = {}
    for p in (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_(ids)).order_by(ProspectRecord.created_at))).all():
        # A marketing-only account's people are all the lead's; on a shared account only the marketing ones (as the dashboard counts touches).
        if shared.get(p.company_id) and p.lead_origin != "marketing":
            continue
        people.setdefault(p.company_id, []).append(Person(p.id, p.company_id, p.full_name if hasattr(p, "full_name") else f"{p.first_name} {p.last_name}".strip(),
                                                         p.title or "", p.email or "", p.linkedin_url or "", p.lead_origin or ""))  # fmt: skip
    user_ids = {sender_of(lead) for lead in leads} - {None}
    users = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(user_ids)))).all()) if user_ids else {}
    conf = await engine.settings(session)
    verdicts: dict[uuid.UUID, Any] = {}
    by_sender: dict[uuid.UUID, list[uuid.UUID]] = {}
    for lead in leads:
        if (sender := sender_of(lead)) is not None:
            by_sender.setdefault(sender, []).extend(p.id for p in people.get(lead.id, []))
    for sender, prospect_ids in by_sender.items():
        if not prospect_ids:
            continue
        for check in await rules.checks(session, actor_id=sender, is_admin=False, prospect_ids=prospect_ids, emails=True, settings=conf, reviewed=True,
                                        automatic=False, as_sender=sender):  # fmt: skip
            verdicts[check.prospect_id] = check
    return build_rows(leads, {i: a.domain or "" for i, a in accounts.items()}, people, verdicts, users, labels)


async def run(days: int) -> list[Row]:
    async with get_session_factory()() as session:
        # First statement of the transaction: any write now fails in Postgres. Nothing is committed; the session is rolled back.
        await session.execute(text("SET TRANSACTION READ ONLY"))
        try:
            return await collect(session, days)
        finally:
            await session.rollback()


def read_xlsx_accounts(path: str) -> list[str]:
    """The account names in the first sheet's "Account" column of Data's snapshot (read-only; the file is never changed)."""
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True)
    try:
        lines = book.worksheets[0].iter_rows(values_only=True)
        header = [str(cell or "").strip().lower() for cell in next(lines)]
        at = header.index("account")
        return [str(line[at]).strip() for line in lines if line and line[at]]
    finally:
        book.close()


def compare(rows: list[Row], expected: list[str]) -> dict[str, Any]:
    """Whether the accounts in ``rows`` are the same as ``expected`` (by name, case-insensitive: the snapshot has no ids)."""
    ours = {row.account.strip().lower(): row.account for row in rows}
    theirs = {name.strip().lower(): name for name in expected}
    return {
        "ours": len(ours), "expected": len(theirs), "matches": ours.keys() == theirs.keys(),
        "only_in_tool": sorted(ours[key] for key in ours.keys() - theirs.keys()), "only_in_xlsx": sorted(theirs[key] for key in theirs.keys() - ours.keys()),
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="path without extension: writes OUT.csv and OUT.xlsx")
    parser.add_argument("--days", type=int, default=30, help="accounts added in the last N days (0 = all time)")
    parser.add_argument("--compare-xlsx", help="Data's snapshot of the accounts needing a first touch (first sheet, Account column): report whether the cohort matches")
    args = parser.parse_args()

    async def go() -> list[Row]:
        try:
            return await run(args.days)
        finally:
            await get_engine().dispose()

    rows = asyncio.run(go())
    summary = summarise(rows)
    write_csv(rows, args.out + ".csv")
    wrote = write_xlsx(rows, summary, args.out + ".xlsx")
    print(f"{summary['accounts']} accounts, {summary['rows']} rows -> {args.out}.csv" + (f", {args.out}.xlsx" if wrote else " (openpyxl missing: CSV only)"))
    for group, name, count in summary_lines(summary):
        print(f"  {group}: {name}: {count}")
    if args.compare_xlsx:
        found = compare(rows, read_xlsx_accounts(args.compare_xlsx))
        print(f"Compared with {args.compare_xlsx}: tool {found['ours']} accounts, file {found['expected']}: " + ("MATCH" if found["matches"] else "DIFFERENT"))
        print(f"  only in the tool: {found['only_in_tool']}\n  only in the file: {found['only_in_xlsx']}")


if __name__ == "__main__":
    main()
