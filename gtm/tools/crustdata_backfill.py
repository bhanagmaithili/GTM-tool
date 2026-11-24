"""Crustdata backfill (Rakesh's $3,000 of credits, expiring about 22 Dec 2026). Three subcommands; each shows the plan and changes nothing unless told to apply.

    python -m gtm.tools.crustdata_backfill accounts      [--plan-csv F.csv] [--xlsx F.xlsx]        # account research + intent signals, one company call each, tiers A1..A5
    python -m gtm.tools.crustdata_backfill prospects     [--plan-csv F.csv] [--xlsx F.xlsx]        # missing email, LinkedIn, phone, tiers P1, P2, P3, P4, T, P6
    python -m gtm.tools.crustdata_backfill third-source  [--plan-csv F.csv]                        # the people Apollo answered 'none' for in the last 30 days (T on its own)
    python -m gtm.tools.crustdata_backfill find          [--plan-csv F.csv] [--with-phone]         # track F: find people for accounts with 3 or fewer prospects, up to 5, create them as prospects
    python -m gtm.tools.crustdata_backfill run-all       [--plan-csv F.csv]                        # tracks A, P and F in the three phases (gtm/tools/crustdata_runall.py), one ceiling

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
from gtm.integrations.crustdata import CrustdataClient
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive
from gtm.tools import crustdata_apply as apply
from gtm.tools import crustdata_find as find
from gtm.tools import crustdata_runall as runall
from gtm.tools import crustdata_tiers as tiers
from gtm.tools.crustdata_limits import Buckets, Ledger

RESERVE = 0.05  # run-all keeps 5% of the starting balance unspent
SUBCOMMANDS = ("accounts", "prospects", "third-source", "find", "run-all")


REJECTED: dict[str, int] = {}  # how many the last plan left out because they are malformed (a domain that isn't a hostname; a LinkedIn address that isn't a profile address, or no address and no name): never sent


async def account_plans(force: bool) -> tuple[dict[str, list[Any]], dict[str, int], dict[str, list[Any]]]:
    """Track A's plan, what it skipped, and track F's plan: one read of the accounts."""
    async with get_session_factory()() as session:
        facts = await tiers.account_facts(session)
    now = utc_now_naive()
    REJECTED["A"] = REJECTED["F"] = len(tiers.rejected_accounts(facts))
    planned = tiers.plan_accounts(facts, now, force=force)
    skipped = {name: sum(1 for f in facts if tiers.account_tier(f) == name) - len(planned[name]) for name in tiers.ACCOUNT_RUN_ORDER}
    return planned, skipped, tiers.plan_find(facts, now, force=force)


async def account_plan(force: bool) -> tuple[dict[str, list[Any]], dict[str, int]]:
    planned, skipped, _ = await account_plans(force)
    return planned, skipped


async def people_plan(force: bool, third_only: bool, with_email: bool = True) -> tuple[dict[str, list[Any]], dict[str, int]]:
    async with get_session_factory()() as session:
        facts = await tiers.person_facts(session, utc_now_naive())
    REJECTED["P"] = len(tiers.rejected_people(facts))
    if third_only:
        return {"T": tiers.third_source_people(facts, force=force, with_email=with_email)}, {"T": 0}
    return tiers.plan_people(facts, force=force, with_email=with_email)


TRACK_OF = {"accounts": "A", "prospects": "P", "third-source": "P", "find": "F"}


def print_plan(kind: str, planned: dict[str, list[Any]], skipped: dict[str, int], cost: Any, track: str | None = None) -> list[dict[str, Any]]:
    rows = tiers.summary_rows(planned, cost)
    track = track or TRACK_OF.get(kind, "")
    for row in rows:
        row["track"], row["phase"] = track, 2 if track == "F" else runall.phase_of(track, row["tier"])
    print(f"Crustdata {kind} plan, {utc_now_naive():%Y-%m-%d %H:%M} UTC (nothing is changed)")
    print(f"{'phase':<7}{'tier':<6}{'to ask':>8}{'skipped (asked < 30 days)':>28}{'most credits':>16}")
    for row in rows:
        print(f"{row['phase']:<7}{row['tier']:<6}{row['count']:>8}{skipped.get(row['tier'], 0):>28}{row['credits_worst_case']:>16}")
    print(f"{'total':<13}{sum(r['count'] for r in rows):>8}{sum(skipped.values()):>28}{round(sum(r['credits_worst_case'] for r in rows), 2):>16}")
    if track in REJECTED:
        what = "malformed LinkedIn address, or no address and no name" if track == "P" else "malformed domain"
        print(f"Rejected locally ({what}), never sent: {REJECTED[track]}")
    return rows


def csv_rows(track: str, planned: dict[str, list[Any]], with_email: bool = True) -> list[list[Any]]:
    out = []
    for name, rows in planned.items():
        phase = 2 if track == "F" else runall.phase_of(track, name)
        for row in rows:
            if track == "P":
                f, wanted = row
                out.append([phase, track, name, f.id, f.name, "+".join(sorted(wanted)), round(tiers.person_cost(f, wanted), 2), "partner" if f.partner else "sales", ""])
            else:
                asks, cost = ("company", tiers.account_cost()) if track == "A" else (f"find {tiers.find_slots(row)} people", tiers.find_cost(row, with_email))
                out.append([phase, track, name, row.id, row.domain, asks, cost, "partner" if row.partner else "sales", row.motion or ""])
    return out


def write_csv(path: str, plans: dict[str, dict[str, list[Any]]], with_email: bool = True) -> None:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["phase", "track", "tier", "id", "name_or_domain", "asks", "worst_case_credits", "workspace", "motion"])
        for track, planned in plans.items():
            out.writerows(csv_rows(track, planned, with_email))


def write_xlsx(path: str, rows: list[dict[str, Any]]) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Summary"
    sheet.append(["phase", "track", "tier", "count", "credits_worst_case"])
    for row in rows:
        sheet.append([row["phase"], row["track"], row["tier"], row["count"], row["credits_worst_case"]])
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
    if args.command == "run-all":
        runall.parse_phases(args.phases)
    elif not args.tier:
        raise SystemExit("Refused: --apply needs --tier (for example --tier A1,A2).")
    if args.ceiling <= 0 and args.command != "run-all":
        raise SystemExit("Refused: --apply needs a positive --ceiling (credits).")  # run-all's ceiling defaults to the live balance minus 5%; a number given is an upper limit on it


async def shared_client(make: Any = CrustdataClient) -> tuple[CrustdataClient, Buckets]:
    """One client for every track: per-endpoint buckets from the account's own limits, adapting to the rate-limit headers."""
    async with get_session_factory()() as session:
        from gtm.modules.enrichment import crustdata_fill

        key = await crustdata_fill.saved_key(session)
    if not key:
        raise SystemExit("No Crustdata API key is saved: enter it on Settings > Integrations first.")
    try:
        buckets = Buckets.from_endpoints((await make(key).account_endpoints()).data)
    except Exception:  # noqa: BLE001 - without the account's limits the buckets run at a slow default
        buckets = Buckets()
    return make(key, throttle=buckets.acquire, observe=buckets.observe), buckets


