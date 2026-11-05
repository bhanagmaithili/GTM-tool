"""Create the Engage on LinkedIn items that account-level Sales Navigator alerts should have made. Shows what it would do unless told to apply.

Why: until account alerts reached Engage on LinkedIn (5 Nov), the only thing an account alert made for its owners was a My day task, which
production hides, so the ones that reached an account's AE and SDR in the last days showed nowhere. An item lasts a week, so this covers the
alerts from the last 7 days: each signal from Sales Navigator that is an account alert, sits on an account with an AE or SDR, and has no
item yet gets one for the AE and one for the SDR, as a new alert would. It only adds items. It changes no signal, owner or task, and a
second run adds nothing.

    python -m gtm.tools.backfill_account_alert_items            # the report, changing nothing (the default)
    python -m gtm.tools.backfill_account_alert_items --apply    # make the items, and print the same report
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime
from typing import Any

from sqlalchemy import func, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import salesnav_items
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.modules.watchtower.account_alerts import is_account_alert
from gtm.modules.watchtower.nudges import active_owners
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

_s = IntentSignalRecord
_i = EngageItemRecord


async def run(session: Any, *, apply_it: bool, now: datetime | None = None) -> list[str]:
    now = now or utc_now_naive()
    since = now - salesnav_items.LASTS
    signals = list((await session.scalars(
        select(_s).where(_s.source == "salesnav", _s.company_id.is_not(None), func.coalesce(_s.captured_at, _s.created_at) >= since).order_by(_s.created_at)
    )).all())  # fmt: skip
    alerts = [signal for signal in signals if is_account_alert(signal.salesnav_type, signal.person, signal.company_name, signal.company_url)]
    have = {(item.signal_ref, item.user_id) for item in (await session.scalars(select(_i).where(_i.signal_ref.in_([signal.id for signal in alerts])))).all()} if alerts else set()
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name))).tuples().all())
    made: Counter = Counter()
    missing: list[tuple[str, str]] = []
    for signal in alerts:
        account = await session.get(AccountRecord, signal.company_id)
        if account is None or account.deleted_at is not None:
            continue
        ae, sdr = await active_owners(session, account)
        owners = [who for who in dict.fromkeys((ae, sdr)) if who and (signal.id, who) not in have]
        if not owners:
            continue
        if apply_it:
            # Dated as the alert was, so it lasts as long as it would have.
            await salesnav_items.make(
                session, signal_id=signal.id, signal_type=signal.type, company_id=account.id, person=None, person_url=None, post_url=signal.source_url,
                detail=signal.detail, strength=signal.strength or "medium", now=signal.captured_at or signal.created_at, account_alert=True, company_url=signal.company_url,
            )  # fmt: skip
        for who in owners:
            made[who] += 1
        missing.append((account.name, ", ".join(names.get(who, "Someone") for who in owners)))
    if apply_it:
        await session.commit()
    return [
        f"Account alerts from the last 7 days ({'applied' if apply_it else 'dry run, nothing changed'}): {len(alerts)} on an account; "
        f"{len(missing)} need items, {sum(made.values())} items {'made' if apply_it else 'to make'}",
        "  Items by rep:",
        *(f"    {names.get(who, 'Someone')}: {count}" for who, count in sorted(made.items(), key=lambda pair: names.get(pair[0], ""))),
        "  Alerts missing items:",
        *(f"    {account}: for {who}" for account, who in missing),
    ]  # fmt: skip


async def main(apply_it: bool) -> None:
    async with get_session_factory()() as session:
        lines = await run(session, apply_it=apply_it)
        if not apply_it:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report only, changing nothing. The default.")
    mode.add_argument("--apply", action="store_true", help="Make the missing items, and print what was done.")
    asyncio.run(main(parser.parse_args().apply))
