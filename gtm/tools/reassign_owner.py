"""Move one rep's sales accounts to others (Rakesh, 4 Nov: Shahruk's, as he works on Partnerships now). Shows what it would do
unless told to apply; nothing moves without Rakesh reviewing the dry run, and --apply waits for his word in Deploy's session.

With --map, only the accounts in the map change, row by row (columns: account, slot, to_user, action):
- move: the account's AE and/or SDR (slot ae, sdr or both) go from --from to to_user. Slot marketing_ae or marketing_sdr
  moves a shared account's marketing owner instead, with its marketing prospects (their deals stay: a deal's owners are
  the sales ones). Its prospects follow (the account's
  owners are always theirs), and its deals owned by --from in that slot go too, as a deal's owner is the account's. Closed
  Won, Closed Lost and Churned deals never move.
- round_robin: the AE goes from --from to whichever of --to has the fewest accounts, at the time of the run.
- deal_only: the account stays as it is; only --from's deals there (not Won, Lost or Churned) go to to_user.
- to_partnerships: the account goes to the Partnerships workspace with --from as its partner AE (as the verdict tool's Keep/M3
  did): its sales AE and SDR are cleared, and its deals go with it, owner unchanged, each stage mapped to a partner stage.
An account is found by its name, ignoring case and spaces at either end. When several match, the one spelled exactly as the
map has it is taken, or the row's optional account_id column picks it. No match, or several with none spelled exactly, stops
the run (naming every such row). So does a row whose account isn't --from's.

Without --map, every sales account where --from is the AE or SDR goes round-robin to --to, except partner accounts and any
with a deal at --keep-deal-stage-from or later (Closed Won and Churned included). Not to be run until Rakesh says.

New owners are told "A new account has been assigned to you", on --apply only.

    python -m gtm.tools.reassign_owner --from "Shahruk" --to "Pravalika,Bhavya,Sandeep" --map gtm/tools/maps/shahruk_2026-11-04.csv
    python -m gtm.tools.reassign_owner ... --apply
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, or_, select, text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts import handover, nudge
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.stages import DEFAULT_STAGES
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

ACTIONS = ("move", "round_robin", "deal_only", "to_partnerships")
SLOTS = ("ae", "sdr", "both", "marketing_ae", "marketing_sdr")
MARKETING_SLOTS = ("marketing_ae", "marketing_sdr")
_ACCOUNT_SLOT = {"ae": "assigned_to_id", "sdr": "sdr_id", "marketing_ae": "marketing_ae_id", "marketing_sdr": "marketing_sdr_id"}
# A shared account's marketing pair, and its marketing prospects with them (the marketing mirror of "the account's owners are always theirs").
_MARKETING_ACCOUNT = {
    "marketing_ae": text("UPDATE companies SET marketing_ae_id = :who, marketing_ae_name = :name, marketing_ae_email = :email, updated_at = :now WHERE id = :company"),
    "marketing_sdr": text("UPDATE companies SET marketing_sdr_id = :who, marketing_sdr_name = :name, marketing_sdr_email = :email, updated_at = :now WHERE id = :company"),
}
_MARKETING_PEOPLE = {
    "marketing_ae": text("UPDATE contacts SET assigned_to_id = :who, assigned_rep_email = :email, updated_at = :now WHERE company_id = :company AND lead_origin = 'marketing' AND assigned_to_id IS DISTINCT FROM :who"),
    "marketing_sdr": text("UPDATE contacts SET sdr_id = :who, sdr_name = :name, sdr_assigned_at = :now, updated_at = :now WHERE company_id = :company AND lead_origin = 'marketing' AND sdr_id IS DISTINCT FROM :who"),
}
NEVER_MOVE = ("closed_won", "closed_lost", "churned")
KEEPS = ("closed_won", "churned")  # an account with one of these is never moved unless the map names it
STAGE_LABEL = {stage["id"]: stage["label"].title() for stage in DEFAULT_STAGES}
STAGE_ORDER = [stage["id"] for stage in DEFAULT_STAGES]
# Partner stages have no sales ones: a moved deal's stage becomes the nearest partner one.
TO_PARTNER_STAGE = {"cold": "p_dormant", "nurture": "p_dormant", "on_hold": "p_on_hold", "not_a_fit": "p_not_a_fit", "closed_lost": "p_lost", "reprospect": "p_identified"}
ASSIGNED_TITLE = "A new account has been assigned to you"


class Stop(Exception):
    """Something in the map or the CRM doesn't match: nothing is changed."""


@dataclass
class Row:
    account: str
    slot: str
    to_user: str
    action: str
    account_id: str = ""  # optional: pins the row to one account when several share its name


