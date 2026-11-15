"""Give every account a motion by one rule (R24 part A). Shows what it would do unless told to apply: a spreadsheet, nothing written.

The rule, per company and workspace, first hit wins:
  1. the latest approved, non-test sourcing row's motion (a sales row for Sales, a partner row for Partnerships), if valid for the workspace
  2. companies.motion (Sales only: the Sales motion already there)
  3. companies.icp_motion, only if valid for the workspace (Sales M1, M2, M4; Partnerships M3, M5)
  4. company_workspace.motion (Partnerships only: the partner row's own)
  5. unset, and listed
Valid for Sales: M1, M2, M4. Valid for Partnerships: M3, M5. Sales is worked out for every company that isn't partner-only, Partnerships for every company with a partner row.

The sheet has: a summary (counts per motion and per rule), every account with the motion it would get and the rule, the conflicts (rules that
disagree on a valid motion, and a value the account already has that the rule would change), and the unset list. Writes nothing to the database.

--apply writes what the rule says through accounts/motion.set_motion as a machine's value (history says "Backfill"), never over a value a person set,
and never a company already at that motion. It refuses to run without --i-have-rakeshs-word: only on his typed word, through the Data session.

    python -m gtm.tools.backfill_account_motion --out /data/account-motion-dry-run.xlsx
    python -m gtm.tools.backfill_account_motion --out FILE.xlsx --apply --i-have-rakeshs-word
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from dataclasses import dataclass, field

from openpyxl import Workbook
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SALES, PARTNER = "sales", "partner"
VALID: dict[str, tuple[str, ...]] = {SALES: ("M1", "M2", "M4"), PARTNER: ("M3", "M5")}
APPROVED = ("approved", "backlog", "assigned", "snoozed")
RULES = ("sourcing_row", "companies_motion", "icp_motion", "partner_row", "unset")


@dataclass
class Facts:
    """What one company says about its motion in one workspace."""

    company_id: str
    name: str
    domain: str
    workspace: str
    sourcing_row: str | None = None
    companies_motion: str | None = None
    icp_motion: str | None = None
    partner_row: str | None = None
    current: str | None = None  # what the workspace shows today
    set_by_person: bool = False


@dataclass
class Decision:
    facts: Facts
    motion: str | None
    rule: str
    conflicts: list[str] = field(default_factory=list)


def decide(facts: Facts) -> Decision:
    """The rule: the first valid answer wins. Later answers that name a different valid motion are the conflicts."""
    valid = VALID[facts.workspace]
    answers = [
        ("sourcing_row", facts.sourcing_row),
        ("companies_motion", facts.companies_motion if facts.workspace == SALES else None),
        ("icp_motion", facts.icp_motion),
        ("partner_row", facts.partner_row if facts.workspace == PARTNER else None),
    ]
    given = [(rule, value) for rule, value in answers if value in valid]
    if not given:
        return Decision(facts, None, "unset")
    rule, motion = given[0]
    conflicts = [f"{other} says {value}" for other, value in given[1:] if value != motion]
    if facts.current and facts.current != motion:
        conflicts.append(f"{'a person set' if facts.set_by_person else 'it has'} {facts.current} today")
    return Decision(facts, motion, rule, conflicts)


_SALES = text(f"""
SELECT c.id::text, c.name, c.domain, c.motion, c.icp_motion, c.motion_set_by_id IS NOT NULL AS person,
       (SELECT s.motion FROM sourcing_accounts s WHERE s.company_id = c.id AND s.section = 'sales' AND NOT s.is_test AND s.status IN {APPROVED}
         ORDER BY s.updated_at DESC LIMIT 1) AS sourcing_motion
FROM companies c
WHERE c.deleted_at IS NULL AND c.merged_into_id IS NULL
""")
_PARTNER = text(f"""
SELECT c.id::text, c.name, c.domain, c.icp_motion, w.motion,
       (SELECT s.motion FROM sourcing_accounts s WHERE s.company_id = c.id AND s.section = 'partner' AND NOT s.is_test AND s.status IN {APPROVED}
         ORDER BY s.updated_at DESC LIMIT 1) AS sourcing_motion,
       (SELECT h.changed_by_id IS NOT NULL AND h.to_motion = w.motion FROM account_motion_history h
         WHERE h.company_id = c.id AND h.workspace = 'partner' ORDER BY h.changed_at DESC LIMIT 1) AS person
