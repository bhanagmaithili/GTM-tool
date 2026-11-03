"""Run kept Signado deliveries through the intake again, after a mapping fix (spec 14.4). Shows what it would do unless told to apply.

Leads already in stay as they are, so only what the fix can now read goes in. Each runs as of when it arrived. Refused calls and campaigns are skipped.

    python -m gtm.tools.signado_replay --since 2026-11-03            # what would go in, changing nothing
    python -m gtm.tools.signado_replay --since 2026-11-03 --apply    # put it in
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime

from sqlalchemy import or_, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.watchtower import signado
from gtm.modules.watchtower.models import SignadoDeliveryRecord
from gtm.modules.watchtower.signado_hook import GOOD, LEAD_EVENTS
from gtm.platform.db import get_engine, get_session_factory

_d = SignadoDeliveryRecord


async def run(session, since: datetime, *, apply: bool) -> list[str]:
    rows = (await session.scalars(
        select(_d).where(_d.received_at >= since, _d.verified.in_(GOOD), _d.body.is_not(None), or_(_d.event.is_(None), _d.event.in_(LEAD_EVENTS))).order_by(_d.received_at)
    )).all()  # fmt: skip
    out = [f"{'Replayed' if apply else 'Would replay, nothing changed'}: {len(rows)} deliveries since {since:%Y-%m-%d %H:%M}"]
    totals = {"stored": 0, "duplicates": 0, "needs_mapping": 0}
    for row in rows:
        tally = await signado.take_in(session, row.body, row.received_at, commit=False)
        for key in totals:
            totals[key] += tally[key]
        out.append(f"  {row.received_at:%Y-%m-%d %H:%M} | {row.event or 'leads'} | {tally['received']} leads: {tally['stored']} new, {tally['duplicates']} already in, {tally['needs_mapping']} still unreadable")
        if apply:
            row.stored, row.candidates, row.needs_mapping = row.stored + tally["stored"], row.candidates + tally["candidates"], tally["needs_mapping"]
    out.append(f"In all: {totals['stored']} new, {totals['duplicates']} already in, {totals['needs_mapping']} still unreadable")
    return out


async def main(since: datetime, apply: bool) -> None:
    async with get_session_factory()() as session:
        lines = await run(session, since, apply=apply)
        if apply:
            await session.commit()
        else:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", required=True, type=datetime.fromisoformat, help="A date or date and time, UTC.")
    parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.since, arguments.apply))
