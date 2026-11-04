"""Apply Rakesh's verdict on the 3 Nov account list (sheet "Actions from your verdict"). Shows what it would do unless told to apply.

Each row is one account, found by its domain, and its Destination says what happens to it:

- Rep queue awaiting review (any motion; MYOB is Keep and M1, Rakesh 20:40): its listed prospects are restored, nothing else.
- Partnerships, account + prospects (Keep and M3): its listed prospects are restored, then the account moves to Partnerships:
  a partner row owned by Shahrukh, and its sales AE and SDR cleared so only Partnerships works it. Its waiting prospects
  are Shahrukh's to decide. An account with a live sales deal isn't moved, and is named.
- Partnerships, account research queue (Keep and M3 with no prospects): a Partner sourcing row waiting for review.
- Annie's account research queue: a Sales sourcing row waiting for review. Superlogica's CRM domain looks wrong and is flagged.
- Not a fit: spec 51's bulk Not a fit, reason "Rakesh verdict (3 Nov): Reject". An account with a live deal is skipped and named.
- ClearCo's row says to leave it alone (an existing deal), so it is.

A restore is the admin Restore (prospects/restore.py): back to waiting for review, decided by spec 51's rule, with a note.
Running it again changes nothing that's already done. With --apply each account is committed on its own.
Intent checks spend credits, so they start only with --intent as well as --apply, and only for SMI and Superlogica: the two
partner checks (Computacenter, Swish Data) are skipped (Rakesh, 4 Nov: "skip the two partner checks for now").

    python -m gtm.tools.apply_verdict_sheet --by rakesh@beacon.li                     # what it would do, changing nothing
    python -m gtm.tools.apply_verdict_sheet --by rakesh@beacon.li --apply             # do it, without intent checks
    python -m gtm.tools.apply_verdict_sheet --by rakesh@beacon.li --apply --intent    # and start SMI's and Superlogica's intent checks

    --skip-not-a-fit                 everything but the Reject rows' Not a fit (Rakesh, 5 Nov: Not a fit waits for the send-time
                                     hold); a later run without it does only the Not a fit, as the rest is already done
    --intent-only smigov.com,...     only these domains' intent checks (Superlogica waits until its CRM domain is fixed)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select, update

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.lifecycle import has_open_deal
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.intent import schedule
from gtm.modules.prospects import restore
from gtm.modules.prospects.deciders import WAITING
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import OPEN_STATUSES
from gtm.platform import workspace
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.errors import Conflict
from gtm.platform.identity import UserRecord, personal
from gtm.platform.types import utc_now_naive

SHEET = Path(__file__).with_name("verdict_sheet_3nov.json")
WHY = "Rakesh verdict (3 Nov)"
REJECT_REASON = f"{WHY}: Reject"
PARTNER_OWNER = "shahruk@beacon.li"
REP, MOVE, PARTNER_RESEARCH, ANNIE, NOT_A_FIT, LEAVE = "rep_queue", "partnerships", "partner_research", "annie_research", "not_a_fit", "leave_alone"
PARTNER_INTENT_SKIPPED = "partner intent skipped per Rakesh, 4 Nov"
# Said in the output, never changed: Claude's 20:30 entry.
FLAGS = {"arburgpincus.com": "Superlogica's domain in the CRM, arburgpincus.com, looks wrong (it reads like a PE firm). Left as it is; please check it."}


@dataclass(frozen=True)
class Row:
    number: str
    company: str
    domain: str
    kind: str
    destination: str
    ids: tuple[str, ...]
    intent: str


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)
    problems: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)


def kind_of(destination: str) -> str | None:
    said = destination.strip().lower()
    if said.startswith("partnerships: account research"):
        return PARTNER_RESEARCH
    if said.startswith("partnerships: account + prospects"):
        return MOVE
    if said.startswith("annie's account research"):
        return ANNIE
    if said == "not a fit":
        return NOT_A_FIT
    if said.startswith("not a not-a-fit"):
        return LEAVE
    if "rep queue awaiting review" in said:
        return REP
    return None


def read_sheet(path: Path) -> tuple[list[Row], list[str]]:
    """The account rows (a number in the first cell), and any whose Destination isn't one this tool knows."""
    rows, unknown = [], []
    for cells in json.loads(path.read_text())["values"]:
        cells = [*cells, *[""] * (10 - len(cells))]
        if not cells[0].strip().isdigit():
            continue
        kind = kind_of(cells[5])
        if kind is None:
            unknown.append(f"Row {cells[0]} {cells[1]}: no action for the destination {cells[5]!r}")
            continue
        rows.append(Row(cells[0], cells[1], cells[2].strip().lower(), kind, cells[5], tuple(cells[9].split()), cells[8].strip()))
    return rows, unknown


