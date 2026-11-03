"""The one-time deal owner clean-up (spec 45.3). Shows what it would do unless told to apply.

Every deal whose owner is empty or someone who's left takes its account's AE, and one whose SDR has left takes the account's SDR.
One someone set stays, an empty SDR stays (it's sourcing credit), and a won or lost deal stays as it was.
What the account can't fill is left for Annie, and listed.

    python -m gtm.tools.deal_owner_cleanup            # what would change, changing nothing
    python -m gtm.tools.deal_owner_cleanup --apply    # change it
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import owners
from gtm.modules.deals.models import DealRecord
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

_SLOTS = (("assigned_to_id", "owner"), ("sdr_id", "SDR"))


async def _deals(session) -> list:
    return (await session.execute(
        select(DealRecord.id, DealRecord.name, DealRecord.stage, DealRecord.pipeline_type, DealRecord.assigned_to_id, DealRecord.sdr_id, AccountRecord.name.label("account"))
        .outerjoin(AccountRecord, AccountRecord.id == DealRecord.company_id).where(DealRecord.deleted_at.is_(None)).order_by(DealRecord.name)
    )).all()  # fmt: skip


async def run(session, *, apply: bool) -> list[str]:
    rows = await _deals(session)
    people = {row.id: row for row in (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.is_active))).all()}
    here = {who for who, person in people.items() if person.is_active}
    by_id = {row.id: row for row in rows}

    def who(person_id) -> str:
        if person_id is None:
            return "empty"
        person = people.get(person_id)
        return f"{person.name} (inactive)" if person else f"a removed user ({str(person_id)[:8]})"

    changes = await owners.plan(session)
    out = [f"{'Changed' if apply else 'Would change, nothing changed'}: {len(changes)} deals", ""]
    counted: Counter[str] = Counter()
    for change in changes:
        deal = by_id[change.deal_id]
        live = "live" if deal.pipeline_type == "deal" and owners.live(deal.stage) else "not live"
        for key, slot in _SLOTS:
            if key in change.taken:
                counted[f"{slot}, {live}"] += 1
                out.append(f"  {deal.name} | {deal.stage} | {deal.account} | {slot}: {who(getattr(deal, key))} -> {people[change.taken[key]].name}")
    out += ["", "Filled: " + (", ".join(f"{count} {what}" for what, count in sorted(counted.items())) or "none")]
    filled = {change.deal_id: change.taken for change in changes}
    left = [row for row in rows if row.pipeline_type == "deal" and owners.live(row.stage) and filled.get(row.id, {}).get("assigned_to_id", row.assigned_to_id) not in here]
    out += ["", f"Live deals still with no owner, for Annie: {len(left)}"]
    out += [f"  {row.name} | {row.stage} | {row.account or 'no account'} | owner: {who(row.assigned_to_id)}" for row in left]
    gone = [row for row in rows if row.sdr_id is not None and row.sdr_id not in here and "sdr_id" not in filled.get(row.id, {})]
    out += ["", f"SDR is someone who's left, and stays as the account has no SDR or the deal was won or lost: {len(gone)}"]
    out += [f"  {row.name} | {row.stage} | {row.account or 'no account'} | SDR: {who(row.sdr_id)}" for row in gone]
    if apply:
        await owners.apply(session, changes, utc_now_naive())
    return out


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        lines = await run(session, apply=apply)
        if apply:
            await session.commit()
        else:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
