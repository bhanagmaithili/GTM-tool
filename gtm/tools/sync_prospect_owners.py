"""Make every prospect's AE and SDR their account's (Rakesh, 4 Nov: the account's owners are always the prospect's owners).
Shows what it would do unless told to apply.

For every live account and each slot it has filled (AE, SDR), every prospect whose owner in that slot is different takes the
account's: an empty slot is filled, someone who has left is replaced, and a different active owner is overridden (counted on
its own line, as that's someone's choice going). A shared account's marketing prospects take its marketing AE and SDR instead.
An account that has a slot empty leaves its prospects' owner in that slot as it is (listed). An account whose owner has left
still passes them on, so the account and its prospects agree; such accounts are listed for Annie to fix. A new SDR starts the
prospect fresh, as any SDR handoff does; their sequence steps and open tasks follow. Deals don't change.

By default (Rakesh, 5 Nov) it leaves out accounts Agency owns, which go to Annie's review instead
(send_agency_to_older_review), and prospects named TEST…; --no-skip-agency and --no-skip-test include them.

The dry run only reads. --apply waits for Rakesh's own word in Deploy's session.

    python -m gtm.tools.sync_prospect_owners            # what would change, changing nothing
    python -m gtm.tools.sync_prospect_owners --apply    # change it
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select, text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts import handover
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

SAMPLES = 40
AGENCY_ROLE = "agency"
EMPTY, DEPARTED, OVERRIDE = "empty, filled", "left the CRM, replaced", "a different active owner, overridden"
# Each prospect's governing account slot: the sales one, or a shared account's marketing one for its marketing prospects.
_ROWS = text(
    """
    SELECT c.id AS company_id, c.name AS account, p.id, trim(concat_ws(' ', p.first_name, p.last_name)) AS name, p.assigned_to_id AS ae, p.sdr_id AS sdr,
           c.assigned_to_id AS sales_ae, c.sdr_id AS sales_sdr,
           CASE WHEN p.lead_origin = 'marketing' AND c.lead_origin IS DISTINCT FROM 'marketing' THEN c.marketing_ae_id ELSE c.assigned_to_id END AS account_ae,
           CASE WHEN p.lead_origin = 'marketing' AND c.lead_origin IS DISTINCT FROM 'marketing' THEN c.marketing_sdr_id ELSE c.sdr_id END AS account_sdr
    FROM contacts p JOIN companies c ON c.id = p.company_id
    WHERE c.deleted_at IS NULL
    ORDER BY c.name, p.first_name
    """
)


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)
    overrides: Counter = field(default_factory=Counter)  # (slot, from, to)
    samples: list[str] = field(default_factory=list)
    left_alone: Counter = field(default_factory=Counter)  # slot: prospects whose account has nobody there
    departed_accounts: set[str] = field(default_factory=set)
    accounts: set[uuid.UUID] = field(default_factory=set)
    changing: dict[uuid.UUID, set[uuid.UUID]] = field(default_factory=dict)  # account: the prospects that change
    skipped: Counter = field(default_factory=Counter)  # why prospects were left out of the run


def plan(rows: list[Any], people: dict[uuid.UUID, Any], *, skip_agency: bool = True, skip_test: bool = True) -> Report:
    report = Report()
    active = {who for who, person in people.items() if person.is_active}
    agency = {who for who, person in people.items() if person.role == AGENCY_ROLE}

    def name(who: uuid.UUID | None) -> str:
        person = people.get(who) if who else None
        return "nobody" if who is None else person.name if person else f"a removed user ({str(who)[:8]})"

    for row in rows:
        # Rakesh, 5 Nov: Agency's accounts go to Annie's review instead (send_agency_to_older_review), and TEST people stay as they are.
        if skip_agency and agency & {row.sales_ae, row.sales_sdr}:
            report.skipped["at an account Agency owns"] += 1
            continue
        if skip_test and (row.name or "").strip().upper().startswith("TEST"):
            report.skipped["named TEST…"] += 1
            continue
        for slot, mine, theirs in (("AE", row.ae, row.account_ae), ("SDR", row.sdr, row.account_sdr)):
            if theirs is None:
                report.left_alone[slot] += mine is not None
                continue
            if theirs not in active:
                report.departed_accounts.add(row.account)
            if mine == theirs:
                continue
            kind = EMPTY if mine is None else OVERRIDE if mine in active else DEPARTED
            report.counts[(slot, kind)] += 1
            report.accounts.add(row.company_id)
            report.changing.setdefault(row.company_id, set()).add(row.id)
            if kind == OVERRIDE:
                report.overrides[(slot, name(mine), name(theirs))] += 1
            if kind != EMPTY and len(report.samples) < SAMPLES:
                report.samples.append(f"    {row.account} | {row.name or 'No name'} | {slot}: {name(mine)} -> {name(theirs)}")
    return report


def lines(report: Report, *, apply: bool) -> list[str]:
    changed = sum(report.counts.values())
    out = [f"Prospect owners to their account's ({'applied' if apply else 'dry run, nothing changed'}): {changed} slot changes at {len(report.accounts)} accounts"]
    for slot in ("AE", "SDR"):
        out.append(f"  {slot}: " + ", ".join(f"{report.counts[(slot, kind)]} {kind}" for kind in (EMPTY, DEPARTED, OVERRIDE)))
    out.append(f"  Left as they are, as their account has nobody in that slot: AE {report.left_alone['AE']}, SDR {report.left_alone['SDR']}")
    if report.skipped:
        out.append("  Left out of this run: " + ", ".join(f"{count} prospects {why}" for why, count in sorted(report.skipped.items())))
    if report.overrides:
        out.append("  Different active owners overridden (from -> to):")
        out += [f"    {slot}: {was} -> {now}: {count}" for (slot, was, now), count in sorted(report.overrides.items(), key=lambda item: -item[1])]
    if report.samples:
        out.append(f"  Samples (not empty slots, first {SAMPLES}):")
        out += report.samples
    if report.departed_accounts:
        out.append(f"  Accounts whose AE or SDR has left ({len(report.departed_accounts)}), for Annie: " + ", ".join(sorted(report.departed_accounts)[:60]))
    return out


async def run(session, *, apply: bool, skip_agency: bool = True, skip_test: bool = True) -> list[str]:
    rows = (await session.execute(_ROWS)).all()
    people = {row.id: row for row in (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.is_active, UserRecord.role))).all()}
    report = plan(rows, people, skip_agency=skip_agency, skip_test=skip_test)
    if apply:
        now = utc_now_naive()
        for company_id in sorted(report.accounts):
            # Only the prospects the report counted: a skipped TEST person at the same account stays as they are.
            await handover.align_prospects(session, company_id, now, only=sorted(report.changing[company_id]))
        await session.commit()
    return lines(report, apply=apply)


async def main(apply: bool, skip_agency: bool, skip_test: bool) -> None:
    async with get_session_factory()() as session:
        out = await run(session, apply=apply, skip_agency=skip_agency, skip_test=skip_test)
        if not apply:
            await session.rollback()
    print("\n".join(out))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Change them. Only on Rakesh's word.")
    parser.add_argument("--skip-agency", action=argparse.BooleanOptionalAction, default=True, help="Leave accounts Agency owns as they are (on by default).")
    parser.add_argument("--skip-test", action=argparse.BooleanOptionalAction, default=True, help="Leave prospects named TEST… as they are (on by default).")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.skip_agency, args.skip_test))
