"""Re-file the Sales Navigator account-level alerts waiting in Signals > Unmatched. Shows what it would do unless told to apply.

Why: an account alert ("Aareon Group posted a new photo", "Suggested account: Cornerstone OnDemand is preparing for growth") came with
the company in the person field and no company, so it matched nothing (Rakesh, 5 Nov). New ones are read the right way as they come in
(watchtower/account_alerts.py). This does the same for the ones already waiting: the company goes where it belongs, the person is
cleared, and each is matched the usual way (domain, then name or alternative name), coming out as the re-match tool's outcomes do
(to owners, AE has left, needs an AE, no owner, not in the CRM, shared name, do not target). --apply saves the company and moves them
as rematch_unmatched_signals --apply would; one not matched keeps its company and stays in Unmatched.

    python -m gtm.tools.refile_account_alerts            # the report, changing nothing (the default)
    python -m gtm.tools.refile_account_alerts --apply    # re-file and move them, and print the same report
"""
from __future__ import annotations

import argparse
import asyncio
from typing import Any

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.watchtower.account_alerts import company_named, is_account_alert
from gtm.platform.db import get_engine, get_session_factory
from gtm.tools import rematch_unmatched_signals as rematch

_s = IntentSignalRecord


async def run(session: Any, *, apply_it: bool) -> list[str]:
    waiting = list((await session.scalars(select(_s).where(_s.triage == "unmatched", _s.source == "salesnav").order_by(_s.created_at))).all())
    alerts = [signal for signal in waiting if is_account_alert(signal.salesnav_type, signal.person, signal.company_name, signal.company_url)]
    was = {}
    for signal in alerts:
        was[signal.id] = signal.person or ""
        signal.company_name = (signal.company_name or "").strip() or company_named(signal.person, signal.headline)
        signal.person, signal.person_url = None, None
    await session.flush()
    found = await rematch.find(session, only={signal.id for signal in alerts}) if alerts else []
    if apply_it:
        await rematch.apply(session, found)
    outcome = {item.signal_id: item for item in found}
    lines = [
        f"Account alerts waiting in Unmatched ({'applied' if apply_it else 'dry run, nothing changed'}): {len(alerts)} of {len(waiting)}",
        *(f"    {was[signal.id] or '(no person)'} → {signal.company_name or '(no company found)'}: {outcome[signal.id].outcome}"
          f"{' (' + outcome[signal.id].account + ')' if outcome[signal.id].account else ''}" for signal in alerts if signal.id in outcome),
        *rematch.report(found, applied=apply_it)[1:],
    ]  # fmt: skip
    return lines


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
    mode.add_argument("--apply", action="store_true", help="Re-file and move them, and print what was done.")
    asyncio.run(main(parser.parse_args().apply))