async def run_all_apply(args: argparse.Namespace, plans: dict[str, dict[str, list[Any]]], make: Any = CrustdataClient) -> int:
    client, _ = await shared_client(make)
    ledger = Ledger(0.0)
    state: dict[str, float] = {}

    async def refresh(phase: int) -> None:
        """The ceiling for the phases still to run: what was spent, plus the live balance minus a reserve of 5% of the balance the run started with."""
        balance = await apply._balance(client)
        if balance is None:
            ledger.halt("the live balance could not be read, so no credit ceiling can be set")
            return
        state.setdefault("reserve", round(balance * RESERVE, 2))
        ledger.ceiling = runall.next_ceiling(ledger.spent, balance, state["reserve"], args.ceiling)

    directory = args.journal_dir or f"/data/crustdata-journals/run-all-{utc_now_naive():%Y%m%d-%H%M}"
    print(f"Journals: {directory}")
    common = dict(size=args.batch, ceiling=0.0, started_by=args.started_by, ledger=ledger, client=client)

    async def runner(phase: int, track: str, order: list[str], path: str) -> int:
        if track == "A":
            return await apply.apply_accounts(plans["A"], order, path=path, first_batch=args.first_batch, **common)
        if track == "F":
            return await find.apply_find(plans["F"], order, path=path, with_email=args.with_email, **common)
        code = 0
        for tier in order:
            code, _ = await apply.apply_people(plans["P"][tier], tier, path=path, force=args.force, pause=0.0, **common)  # the buckets pace the searches
            if code or ledger.halted:
                break
        return code

    return await runall.run_all(runner, runall.parse_phases(args.phases), journal_dir=directory, ledger=ledger, go_on_after_stop=args.go_on_after_stop, before_phase=refresh)


async def live_balance(make: Any = CrustdataClient) -> float | None:
    """Two free calls: this account's prices (set for the plan) and its credit balance. None when no key is saved or it can't be read."""
    from gtm.modules.enrichment import crustdata_fill

    async with get_session_factory()() as session:
        key = await crustdata_fill.saved_key(session)
    if not key:
        print("No Crustdata API key is saved, so the plan uses the default prices and no balance.")
        return None
    client = make(key)
    try:
        tiers.set_prices((await client.account_endpoints()).data)
        credits = ((await client.balance()).data or {}).get("account", {}).get("credits")
    except Exception as error:  # noqa: BLE001 - a dry run still prints its plan
        print(f"Could not read the account ({type(error).__name__}): default prices, no balance.")
        return None
    return float(credits) if isinstance(credits, int | float) else None


