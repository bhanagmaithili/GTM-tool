"""Put accounts in Annie's "Older accounts to review" queue to be qualified first (Rakesh, 5 Nov). Shows what it would do unless told
to apply; --apply waits for his own word in Data's session.

Which accounts, one of:
    --rule agency      every live account whose AE or SDR is Agency ("Owned by Agency; assign an AE and SDR", tag from its owners now)
    --rule no_owner    every active account with no AE and no SDR: "No AE or SDR: assign after it qualifies" (the note goes once someone is on it)
    --accounts ID,ID   exactly these (company ids)

Left out: accounts already in Partnerships, anything in --exclude (company ids, e.g. the verdict sheet's), deleted accounts, and for
no_owner the accounts with a decision status (cold, DND, Not a fit, reach out later), customers and marketing-only ones
(--include-marketing keeps those). One already in the queue is skipped, and so is one whose plan has moved on, with why.

Each goes in as the older accounts already there do: its prospecting mode from what its people are missing, worked out as
eligibility does. Owners don't change. It's also recorded as a return, so once the qualifier (sourcing.qualify) is set up the
re-qualify path sends it within the 50 a day and tags it "Re-qualifying"; nothing is sent or gated before that. Annie then assigns an
AE and SDR once it qualifies, verifies a Needs review, and a Non-target is only recorded. The report is by status, with the accounts
that already have a meeting or a deal listed to confirm. The dry run only reads.

    python -m gtm.tools.send_to_older_review --rule no_owner --exclude <ids>           # the list, changing nothing
    python -m gtm.tools.send_to_older_review --rule no_owner --exclude <ids> --apply   # put them in Annie's queue
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from collections import Counter

from sqlalchemy import or_, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.lifecycle import worked_out_status
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.accounts.vocabulary import CUSTOMER_STATUS, DECISION_STATUSES
from gtm.modules.migration import eligibility
from gtm.modules.migration.models import MigrationAccountPlanRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import returning
from gtm.platform import workspace
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

AGENCY_NOTE = "Owned by Agency; assign an AE and SDR"
NO_OWNER_NOTE = "No AE or SDR: assign after it qualifies"
AGENCY_ROLE = "agency"
TO_CONFIRM = ("meeting_booked", "in_pipeline", "meeting_done")  # someone is already working it: Rakesh confirms these
_p = MigrationAccountPlanRecord
# A plan Annie can be given again: nothing has started on it and nobody has decided it.
_REPLACEABLE = (eligibility.PLANNED, eligibility.SKIPPED, eligibility.HELD)


class Stop(Exception):
    """Something about the request doesn't fit: nothing is changed."""


def ids_of(csv: str | None) -> list[uuid.UUID]:
    try:
        return [uuid.UUID(part.strip()) for part in (csv or "").replace("\n", ",").split(",") if part.strip()]
    except ValueError as bad:
        raise Stop(f"Not a company id: {bad}") from None


async def candidates(session, *, rule: str | None, ids: list[uuid.UUID], exclude: set[uuid.UUID], include_marketing: bool) -> tuple[list[tuple[AccountRecord, str | None]], list[str]]:
    """The accounts to consider, each with its status, and why any were left out."""
    status = worked_out_status().label("status")
    live = select(AccountRecord, status).where(AccountRecord.deleted_at.is_(None))
    if ids:
        found = (await session.execute(live.where(AccountRecord.id.in_(ids)))).all()
        if len(found) != len(set(ids)):
            raise Stop(f"{len(set(ids)) - len(found)} of those ids aren't live accounts: " + ", ".join(sorted(str(i) for i in set(ids) - {row[0].id for row in found})))
    elif rule == "agency":
        agency = list((await session.scalars(select(UserRecord.id).where(UserRecord.role == AGENCY_ROLE))).all())
        found = (await session.execute(live.where(or_(AccountRecord.assigned_to_id.in_(agency), AccountRecord.sdr_id.in_(agency))))).all() if agency else []
    elif rule == "no_owner":
        query = live.where(AccountRecord.assigned_to_id.is_(None), AccountRecord.sdr_id.is_(None))
        if not include_marketing:
            query = query.where(AccountRecord.lead_origin.is_distinct_from("marketing"))
        found = (await session.execute(query)).all()
    else:
        raise Stop("Say which accounts: --rule agency, --rule no_owner or --accounts ID,ID.")
    partner = set((await session.scalars(select(CompanyWorkspaceRecord.company_id).where(CompanyWorkspaceRecord.workspace == workspace.PARTNER))).all())
    kept: list[tuple[AccountRecord, str | None]] = []
    left: list[str] = []
    for account, state in sorted(found, key=lambda row: row[0].name.lower()):
        if account.id in partner:
            left.append(f"    {account.name}: already in Partnerships")
        elif account.id in exclude:
            left.append(f"    {account.name}: on the exclude list")
        elif rule == "no_owner" and not ids and (state in DECISION_STATUSES or state == CUSTOMER_STATUS):
            left.append(f"    {account.name}: {state.replace('_', ' ')}, so it isn't an active account")
        else:
            kept.append((account, state))
    return kept, left


