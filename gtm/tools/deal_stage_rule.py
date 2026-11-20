"""The demo and Qualified lead rule for campaigns (R1.2, gtm/modules/outreach/deal_stage_rule.py): what it would do, and its switch.

It changes live campaigns by itself, so it ships OFF. Turning it on is Rakesh's decision, typed by him in the Deploy session.

    python -m gtm.tools.deal_stage_rule            # what it would pause, end and ask about right now; changes nothing
    python -m gtm.tools.deal_stage_rule --on       # turn it on: from the next minute it pauses and ends as counted above
    python -m gtm.tools.deal_stage_rule --off      # turn it off: nothing it already paused or ended is undone
    python -m gtm.tools.deal_stage_rule --on --partner    # Partnerships' own rule (Meeting scheduled pauses, Partner fit confirmed ends; Partnerships campaigns only)
    python -m gtm.tools.deal_stage_rule --off --partner   # and off again. Sales' switch is not touched by either.
"""
from __future__ import annotations

import argparse
import asyncio

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.outreach import deal_stage_rule
from gtm.modules.sequences.models import SettingsRecord
from gtm.platform import workspace
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def switch(session, on: bool, side: str = workspace.SALES) -> None:
    """Writes the one key (Sales' rule, or with ``side`` Partnerships' own), over what is stored, as Settings > Outreach stores its own (never the merged defaults)."""
    row = await session.get(SettingsRecord, 1)
    if row is None:
        row = SettingsRecord(id=1, settings={}, updated_at=utc_now_naive())
        session.add(row)
    stored = dict(row.settings or {})
    stored["outreach"] = {**(stored.get("outreach") or {}), deal_stage_rule.RULES[side].setting: on}
    row.settings, row.updated_at = stored, utc_now_naive()
    await session.flush()


def report(found: deal_stage_rule.WouldAffect) -> list[str]:
    return [
        f"The rule is {'ON' if found.on else 'OFF'}.",
        f"Right now it would pause {found.would_pause} campaign(s) of people on a deal at Demo scheduled,",
        f"end {found.would_end} campaign(s) at accounts with a deal at Qualified lead or later,",
        f"and raise a Resume task for {found.would_ask} it paused whose demo was cancelled or deal fell back.",
        f"That is {found.accounts} account(s)." + (f" A count stopped at {deal_stage_rule.MOST}, the most one pass takes: there are more." if found.capped else ""),
        *(partner_report(found.partner) if found.partner is not None else []),
    ]


def partner_report(found: deal_stage_rule.WouldAffect) -> list[str]:
    return [
        f"Partnerships' rule (its own switch, --partner) is {'ON' if found.on else 'OFF'}.",
        f"Right now it would pause {found.would_pause} Partnerships campaign(s) of people on a partner deal at Meeting scheduled,",
        f"end {found.would_end} Partnerships campaign(s) at accounts with a partner deal at Partner fit confirmed or later,",
        f"and raise a Resume task for {found.would_ask} it paused whose meeting was cancelled or deal fell back.",
        f"That is {found.accounts} account(s)." + (f" A count stopped at {deal_stage_rule.MOST}: there are more." if found.capped else ""),
    ]


async def main(on: bool | None, partner: bool = False) -> None:
    async with get_session_factory()() as session:
        print("\n".join(report(await deal_stage_rule.would_affect(session))))
        if on is None:
            await session.rollback()
        else:
            await switch(session, on, workspace.PARTNER if partner else workspace.SALES)
            await session.commit()
            print(f"{'Partnerships rule' if partner else 'Sales rule'}: now {'ON' if on else 'OFF'}." + (" It runs with the sending, every minute." if on else " Nothing it already did is undone."))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--on", dest="on", action="store_const", const=True, default=None, help="Turn the rule on.")
    group.add_argument("--off", dest="on", action="store_const", const=False, help="Turn the rule off.")
    parser.add_argument("--partner", action="store_true", help="With --on or --off: Partnerships' own rule, not Sales'. Each has its own switch.")
    chosen = parser.parse_args()
    asyncio.run(main(chosen.on, chosen.partner))