async def _account(session, domain: str) -> tuple[AccountRecord | None, str | None]:
    live = select(AccountRecord).where(AccountRecord.deleted_at.is_(None))
    found = list((await session.scalars(live.where(func.lower(AccountRecord.domain) == domain))).all())
    if not found and root_domain(domain) != domain:
        found = list((await session.scalars(live.where(func.lower(AccountRecord.domain) == root_domain(domain)))).all())
    if len(found) > 1:
        return None, f"{len(found)} accounts have the domain {domain} ({', '.join(account.name for account in found)})"
    return (found[0], None) if found else (None, f"no account has the domain {domain}")


async def _restore(session, row: Row, account: AccountRecord, actor: Actor, now: datetime, report: Report) -> None:
    for value in row.ids:
        try:
            contact = await session.get(ProspectRecord, uuid.UUID(value), with_for_update=True)
        except ValueError:
            contact = None
        if contact is not None and contact.company_id != account.id:
            report.problems.append(f"{row.company}: prospect {value} ({contact.name}) is on another account, not restored")
            continue
        reason = await restore.why_not(session, contact)
        if reason == "Already waiting for review.":
            report.counts["restore: already waiting"] += 1
        elif reason:
            report.problems.append(f"{row.company}: prospect {value}{f' ({contact.name})' if contact else ''} not restored: {reason}")
        else:
            await restore.restore_one(session, contact, actor.user_id, now, f"{WHY}: Keep")
            report.counts["restored"] += 1


async def _partner_owner(session, email: str) -> UserRecord:
    user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == email.lower()))
    if user is None or not user.is_active or (await personal(session, user.id)).get(workspace.CAPABILITY) is not True:
        raise SystemExit(f"{email} isn't an active member of the partnerships team.")
    return user


async def _move(session, row: Row, account: AccountRecord, owner: UserRecord, actor: Actor, now: datetime, report: Report) -> None:
    partner = await session.scalar(select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == account.id, CompanyWorkspaceRecord.workspace == workspace.PARTNER))
    if partner is None and await session.scalar(select(has_open_deal(account.id))):
        report.problems.append(f"{row.company}: has a live sales deal, so it isn't moved to Partnerships")
        return
    if partner is None:
        session.add(CompanyWorkspaceRecord(id=uuid.uuid4(), company_id=account.id, workspace=workspace.PARTNER, ae_id=owner.id, motion="M3", source="rakesh_verdict_3nov", partner_types=[], platforms=[], created_by_id=actor.user_id, created_at=now, updated_at=now))
        report.counts["moved to Partnerships"] += 1
    else:
        report.counts["already in Partnerships"] += 1
    if account.assigned_to_id or account.sdr_id:
        names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_([who for who in (account.assigned_to_id, account.sdr_id) if who])))).tuples().all())
        report.lines.append(f"  {row.company}: sales AE {names.get(account.assigned_to_id, 'empty')}, SDR {names.get(account.sdr_id, 'empty')} -> cleared")
        account.assigned_to_id, account.sdr_id, account.updated_at = None, None, now
    waiting = update(ProspectRecord).where(ProspectRecord.company_id == account.id, ProspectRecord.prospect_status == WAITING, ProspectRecord.review_owner_id.is_distinct_from(owner.id))
    moved = (await session.execute(waiting.values(review_owner_id=owner.id, updated_at=now).execution_options(synchronize_session=False))).rowcount
    report.counts["waiting prospects now Shahrukh's to decide"] += moved