async def run(session, *, apply: bool, rule: str | None = None, ids: list[uuid.UUID] | None = None, exclude: set[uuid.UUID] | None = None, include_marketing: bool = False, note: str | None = None) -> list[str]:
    now = utc_now_naive()
    chosen, skipped = await candidates(session, rule=rule, ids=ids or [], exclude=exclude or set(), include_marketing=include_marketing)
    flag, text = (eligibility.AGENCY_REVIEW, AGENCY_NOTE) if rule == "agency" and not ids else (eligibility.NO_OWNER_REVIEW, note or NO_OWNER_NOTE)
    plans = {row.company_id: row for row in (await session.scalars(select(_p).where(_p.company_id.in_([a.id for a, _ in chosen])))).all()} if chosen else {}
    people: dict[uuid.UUID, list[ProspectRecord]] = {}
    for person in (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_([a.id for a, _ in chosen])))).all() if chosen else []:
        people.setdefault(person.company_id, []).append(person)
    added, modes, statuses, confirm = [], Counter(), Counter(), []
    for account, state in chosen:
        plan = plans.get(account.id)
        if plan is not None and plan.status in eligibility.OLDER_WAITING:
            skipped.append(f"    {account.name}: already in Annie's queue")
            continue
        if plan is not None and plan.status not in _REPLACEABLE:
            skipped.append(f"    {account.name}: its plan is {plan.status.replace('_', ' ')}, so it's left as it is")
            continue
        mode, detail, _ = eligibility._decide(people.get(account.id, []), now.date())
        owners = [str(who) for who in (account.sdr_id, account.assigned_to_id) if who]
        detail = {**detail, "owners": owners, "deal_stage": None, "recent_date": None, "older_review": True, flag: True, "note": text}
        label = (state or "no status").replace("_", " ")
        added.append(f"    {account.name} | {label} | {mode} | {detail['contacts']} contacts")
        modes[mode] += 1
        statuses[label] += 1
        if state in TO_CONFIRM:
            confirm.append(f"    {account.name}: {label}")
        if not apply:
            continue
        if plan is None:
            session.add(_p(company_id=account.id, owner_id=None, mode=mode, detail=detail, status=eligibility.OLDER, tries=0, updated_at=now))
        else:
            plan.mode, plan.detail, plan.status, plan.owner_id, plan.updated_at = mode, detail, eligibility.OLDER, None, now
        await returning.came_back(session, account.id, returning.OLDER, now, require_slot=False)
    if apply:
        await session.commit()
    what = "Agency's accounts" if rule == "agency" and not ids else "Accounts with no AE or SDR" if rule == "no_owner" and not ids else "Those accounts"
    out = [f"{what} to Annie's Older accounts to review ({'applied' if apply else 'dry run, nothing changed'}): {len(added)} to add, {len(skipped)} left as they are",
           "  By status: " + (", ".join(f"{label} {count}" for label, count in sorted(statuses.items(), key=lambda item: -item[1])) or "none"),
           "  By mode: " + (", ".join(f"{mode} {count}" for mode, count in sorted(modes.items())) or "none")]  # fmt: skip
    if confirm:
        out += ["  A meeting or a deal is already on these (to confirm):", *confirm]
    if added:
        out += ["  Added:" if apply else "  Would add:", *added]
    if skipped:
        out += ["  Left as they are:", *skipped]
    return out


async def main(args: argparse.Namespace) -> None:
    async with get_session_factory()() as session:
        try:
            out = await run(session, apply=args.apply, rule=args.rule, ids=ids_of(args.accounts), exclude=set(ids_of(args.exclude)), include_marketing=args.include_marketing, note=args.note)
        except Stop as stop:
            raise SystemExit(f"Stopped, nothing changed: {stop}") from None
        if not args.apply:
            await session.rollback()
    print("\n".join(out))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rule", choices=("agency", "no_owner"), help="Which accounts: Agency's, or active ones with no AE and no SDR.")
    parser.add_argument("--accounts", help="Company ids, comma-separated, instead of a rule.")
    parser.add_argument("--exclude", help="Company ids to leave out, comma-separated (the verdict sheet's, for example).")
    parser.add_argument("--include-marketing", action="store_true", help="no_owner: keep marketing-only accounts too.")
    parser.add_argument("--note", help="The note Annie sees, instead of the default for the rule.")
    parser.add_argument("--apply", action="store_true", help="Put them in Annie's queue. Only on Rakesh's word.")
    asyncio.run(main(parser.parse_args()))