FROM companies c JOIN company_workspace w ON w.company_id = c.id AND w.workspace = 'partner'
WHERE c.deleted_at IS NULL AND c.merged_into_id IS NULL
""")


async def gather(session: AsyncSession) -> list[Facts]:
    from gtm.modules.accounts.partner_only import partner_only_ids

    found: list[Facts] = []
    partner_only = {str(i) for i in await session.scalars(partner_only_ids())}  # Partnerships' alone: they get no Sales motion
    for company_id, name, domain, motion, icp, person, sourcing in (await session.execute(_SALES)).all():
        if company_id in partner_only:
            continue
        found.append(Facts(company_id, name, domain, SALES, sourcing_row=sourcing, companies_motion=motion, icp_motion=icp, current=motion or None, set_by_person=bool(person)))
    for company_id, name, domain, icp, row_motion, sourcing, person in (await session.execute(_PARTNER)).all():
        found.append(Facts(company_id, name, domain, PARTNER, sourcing_row=sourcing, icp_motion=icp, partner_row=row_motion, current=row_motion or None, set_by_person=bool(person)))
    return found


def summarize(decisions: list[Decision]) -> dict[str, Counter]:
    counts: dict[str, Counter] = {"motion": Counter(), "rule": Counter(), "workspace_motion": Counter()}
    for d in decisions:
        counts["motion"][d.motion or "(unset)"] += 1
        counts["rule"][d.rule] += 1
        counts["workspace_motion"][(d.facts.workspace, d.motion or "(unset)")] += 1
    return counts


def write_sheet(decisions: list[Decision], path: str) -> None:
    book = Workbook()
    summary = book.active
    summary.title = "Summary"
    counts = summarize(decisions)
    summary.append(["Accounts by workspace and motion (what the rule would give them)"])
    summary.append(["Workspace", "Motion", "Accounts"])
    for (workspace, motion), count in sorted(counts["workspace_motion"].items()):
        summary.append([workspace, motion, count])
    summary.append([])
    summary.append(["Rule that decided", "Accounts"])
    for rule in RULES:
        summary.append([rule, counts["rule"].get(rule, 0)])
    summary.append([])
    summary.append(["Would change a value the account has today", sum(1 for d in decisions if d.motion and d.facts.current and d.facts.current != d.motion)])
    summary.append(["Conflicts", sum(1 for d in decisions if d.conflicts)])
    summary.append(["Unset (listed)", counts["rule"].get("unset", 0)])
    head = ["Account", "Domain", "Workspace", "Today", "Motion it gets", "Rule", "Sourcing row", "companies.motion", "icp_motion", "Partner row", "Conflicts"]
    for title, picked in (("All accounts", decisions), ("Conflicts", [d for d in decisions if d.conflicts]), ("Unset", [d for d in decisions if d.rule == "unset"])):
        sheet = book.create_sheet(title)
        sheet.append(head)
        for d in picked:
            f = d.facts
            sheet.append([f.name, f.domain, f.workspace, f.current, d.motion, d.rule, f.sourcing_row, f.companies_motion, f.icp_motion, f.partner_row, "; ".join(d.conflicts)])
    book.save(path)


async def apply(session: AsyncSession, decisions: list[Decision]) -> Counter:
    from gtm.modules.accounts import motion as account_motion
    from gtm.modules.accounts.models import AccountRecord
    from gtm.platform.types import utc_now_naive

    done: Counter = Counter()
    now = utc_now_naive()
    for d in decisions:
        if not d.motion or d.facts.current == d.motion:
            continue
        company = await session.get(AccountRecord, d.facts.company_id)
        if company is None:
            continue
        result = await account_motion.set_motion(session, company, d.facts.workspace, d.motion, None, f"Backfill: {d.rule}", machine=True, now=now)
        done[result.outcome] += 1
    await session.commit()
    return done


async def main(args: argparse.Namespace) -> None:
    import gtm.app  # noqa: F401  so every table is known
    from gtm.platform.db import get_engine, get_session_factory

    async with get_session_factory()() as session:
        decisions = [decide(facts) for facts in await gather(session)]
        write_sheet(decisions, args.out)
        print(f"{len(decisions)} account lines; the sheet is {args.out}")
        for rule in RULES:
            print(f"  {rule}: {sum(1 for d in decisions if d.rule == rule)}")
        if args.apply:
            print("Applied:", dict(await apply(session, decisions)))
        else:
            await session.rollback()
            print("Dry run: nothing written.")
    await get_engine().dispose()


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="Where the Excel sheet goes.")
    parser.add_argument("--apply", action="store_true", help="Write what the rule says. Only on Rakesh's word.")
    parser.add_argument("--i-have-rakeshs-word", action="store_true", help="Required with --apply: his typed word, through the Data session.")
    args = parser.parse_args(argv)
    if args.apply and not args.i_have_rakeshs_word:
        parser.error("--apply is refused without --i-have-rakeshs-word: it writes every account's motion, and only Rakesh's typed word allows that.")
    return args


if __name__ == "__main__":
    asyncio.run(main(parse(sys.argv[1:])))