async def _research(session, row: Row, account: AccountRecord | None, section: str, actor: Actor, now: datetime, report: Report) -> SourcingAccountRecord:
    """The account's sourcing row in this section, waiting for review: an open one as it is, a closed one reopened, else a new one."""
    found = await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.section == section, SourcingAccountRecord.domain == row.domain, SourcingAccountRecord.is_test.is_(False)).order_by(SourcingAccountRecord.created_at.desc()).limit(1))
    note = {"motion": "M3" if section == "partner" else None, "run_id": None, "reason": f"{WHY}: {row.destination}", "routed_from": "verdict", "at": now.isoformat()}
    label = "Partner account research" if section == "partner" else "Annie's account research"
    if found is not None and found.status in OPEN_STATUSES:
        report.counts[f"{label}: already waiting"] += 1
        return found
    if found is not None:
        report.lines.append(f"  {row.company}: {label} row reopened (was {found.status}{f', {found.ignore_reason}' if found.ignore_reason else ''})")
        found.status, found.ignore_reason, found.review_after, found.updated_at = "pending_review", None, None, now
        found.routing_notes = [*(found.routing_notes or []), note]
    else:
        motion = "M3" if section == "partner" else (account.icp_motion if account and account.icp_motion in ("M1", "M2", "M4") else "M1")
        found = SourcingAccountRecord(
            id=uuid.uuid4(), section=section, motion=motion, domain=row.domain, company_name=account.name if account else row.company, company_id=account.id if account else None,
            status="pending_review", research={}, research_history=[], routing_notes=[note], review_loop_state="none", is_test=False, created_at=now, updated_at=now,
        )  # fmt: skip
        session.add(found)
        await session.flush()
    report.counts[f"to {label}"] += 1
    return found


async def _intent(session, row: Row, account: AccountRecord | None, sourcing: SourcingAccountRecord | None, actor: Actor, now: datetime, *, start: bool, report: Report) -> None:
    if "partner" in row.intent.lower():
        # Rakesh, 4 Nov: "skip the two partner checks for now". The account still goes to partner account research.
        report.counts["partner intent skipped"] += 1
        report.lines.append(f"  {row.company}: {PARTNER_INTENT_SKIPPED}")
        return
    if account is not None and account.disposition == "do_not_target":
        report.problems.append(f"{row.company}: marked do not target, so no intent check")
        return
    if not start:
        report.counts["intent checks to start (needs --apply --intent)"] += 1
        return
    try:
        run = await schedule.check_now(
            session, actor.user_id, domain_value=row.domain, company_id=account.id if account else None, company_name=account.name if account else row.company,
            deal_id=None, sourcing_account_id=sourcing.id if sourcing else None, now=now,
        )  # fmt: skip
    except Conflict as refused:
        report.problems.append(f"{row.company}: intent check not started: {refused}")
        return
    report.counts["intent checks started"] += 1
    report.lines.append(f"  {row.company}: intent check started, run {run.id}")


async def apply_row(session, row: Row, actor: Actor, owner: UserRecord, now: datetime, *, intent: bool, report: Report) -> None:
    if row.domain in FLAGS:
        report.problems.append(f"{row.company}: {FLAGS[row.domain]}")
    if row.kind == LEAVE:
        report.counts["left alone"] += 1
        report.lines.append(f"  {row.company}: left alone ({row.destination})")
        return
    account, missing = await _account(session, row.domain)
    if account is None and row.kind not in (PARTNER_RESEARCH, ANNIE):
        report.problems.append(f"{row.company}: {missing}, so nothing was done")
        return
    if row.kind in (REP, MOVE) and row.ids:
        await _restore(session, row, account, actor, now, report)
    if row.kind == MOVE:
        await _move(session, row, account, owner, actor, now, report)
    sourcing = None
    if row.kind in (PARTNER_RESEARCH, ANNIE):
        sourcing = await _research(session, row, account, "partner" if row.kind == PARTNER_RESEARCH else "sales", actor, now, report)
    if row.kind == NOT_A_FIT:
        done = await not_a_fit.mark_many(session, [account.id], REJECT_REASON, actor.user_id, now)
        report.counts["Not a fit"] += done.changed
        report.counts["prospects rejected by Not a fit"] += done.prospects_rejected
        report.problems.extend(f"{row.company}: Not a fit skipped: {skipped.reason}" for skipped in done.skipped if "already" not in skipped.reason)
        report.counts["Not a fit: already"] += sum("already" in skipped.reason for skipped in done.skipped)
    if row.intent:
        await _intent(session, row, account, sourcing, actor, now, start=intent, report=report)