@dataclass
class Plan:
    lines: list[str] = field(default_factory=list)
    totals: Counter = field(default_factory=Counter)  # (rep, slot)
    work: list[tuple] = field(default_factory=list)


def read_map(path: Path) -> list[Row]:
    with path.open(newline="") as handle:
        known = set(Row.__dataclass_fields__)
        rows = [Row(**{key: (value or "").strip() for key, value in line.items() if key in known}) for line in csv.DictReader(handle)]
    for row in rows:
        if row.action not in ACTIONS or (row.action in ("move", "round_robin") and row.slot not in SLOTS) or (row.action == "round_robin" and row.slot in MARKETING_SLOTS):
            raise Stop(f"{row.account}: action must be one of {', '.join(ACTIONS)} and slot one of {', '.join(SLOTS)}.")
    return rows


async def person(session, label: str) -> UserRecord:
    found = (await session.scalars(select(UserRecord).where(or_(func.lower(UserRecord.name) == label.lower(), func.lower(UserRecord.email) == label.lower())))).all()
    if not found:
        found = (await session.scalars(select(UserRecord).where(func.lower(UserRecord.name).startswith(label.lower() + " "), UserRecord.is_active.is_(True)))).all()
    if len(found) != 1:
        raise Stop(f"{label!r} names {len(found)} people in the CRM: use their full name or email.")
    if not found[0].is_active:
        raise Stop(f"{found[0].name} has left the CRM, so can't be given accounts.")
    return found[0]


async def account_named(session, name: str, account_id: str = "") -> AccountRecord:
    """The one live account with this name, ignoring case and spaces at either end ("Zywave" is "zywave" in the CRM). When
    several match, the one spelled exactly as the map has it ("Vertex", not Descartes' "vertex"), or the row's account_id."""
    found = (await session.scalars(select(AccountRecord).where(func.lower(func.trim(AccountRecord.name)) == name.strip().lower(), AccountRecord.deleted_at.is_(None)))).all()
    if account_id:
        found = [account for account in found if str(account.id) == account_id]
    elif len(found) > 1:
        exact = [account for account in found if (account.name or "").strip() == name.strip()]
        if len(exact) == 1:
            return exact[0]
        raise Stop(f"{name!r} matches {len(found)} accounts ({', '.join(f'{a.name!r} {a.id}' for a in found)}), and no one of them is spelled exactly so. Give the row an account_id.")
    if len(found) != 1:
        raise Stop(f"{name!r}{f' with id {account_id}' if account_id else ''} matches {len(found)} accounts. Fix the map: the name must match exactly one.")
    return found[0]


async def _names_all_match(session, rows: list[Row]) -> None:
    """Every row's account before anything else, so one run names all the rows that don't fit, not just the first."""
    problems = []
    for row in rows:
        try:
            await account_named(session, row.account, row.account_id)
        except Stop as stop:
            problems.append(str(stop))
    if problems:
        raise Stop(f"{len(problems)} map rows don't match one account: " + " | ".join(problems))


async def _deals(session, company_id: uuid.UUID, *, owner: uuid.UUID | None = None, slot: str = "ae") -> list[DealRecord]:
    query = select(DealRecord).where(DealRecord.company_id == company_id, DealRecord.deleted_at.is_(None), DealRecord.workspace == workspace.SALES, DealRecord.stage.not_in(NEVER_MOVE))
    if owner is not None:
        query = query.where((DealRecord.sdr_id if slot == "sdr" else DealRecord.assigned_to_id) == owner)
    return list((await session.scalars(query.order_by(DealRecord.name))).all())


async def _prospects(session, company_id: uuid.UUID, *, marketing: bool = False) -> int:
    query = select(func.count()).select_from(ProspectRecord).where(ProspectRecord.company_id == company_id)
    return await session.scalar(query.where(ProspectRecord.lead_origin == "marketing") if marketing else query) or 0


def _label(slot: str) -> str:
    return slot.replace("marketing_", "marketing ").upper()


def _deal_words(deals: list[DealRecord]) -> str:
    return "; ".join(f"{deal.name} ({STAGE_LABEL.get(deal.stage, deal.stage)}{f', ${deal.value:,.0f}' if deal.value else ''})" for deal in deals) or "none"


async def _load(session, people: list[UserRecord]) -> Counter:
    rows = await session.execute(select(AccountRecord.assigned_to_id, func.count()).where(AccountRecord.assigned_to_id.in_([p.id for p in people]), AccountRecord.deleted_at.is_(None)).group_by(AccountRecord.assigned_to_id))
    return Counter(dict(rows.tuples().all()))


