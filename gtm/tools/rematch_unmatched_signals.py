"""Send the Sales Navigator signals waiting in Signals > Unmatched to the owners of the accounts they name. Shows what it would do unless told to apply.

Why: until 4 Nov a signal matched only a known prospect or a watched company, never the account's AE, so owned accounts' signals sat
in Annie's Unmatched list (P0, Rakesh and Annie). New signals now match any account, by domain then by name (watchtower/accounts_match.py).
This runs that rule over the ones already waiting.

Which: every signal still in Unmatched. Each comes out as one of:
  to owners      an account with an AE or SDR. --apply puts it on the account and off the list; one captured in the last 7 days
                 also makes the AE's and SDR's Engage on LinkedIn item, as a new signal would. Older ones only go on the account's timeline.
  no owner       an account nobody owns. --apply puts it on the account; it stays on the list, for Rakesh and Annie to assign.
  not in the CRM no account by domain or name. Left as is.
  shared name    two live accounts share its domain or name, so it's left for a person rather than guessed.
  do not target  the account is marked do not target. Left as is.
"By name only" counts the matches that rest on the company name alone, with no domain, so Rakesh can see how many there are.

    python -m gtm.tools.rematch_unmatched_signals --dry-run   # the report, changing nothing (the default)
    python -m gtm.tools.rematch_unmatched_signals --apply     # move them, and print the same report
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.modules.watchtower import triage
from gtm.modules.watchtower.accounts_match import load_accounts
from gtm.modules.watchtower.matching import excluded_companies
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

_s = IntentSignalRecord
TO_OWNERS, NO_OWNER, NOT_IN_CRM, SHARED, DO_NOT_TARGET = "to owners", "no owner", "not in the CRM", "shared name", "do not target"


@dataclass
class Match:
    signal_id: Any
    company: str
    outcome: str
    account_id: Any = None
    account: str = ""
    ae: str = ""
    by_name: bool = False


async def find(session: Any) -> list[Match]:
    waiting = list((await session.scalars(select(_s).where(_s.triage == "unmatched", _s.source == "salesnav").order_by(_s.created_at))).all())
    accounts = await load_accounts(session)
    shared_domains = {key for key, hit in accounts.by_domain.items() if hit is None}
    shared_names = {key for key, hit in accounts.by_name.items() if hit is None}
    found = []
    for signal in waiting:
        hit = accounts.find(domain=signal.domain, company_url=signal.company_url, name=signal.company_name)
        company = signal.company_name or signal.domain or "Not named"
        if hit is None:
            shared = _shared(signal, shared_domains, shared_names)
            found.append(Match(signal.id, company, SHARED if shared else NOT_IN_CRM))
            continue
        found.append(Match(signal.id, company, TO_OWNERS if hit.owned else NO_OWNER, hit.id, by_name=hit.by_name))
    ids = {item.account_id for item in found if item.account_id}
    excluded = await excluded_companies(session, ids)
    rows = {row.id: row for row in (await session.execute(select(AccountRecord.id, AccountRecord.name, AccountRecord.assigned_to_id).where(AccountRecord.id.in_(ids)))).all()} if ids else {}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({row.assigned_to_id for row in rows.values() if row.assigned_to_id})))).tuples().all()) if rows else {}
    for item in found:
        if item.account_id in excluded:
            item.outcome = DO_NOT_TARGET
        if item.account_id in rows:
            row = rows[item.account_id]
            item.account, item.ae = row.name, names.get(row.assigned_to_id, "no AE (SDR only)") if row.assigned_to_id else "no AE (SDR only)"
    return found


def _shared(signal: Any, domains: set[str], names: set[str]) -> bool:
    return bool({root_domain(signal.domain), root_domain(signal.company_url)} & domains) or normalize_name(signal.company_name or "") in names


async def apply(session: Any, found: list[Match]) -> int:
    now = utc_now_naive()
    moved = 0
    for account_id in {item.account_id for item in found if item.outcome in (TO_OWNERS, NO_OWNER)}:
        account = await session.get(AccountRecord, account_id)
        ids = [item.signal_id for item in found if item.account_id == account_id and item.outcome in (TO_OWNERS, NO_OWNER)]
        signals = list((await session.scalars(select(_s).where(_s.id.in_(ids), _s.triage == "unmatched").with_for_update())).all())
        for signal in signals:
            signal.company_id, signal.domain = account.id, account.domain
        await triage.to_owners(session, account, signals, now)
        moved += len(signals)
    await session.commit()
    return moved


def report(found: list[Match], *, applied: bool) -> list[str]:
    counts = Counter(item.outcome for item in found)
    owned = [item for item in found if item.outcome == TO_OWNERS]
    unowned = [item for item in found if item.outcome == NO_OWNER]
    lines = [
        f"Signals waiting in Unmatched ({'applied' if applied else 'dry run, nothing changed'}): {len(found)}",
        *(f"  {outcome}: {counts[outcome]}" for outcome in (TO_OWNERS, NO_OWNER, NOT_IN_CRM, SHARED, DO_NOT_TARGET)),
        f"  By name only (no domain), of to owners and no owner: {sum(item.by_name for item in owned + unowned)} of {len(owned) + len(unowned)}",
        "  To owners, by AE:",
        *(f"    {ae}: {count}" for ae, count in sorted(Counter(item.ae for item in owned).items())),
        "  No owner, by account (for Rakesh):",
        *(f"    {account}: {count} signal{'s' if count != 1 else ''}{' (by name only)' if all(item.by_name for item in unowned if item.account == account) else ''}"
          for account, count in sorted(Counter(item.account for item in unowned).items())),
    ]  # fmt: skip
    return lines


async def run(session: Any, *, apply_it: bool) -> tuple[list[Match], list[str]]:
    found = await find(session)
    if apply_it:
        await apply(session, found)
    return found, report(found, applied=apply_it)


async def main(apply_it: bool) -> None:
    async with get_session_factory()() as session:
        _, lines = await run(session, apply_it=apply_it)
        if not apply_it:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report only, changing nothing. The default.")
    mode.add_argument("--apply", action="store_true", help="Move them, and print what was done.")
    asyncio.run(main(parser.parse_args().apply))