def held_back(rows: list[Row], report: Report, *, skip_not_a_fit: bool, intent_only: frozenset[str] | None) -> list[Row]:
    """The rows this run works: the Reject rows left out with --skip-not-a-fit, and intent checks only for --intent-only's domains."""
    kept = []
    for row in rows:
        if skip_not_a_fit and row.kind == NOT_A_FIT:
            report.counts["Not a fit: held for a later run (--skip-not-a-fit)"] += 1
            continue
        if intent_only is not None and row.intent and "partner" not in row.intent.lower() and row.domain not in intent_only:
            report.counts["intent checks held (not in --intent-only)"] += 1
            report.lines.append(f"  {row.company}: intent check held, {row.domain} isn't in --intent-only")
            row = replace(row, intent="")
        kept.append(row)
    if intent_only is not None:
        wanted = {row.domain for row in rows if row.intent}
        report.problems.extend(f"--intent-only {domain}: no row of the sheet has an intent check for it" for domain in sorted(intent_only - wanted))
    return kept


async def run(
    session_factory, rows: list[Row], by: str, partner_owner: str, *, apply: bool, intent: bool, skip_not_a_fit: bool = False, intent_only: frozenset[str] | None = None,
) -> Report:  # fmt: skip
    report = Report()
    rows = held_back(rows, report, skip_not_a_fit=skip_not_a_fit, intent_only=intent_only)
    async with session_factory() as session:
        user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == by.lower()))
        if user is None:
            raise SystemExit(f"Nobody has the email {by}.")
        actor = Actor(user_id=user.id, email=user.email, name=user.name, role=user.role)
        if not restore.may_restore(actor):
            raise SystemExit(f"{user.name} isn't an admin, and restoring a prospect is for admins.")
        owner = await _partner_owner(session, partner_owner)
    for row in rows:
        # One account at a time, each in its own transaction, so one that can't be done doesn't hold back the rest.
        async with session_factory() as session:
            await bind_actor(session, actor.user_id)
            await apply_row(session, row, actor, owner, utc_now_naive(), intent=apply and intent, report=report)
            await (session.commit() if apply else session.rollback())
    return report


def render(report: Report, *, apply: bool, intent: bool, unknown: list[str]) -> str:
    head = "Applied" if apply else "Dry run, nothing changed"
    out = [f"{head}{' (with intent checks)' if apply and intent else ''}:", *[f"  {name}: {count}" for name, count in sorted(report.counts.items())]]
    out += ["", "Details:", *(report.lines or ["  none"])]
    out += ["", f"Couldn't apply ({len(report.problems) + len(unknown)}):", *[f"  {line}" for line in [*unknown, *report.problems]]] if report.problems or unknown else ["", "Couldn't apply: nothing"]
    return "\n".join(out)


def domains(value: str) -> frozenset[str]:
    found = frozenset(part.strip().lower() for part in value.split(",") if part.strip())
    if not found:
        raise argparse.ArgumentTypeError("Give one or more domains, comma separated.")
    return found


async def main(sheet: Path, by: str, partner_owner: str, apply: bool, intent: bool, skip_not_a_fit: bool, intent_only: frozenset[str] | None) -> None:
    rows, unknown = read_sheet(sheet)
    report = await run(get_session_factory(), rows, by, partner_owner, apply=apply, intent=intent, skip_not_a_fit=skip_not_a_fit, intent_only=intent_only)
    print(render(report, apply=apply, intent=intent, unknown=unknown))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--by", required=True, help="The admin whose word it is, for the audit trail and the restore notes.")
    parser.add_argument("--sheet", type=Path, default=SHEET, help="The sheet tab exported as JSON (Sheets API values). Default: the 3 Nov copy beside this file.")
    parser.add_argument("--partner-owner", default=PARTNER_OWNER, help="Who owns the accounts moved to Partnerships.")
    parser.add_argument("--apply", action="store_true", help="Write the changes. Without it nothing changes.")
    parser.add_argument("--intent", action="store_true", help="With --apply, also start SMI's and Superlogica's intent checks. They spend credits.")
    parser.add_argument("--skip-not-a-fit", action="store_true", help="Leave out the Reject rows' Not a fit; everything else is applied.")
    parser.add_argument("--intent-only", type=domains, help="With --intent, start only these domains' checks, comma separated (e.g. smigov.com).")
    args = parser.parse_args()
    asyncio.run(main(args.sheet, args.by, args.partner_owner, args.apply, args.intent, args.skip_not_a_fit, args.intent_only))