def _least(load: Counter, people: list[UserRecord]) -> UserRecord:
    chosen = min(people, key=lambda p: (load[p.id], p.name.lower()))
    load[chosen.id] += 1
    return chosen


async def plan_map(session, rows: list[Row], source: UserRecord, pool: list[UserRecord]) -> Plan:
    plan = Plan()
    await _names_all_match(session, rows)
    load = await _load(session, pool) if pool else Counter()
    for row in sorted(rows, key=lambda item: (item.action == "round_robin", item.account.lower())):
        account = await account_named(session, row.account, row.account_id)
        if row.action == "round_robin" and not pool:
            raise Stop("round_robin rows need --to.")
        target = _least(load, pool) if row.action == "round_robin" else await person(session, row.to_user) if row.action != "to_partnerships" else source
        slots = ("ae", "sdr") if row.slot == "both" else ("ae",) if row.action == "round_robin" else (row.slot,)
        if row.action in ("move", "round_robin"):
            for slot in slots:
                if getattr(account, _ACCOUNT_SLOT[slot]) != source.id:
                    raise Stop(f"{account.name}: its {_label(slot)} isn't {source.name}, so the map row doesn't fit it.")
            marketing = slots[0] in MARKETING_SLOTS
            # A deal's owners are the sales AE and SDR, so a marketing slot moves no deal.
            deals = [] if marketing else [deal for slot in slots for deal in await _deals(session, account.id, owner=source.id, slot=slot)]
            who = "marketing prospects follow" if marketing else "prospects follow"
            plan.lines.append(f"  {account.name} | {row.action} | {'/'.join(_label(s) for s in slots)}: {source.name} -> {target.name} | {await _prospects(session, account.id, marketing=marketing)} {who} | deals moving: {_deal_words(deals)}")
            for slot in slots:
                plan.totals[(target.name, _label(slot))] += 1
            plan.work.append(("move", account.id, target.id, slots))
        elif row.action == "deal_only":
            deals = await _deals(session, account.id, owner=source.id)
            if not deals:
                raise Stop(f"{account.name}: {source.name} owns no open deal there to move.")
            plan.lines.append(f"  {account.name} | deal_only | account unchanged | deals moving to {target.name}: {_deal_words(deals)}")
            plan.work.append(("deal_only", account.id, target.id, ("ae",)))
        else:
            deals = await _deals(session, account.id)
            unmapped = [deal.name for deal in deals if deal.stage not in TO_PARTNER_STAGE]
            if unmapped:
                raise Stop(f"{account.name}: no partner stage for deals {', '.join(unmapped)}; it needs deciding before it moves.")
            names = dict((await session.execute(select(UserRecord.id, UserRecord.name))).tuples().all())
            moved = "; ".join(f"{deal.name} ({STAGE_LABEL.get(deal.stage, deal.stage)} -> partner {TO_PARTNER_STAGE[deal.stage].removeprefix('p_').replace('_', ' ').title()}, owner {names.get(deal.assigned_to_id, 'nobody')} unchanged)" for deal in deals) or "none"
            plan.lines.append(f"  {account.name} | to_partnerships | partner AE {source.name} (motion M3) | sales AE {names.get(account.assigned_to_id, 'empty')} and SDR {names.get(account.sdr_id, 'empty')} cleared | deals to Partnerships: {moved}")
            plan.work.append(("to_partnerships", account.id, source.id, ()))
    return plan


async def plan_round_robin(session, source: UserRecord, pool: list[UserRecord], keep_from: str) -> Plan:
    keep_from = {label.lower(): stage for stage, label in STAGE_LABEL.items()}.get(keep_from.lower(), keep_from)
    if keep_from not in STAGE_ORDER:
        raise Stop(f"{keep_from!r} isn't a sales stage.")
    kept_stages = {*STAGE_ORDER[STAGE_ORDER.index(keep_from):STAGE_ORDER.index("closed_won") + 1], *KEEPS}
    partner = select(CompanyWorkspaceRecord.company_id).where(CompanyWorkspaceRecord.workspace == workspace.PARTNER)
    accounts = (await session.scalars(select(AccountRecord).where(or_(AccountRecord.assigned_to_id == source.id, AccountRecord.sdr_id == source.id), AccountRecord.deleted_at.is_(None), AccountRecord.id.not_in(partner)).order_by(AccountRecord.name))).all()
    plan, load = Plan(), await _load(session, pool)
    for account in accounts:
        stages = set((await session.scalars(select(DealRecord.stage).where(DealRecord.company_id == account.id, DealRecord.deleted_at.is_(None)))).all())
        if stages & kept_stages:
            plan.lines.append(f"  {account.name} | kept: a deal at {', '.join(sorted(STAGE_LABEL.get(s, s) for s in stages & kept_stages))}")
            continue
        target = _least(load, pool)
        slots = tuple(slot for slot, who in (("ae", account.assigned_to_id), ("sdr", account.sdr_id)) if who == source.id)
        plan.lines.append(f"  {account.name} | round_robin | {'/'.join(s.upper() for s in slots)} -> {target.name} | {await _prospects(session, account.id)} prospects follow")
        for slot in slots:
            plan.totals[(target.name, slot.upper())] += 1
        plan.work.append(("move", account.id, target.id, slots))
    return plan


