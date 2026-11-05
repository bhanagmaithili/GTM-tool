"""Put every live sales account Agency owns into Annie's "Older accounts to review" (Rakesh, 5 Nov: "All the agency accounts
should be sent to Annie's review"). Shows what it would do unless told to apply.

Each goes in as the older accounts already there do: its prospecting mode and what its people are missing, worked out as
eligibility does, and the note "Owned by Agency; assign an AE and SDR". Owners don't change: Annie approves it into the
Account Backlog and picks its AE and SDR there, or nudges, or drops it. One already in the queue is skipped, and so is one
whose plan has moved on (approved, queued, running, done or dropped), with why. Agency is a sales owner, so none of these
is a Partnerships-only account. The dry run only reads. --apply waits for Rakesh's own word in Deploy's session.

    python -m gtm.tools.send_agency_to_older_review            # the list, changing nothing
    python -m gtm.tools.send_agency_to_older_review --apply    # put them in Annie's queue
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from collections import Counter

from sqlalchemy import or_, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility
from gtm.modules.migration.models import MigrationAccountPlanRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

NOTE = "Owned by Agency; assign an AE and SDR"
AGENCY_ROLE = "agency"
_p = MigrationAccountPlanRecord
# A plan Annie can be given again: nothing has started on it and nobody has decided it.
_REPLACEABLE = (eligibility.PLANNED, eligibility.SKIPPED, eligibility.HELD)


async def run(session, *, apply: bool) -> list[str]:
    now = utc_now_naive()
    agency = list((await session.scalars(select(UserRecord.id).where(UserRecord.role == AGENCY_ROLE))).all())
    accounts = (await session.scalars(
        select(AccountRecord).where(AccountRecord.deleted_at.is_(None), or_(AccountRecord.assigned_to_id.in_(agency), AccountRecord.sdr_id.in_(agency))).order_by(AccountRecord.name)
    )).all() if agency else []  # fmt: skip
    plans = {row.company_id: row for row in (await session.scalars(select(_p).where(_p.company_id.in_([a.id for a in accounts])))).all()} if accounts else {}
    people: dict[uuid.UUID, list[ProspectRecord]] = {}
    for person in (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_([a.id for a in accounts])))).all() if accounts else []:
        people.setdefault(person.company_id, []).append(person)
    added, skipped, modes = [], [], Counter()
    for account in accounts:
        plan = plans.get(account.id)
        if plan is not None and plan.status in eligibility.OLDER_WAITING:
            skipped.append(f"    {account.name}: already in Annie's queue")
            continue
        if plan is not None and plan.status not in _REPLACEABLE:
            skipped.append(f"    {account.name}: its plan is {plan.status.replace('_', ' ')}, so it's left as it is")
            continue
        mode, detail, _ = eligibility._decide(people.get(account.id, []), now.date())
        owners = [str(who) for who in (account.sdr_id, account.assigned_to_id) if who]
        detail = {**detail, "owners": owners, "deal_stage": None, "recent_date": None, "older_review": True, eligibility.AGENCY_REVIEW: True, "note": NOTE}
        added.append(f"    {account.name} | {mode} | {detail['contacts']} contacts")
        modes[mode] += 1
        if not apply:
            continue
        if plan is None:
            session.add(_p(company_id=account.id, owner_id=None, mode=mode, detail=detail, status=eligibility.OLDER, tries=0, updated_at=now))
        else:
            plan.mode, plan.detail, plan.status, plan.owner_id, plan.updated_at = mode, detail, eligibility.OLDER, None, now
    if apply:
        await session.commit()
    out = [f"Agency's accounts to Annie's Older accounts to review ({'applied' if apply else 'dry run, nothing changed'}): {len(added)} to add, {len(skipped)} left as they are",
           "  By mode: " + (", ".join(f"{mode} {count}" for mode, count in sorted(modes.items())) or "none")]  # fmt: skip
    if added:
        out += ["  Added:" if apply else "  Would add:", *added]
    if skipped:
        out += ["  Left as they are:", *skipped]
    return out


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        out = await run(session, apply=apply)
        if not apply:
            await session.rollback()
    print("\n".join(out))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Put them in Annie's queue. Only on Rakesh's word.")
    asyncio.run(main(parser.parse_args().apply))
