"""Crustdata backfill (Rakesh's $3,000 of credits, expiring about 22 Dec 2026). Three subcommands; each shows the plan and changes nothing unless told to apply.

    python -m gtm.tools.crustdata_backfill accounts      [--plan-csv F.csv] [--xlsx F.xlsx]        # account research + intent signals, one company call each, tiers A1..A5
    python -m gtm.tools.crustdata_backfill prospects     [--plan-csv F.csv] [--xlsx F.xlsx]        # missing email, LinkedIn, phone, tiers P1, P2, P3, P4, T, P6
    python -m gtm.tools.crustdata_backfill third-source  [--plan-csv F.csv]                        # the people Apollo answered 'none' for in the last 30 days (T on its own)

The plan lists, per tier, how many and the most they could cost in Crustdata credits (an account 2; a person: a name search 0.13 when there is no LinkedIn address, a business email 1, a phone 2, each only if found),
and how many are skipped because Crustdata was asked inside the last 30 days. The tiers and their order are in gtm/tools/crustdata_tiers.py.

    ... accounts --apply --started-by a@b.c --i-have-rakeshs-word --tier A1,A2 --ceiling 500 [--journal J.jsonl] [--batch 25] [--force]

--apply refuses to run without all of: --started-by (a user), --i-have-rakeshs-word, --tier (named tiers only, never "all"), a positive --ceiling, and a saved Crustdata key (Settings > Integrations).
It writes by the usual rules (blanks filled, a person's own edit never overwritten, an account's motion only when it has none, Sales only; intent signals as source crustdata, no alerts) and keeps a journal with the prior values:
run the same command with the same --journal to resume; ``python -m gtm.tools.undo_crustdata_backfill J.jsonl`` puts the values back. Partner accounts get their data but no Sales motion.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from typing import Any

import gtm.app  # noqa: F401  so every table is known
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive
from gtm.tools import crustdata_apply as apply
from gtm.tools import crustdata_tiers as tiers

SUBCOMMANDS = ("accounts", "prospects", "third-source")


async def account_plan(force: bool) -> tuple[dict[str, list[Any]], dict[str, int]]:
    async with get_session_factory()() as session:
        facts = await tiers.account_facts(session)
    now = utc_now_naive()
    planned = tiers.plan_accounts(facts, now, force=force)
    skipped = {name: sum(1 for f in facts if tiers.account_tier(f) == name) - len(planned[name]) for name in tiers.ACCOUNT_RUN_ORDER}
    return planned, skipped


async def people_plan(force: bool, third_only: bool) -> tuple[dict[str, list[Any]], dict[str, int]]:
    async with get_session_factory()() as session:
        facts = await tiers.person_facts(session, utc_now_naive())
    if third_only:
        return {"T": tiers.third_source_people(facts, force=force)}, {"T": 0}
    return tiers.plan_people(facts, force=force)


def print_plan(kind: str, planned: dict[str, list[Any]], skipped: dict[str, int], cost: Any) -> list[dict[str, Any]]:
    rows = tiers.summary_rows(planned, cost)
    print(f"Crustdata {kind} plan, {utc_now_naive():%Y-%m-%d %H:%M} UTC (nothing is changed)")
    print(f"{'tier':<6}{'to ask':>8}{'skipped (asked < 30 days)':>28}{'most credits':>16}")
    for row in rows:
        print(f"{row['tier']:<6}{row['count']:>8}{skipped.get(row['tier'], 0):>28}{row['credits_worst_case']:>16}")
    print(f"{'total':<6}{sum(r['count'] for r in rows):>8}{sum(skipped.values()):>28}{round(sum(r['credits_worst_case'] for r in rows), 2):>16}")
    return rows


def write_csv(path: str, kind: str, planned: dict[str, list[Any]]) -> None:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["tier", "id", "name_or_domain", "asks", "worst_case_credits", "workspace", "motion"])
        for name, rows in planned.items():
            for row in rows:
                if kind == "accounts":
                    out.writerow([name, row.id, row.domain, "company", tiers.ACCOUNT_PRICE, "partner" if row.partner else "sales", row.motion or ""])
                else:
                    f, wanted = row
                    out.writerow([name, f.id, f.name, "+".join(sorted(wanted)), round(tiers.person_cost(f, wanted), 2), "partner" if f.partner else "sales", ""])


def write_xlsx(path: str, rows: list[dict[str, Any]]) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Summary"
    sheet.append(["tier", "count", "credits_worst_case"])
    for row in rows:
        sheet.append([row["tier"], row["count"], row["credits_worst_case"]])
    book.save(path)


def chosen_tiers(raw: str, allowed: tuple[str, ...]) -> list[str]:
    names = [part.strip().upper() for part in raw.split(",") if part.strip()]
    if not names or any(name not in allowed for name in names):
        raise SystemExit(f"--tier needs named tiers from {', '.join(allowed)} (never 'all'); got {raw!r}.")
    return [name for name in allowed if name in names]  # always in the run order, whatever order was typed


def refuse_unless_ready(args: argparse.Namespace) -> None:
    if not args.i_have_rakeshs_word:
        raise SystemExit("Refused: --apply spends Crustdata credits and needs --i-have-rakeshs-word (only on his typed word).")
    if not args.started_by:
        raise SystemExit("Refused: --apply needs --started-by EMAIL.")
    if not args.tier:
        raise SystemExit("Refused: --apply needs --tier (for example --tier A1,A2).")
    if args.ceiling <= 0:
        raise SystemExit("Refused: --apply needs a positive --ceiling (credits).")


async def run(args: argparse.Namespace) -> int:
    args.batch = max(1, min(args.batch, 25))  # Crustdata takes 25 at most in one request
    kind = "accounts" if args.command == "accounts" else "prospects"
    if args.command == "accounts":
        planned, skipped = await account_plan(args.force)
        cost: Any = lambda _row: tiers.ACCOUNT_PRICE  # noqa: E731
        allowed = tiers.ACCOUNT_RUN_ORDER
    else:
        planned, skipped = await people_plan(args.force, args.command == "third-source")
        cost = lambda row: tiers.person_cost(*row)  # noqa: E731
        allowed = ("T",) if args.command == "third-source" else tiers.PROSPECT_RUN_ORDER
    summary = print_plan(kind, planned, skipped, cost)
    if args.plan_csv:
        write_csv(args.plan_csv, kind, planned)
    if getattr(args, "xlsx", None):
        write_xlsx(args.xlsx, summary)
    if not args.apply:
        return 0
    refuse_unless_ready(args)
    order = chosen_tiers(args.tier, allowed)
    path = args.journal or f"/data/crustdata-journals/{args.command}-{utc_now_naive():%Y%m%d-%H%M}.jsonl"
    print(f"Journal: {path}")
    if args.command == "accounts":
        return await apply.apply_accounts(planned, order, size=args.batch, ceiling=args.ceiling, started_by=args.started_by, path=path, technographics=args.technographics)
    spent, code = 0.0, 0
    for tier in order:
        code, used = await apply.apply_people(planned[tier], tier, size=args.batch, ceiling=args.ceiling, started_by=args.started_by, path=path, force=args.force, pause=args.pause, spent_before=spent)
        spent += used
        if code:
            break
    return code


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="command", required=True)
    for name in SUBCOMMANDS:
        p = sub.add_parser(name)
        p.add_argument("--apply", action="store_true")
        p.add_argument("--i-have-rakeshs-word", action="store_true", dest="i_have_rakeshs_word")
        p.add_argument("--started-by", default="")
        p.add_argument("--tier", default="", help="Named tiers to run, comma separated (always run in the tool's order)")
        p.add_argument("--ceiling", type=float, default=0.0, help="Credits this run may add up to, as estimated (worst case of the next batch included)")
        p.add_argument("--batch", type=int, default=25)
        p.add_argument("--journal", default=None)
        p.add_argument("--plan-csv", default=None)
        p.add_argument("--force", action="store_true", help="Ask again people and accounts asked of Crustdata inside the last 30 days")
        p.add_argument("--pause", type=float, default=2.0, help="Seconds between people who need a name search (the search endpoint's rate limit)")
        p.add_argument("--xlsx", default=None)
        if name == "accounts":
            p.add_argument("--technographics", action="store_true", help="Also ask for the tech stack (+2 credits an account)")
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    code = asyncio.run(run(args))
    asyncio.run(get_engine().dispose())
    return code


if __name__ == "__main__":
    sys.exit(main())