def ceiling_flags(rows: list[dict[str, Any]], balance: float) -> list[str]:
    """The plan in run order against what run-all may spend (the balance minus 5%): the running total per tier, and the first tier that would cross it."""
    limit = round(balance * (1 - RESERVE), 2)
    lines, total, crossed = [f"Against the ceiling of {limit:g} (balance {balance:g} minus 5%), in run order:"], 0.0, False
    for row in sorted(rows, key=lambda r: (r["phase"], r["track"], r["tier"])):
        total += row["credits_worst_case"]
        flag = ""
        if total > limit and not crossed:
            crossed, flag = True, "   <- THE CEILING IS CROSSED HERE: this tier and everything after it will not fully run"
        lines.append(f"  phase {row['phase']} {row['track']} {row['tier']:<3} {row['credits_worst_case']:>9g}   running total {round(total, 2):>9g}{flag}")
    return lines


async def run(args: argparse.Namespace) -> int:
    args.batch = max(1, min(args.batch, 25))  # Crustdata takes 25 at most in one request
    balance = args.balance if args.balance is not None else (await live_balance() if args.live_balance else None)
    cmd, plans, skipped, summary = args.command, {}, {}, []
    if cmd in ("accounts", "find", "run-all"):
        plans["A"], skipped["A"], plans["F"] = await account_plans(args.force)
    if cmd in ("prospects", "third-source", "run-all"):
        plans["P"], skipped["P"] = await people_plan(args.force, cmd == "third-source", args.with_email)
    costs = {"A": lambda _row: tiers.account_cost(), "P": lambda row: tiers.person_cost(*row), "F": lambda row: tiers.find_cost(row, args.with_email)}
    for track in [t for t in ("A", "P", "F") if t in plans]:
        if cmd != "run-all" and track != TRACK_OF[cmd]:
            continue
        label = {"A": "accounts", "P": "prospects", "F": "find"}[track]
        summary += print_plan(label if cmd != "run-all" else f"{label} (run-all)", plans[track], skipped.get(track, {}), costs[track], track)
    if balance is not None:
        print("\n".join(ceiling_flags(summary, balance)))
    if args.plan_csv:
        write_csv(args.plan_csv, {t: p for t, p in plans.items() if cmd == "run-all" or t == TRACK_OF[cmd]}, args.with_email)
    if getattr(args, "xlsx", None):
        write_xlsx(args.xlsx, summary)
    if not args.apply:
        return 0
    refuse_unless_ready(args)
    if cmd == "run-all":
        return await run_all_apply(args, plans)
    track = TRACK_OF[cmd]
    order = chosen_tiers(args.tier, ("T",) if cmd == "third-source" else tiers.PROSPECT_RUN_ORDER if track == "P" else tiers.ACCOUNT_RUN_ORDER)
    path = args.journal or f"/data/crustdata-journals/{cmd}-{utc_now_naive():%Y%m%d-%H%M}.jsonl"
    print(f"Journal: {path}")
    ledger = Ledger(args.ceiling)
    common = dict(size=args.batch, ceiling=args.ceiling, started_by=args.started_by, path=path, ledger=ledger)
    if track == "A":
        return await apply.apply_accounts(plans["A"], order, first_batch=args.first_batch, **common)
    if track == "F":
        return await find.apply_find(plans["F"], order, with_email=args.with_email, **common)
    code = 0
    for tier in order:
        code, _ = await apply.apply_people(plans["P"][tier], tier, force=args.force, pause=args.pause, **common)
        if code or ledger.halted:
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
        p.add_argument("--tier", default="", help="Named tiers to run, comma separated (always run in the tool's order); run-all takes --phases instead")
        p.add_argument("--ceiling", type=float, default=0.0, help="Credits this run may add up to across every track, as estimated (worst case of the next batch included)")
        p.add_argument("--batch", type=int, default=25)
        p.add_argument("--journal", default=None)
        p.add_argument("--plan-csv", default=None)
        p.add_argument("--force", action="store_true", help="Ask again people and accounts asked of Crustdata inside the last 30 days")
        p.add_argument("--pause", type=float, default=2.0, help="Seconds between people who need a name search (single tracks; run-all is paced by the per-endpoint buckets)")
        p.add_argument("--xlsx", default=None)
        p.add_argument("--live-balance", action="store_true", dest="live_balance", help="Dry run: read the live balance and this account's prices (two free calls) so the plan shows credits at the real prices and flags the tier that would cross the ceiling")
        p.add_argument("--balance", type=float, default=None, help="Dry run: the balance to plan against, instead of reading it")
        p.add_argument("--no-email", action="store_false", dest="with_email", help="Prospects and find: do not ask for business emails (person enrich's contact field, +1 credit a person); on by default")
        if name in ("accounts", "run-all"):
            p.add_argument("--first-batch", type=int, default=5, dest="first_batch", help="Accounts in the run's very first batch (the real cost per account is seen before the rest goes; a batch over 5 credits an account stops the run)")
        if name == "run-all":
            p.add_argument("--phases", default="", help="Named phases to run, in order, for example 1,2,3 (never 'all')")
            p.add_argument("--journal-dir", default=None)
            p.add_argument("--go-on-after-stop", action="store_true", dest="go_on_after_stop", help="Start the next phase even though a track of the last one stopped on a failure threshold")
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    code = asyncio.run(run(args))
    asyncio.run(get_engine().dispose())
    return code


if __name__ == "__main__":
    sys.exit(main())