async def apply(session, plan: Plan, source: UserRecord, now: datetime) -> None:
    for action, company_id, target_id, slots in plan.work:
        account = await session.get(AccountRecord, company_id)
        target = await session.get(UserRecord, target_id)
        name = account.name
        if action == "to_partnerships":
            exists = await session.scalar(select(CompanyWorkspaceRecord.id).where(CompanyWorkspaceRecord.company_id == company_id, CompanyWorkspaceRecord.workspace == workspace.PARTNER))
            if exists is None:
                session.add(CompanyWorkspaceRecord(id=uuid.uuid4(), company_id=company_id, workspace=workspace.PARTNER, ae_id=source.id, motion="M3", source="rakesh_reassign_4nov", partner_types=[], platforms=[], created_at=now, updated_at=now))
            for deal in await _deals(session, company_id):
                deal.workspace, deal.stage, deal.updated_at = workspace.PARTNER, TO_PARTNER_STAGE[deal.stage], now
            account.assigned_to_id, account.sdr_id, account.updated_at = None, None, now
            continue
        for deal in [deal for slot in slots if slot not in MARKETING_SLOTS for deal in await _deals(session, company_id, owner=source.id, slot=slot)]:
            if "sdr" in slots and deal.sdr_id == source.id:
                deal.sdr_id = target.id
            if ("ae" in slots or action == "deal_only") and deal.assigned_to_id == source.id:
                deal.assigned_to_id = target.id
            deal.updated_at = now
        for slot in (slot for slot in slots if slot in MARKETING_SLOTS):
            values = {"company": company_id, "who": target.id, "name": target.name, "email": target.email, "now": now}
            await session.execute(_MARKETING_ACCOUNT[slot], values)
            await session.execute(_MARKETING_PEOPLE[slot], values)
        if action == "move" and ("ae" in slots or "sdr" in slots):
            await handover.hand_over(session, account, now, ae=target if "ae" in slots else None, sdr=target if "sdr" in slots else None)
        if action == "move":
            await nudge.send(session, target.id, company_id, ASSIGNED_TITLE, f"{name} is yours now: it was {source.name}'s.", now, dedupe="reassigned")
    await session.commit()


async def run(session, *, source: str, to: list[str], map_path: Path | None, keep_from: str = "qualified_lead", apply_it: bool = False) -> list[str]:
    who = await person(session, source)
    pool = [await person(session, name) for name in to]
    plan = await plan_map(session, read_map(map_path), who, pool) if map_path else await plan_round_robin(session, who, pool, keep_from)
    out = [f"Reassign {who.name}'s accounts ({'applied' if apply_it else 'dry run, nothing changed'}): {len(plan.work)} accounts"]
    out += plan.lines
    if plan.totals:
        out.append("  Totals: " + ", ".join(f"{rep} {slot} {count}" for (rep, slot), count in sorted(plan.totals.items())))
    if apply_it:
        await apply(session, plan, who, utc_now_naive())
    return out


async def main(args: argparse.Namespace) -> None:
    async with get_session_factory()() as session:
        try:
            out = await run(session, source=args.source, to=[name.strip() for name in (args.to or "").split(",") if name.strip()], map_path=args.map, keep_from=args.keep_deal_stage_from, apply_it=args.apply)
        except Stop as stop:
            raise SystemExit(f"Stopped, nothing changed: {stop}") from None
        if not args.apply:
            await session.rollback()
    print("\n".join(out))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="source", required=True, help="The rep whose accounts move: full name or email.")
    parser.add_argument("--to", help="Comma-separated reps for round_robin: full names or emails.")
    parser.add_argument("--map", type=Path, help="The CSV of rows: account, slot, to_user, action.")
    parser.add_argument("--keep-deal-stage-from", default="qualified_lead", help='Without --map: keep accounts with a deal at this stage or later ("Qualified lead").')
    parser.add_argument("--apply", action="store_true", help="Change them. Only on Rakesh's word.")
    asyncio.run(main(parser.parse_args()))
