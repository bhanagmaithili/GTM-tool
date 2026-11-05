"""Send the Sales Navigator signals waiting in Signals > Unmatched to the owners of the accounts they name. Shows what it would do unless told to apply.

Why: until 4 Nov a signal matched only a known prospect or a watched company, never the account's AE, so owned accounts' signals sat
in Annie's Unmatched list (P0, Rakesh and Annie). New signals now match any account, by domain then by name (watchtower/accounts_match.py).
This runs that rule over the ones already waiting.

Which: every signal still in Unmatched. Each comes out as one of:
  to owners      an account with an AE. --apply puts it on the account and off the list; one captured in the last 7 days
                 also nudges the AE and SDR in My day and makes their Engage on LinkedIn items, as a new signal would. Older ones only go
                 on the account's timeline.
  AE has left    an account whose AE was deactivated (Rakesh, 5 Nov). --apply puts it on the account and it stays on the list for
                 Annie to assign a new AE, with one suggested; a SDR still on it is nudged as below.
  needs an AE    an account with an SDR but no AE (Rakesh, 5 Nov). --apply puts it on the account and it stays on the list for Annie to
                 assign an AE; one from the last 7 days still nudges the SDR in My day.
  to partner owner  an account only Partnerships works: no sales AE or SDR, and an active partner AE (Rakesh, 5 Nov). --apply puts
                 it on the account and off the list; one captured in the last 7 days nudges the partner AE in Partnerships' My day.
  no owner       an account nobody owns. --apply puts it on the account; it stays on the list, for Rakesh and Annie to assign.
  not in the CRM no account by domain or name. Left as is.
  shared name    two live accounts share its domain or name, so it's left for a person rather than guessed.
  do not target  the account is marked do not target. Left as is.
"By name only" counts the matches that rest on the company name alone, with no domain, so Rakesh can see how many there are.

--links FILE: a CSV with signal_company and account_id, the matches a person confirmed (Rakesh's cross-check, 5 Nov). A signal whose
company is listed goes to that account, ahead of every other rule (two accounts sharing a name included), then comes out as one of the
outcomes above. --apply also saves the signal's company name on the account as an alternative name, which matching treats like the
account's name, so later signals with that name match it by themselves (unless another account has that name too). A row with no account_id is skipped; a link to an account that's gone is reported and not used.

    python -m gtm.tools.rematch_unmatched_signals --dry-run                # the report, changing nothing (the default)
    python -m gtm.tools.rematch_unmatched_signals --links links.csv        # the same, with the confirmed links
    python -m gtm.tools.rematch_unmatched_signals --apply --links links.csv  # move them, save the names, and print the report
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import uuid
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
TO_OWNERS, AE_LEFT, NEEDS_AE, NO_OWNER = "to owners", "AE has left (stays for Annie)", "needs an AE (stays for Annie)", "no owner"
TO_PARTNER = "to partner owner"
NOT_IN_CRM, SHARED, DO_NOT_TARGET, GONE_LINK = "not in the CRM", "shared name", "do not target", "linked to an account that's gone"
ON_ACCOUNT = (TO_OWNERS, TO_PARTNER, AE_LEFT, NEEDS_AE, NO_OWNER)


@dataclass
class Match:
    signal_id: Any
    company: str
    outcome: str
    account_id: Any = None
    account: str = ""
    ae: str = ""
    sdr: str = ""
    partner_ae: Any = None
    by_name: bool = False
    linked: bool = False


def read_links(path: str) -> dict[str, uuid.UUID]:
    """signal_company -> account_id, by normalized name. Rows with no account_id are skipped."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    return {normalize_name(row["signal_company"]): uuid.UUID(row["account_id"].strip()) for row in rows if (row.get("signal_company") or "").strip() and (row.get("account_id") or "").strip()}


async def find(session: Any, links: dict[str, uuid.UUID] | None = None, only: set[uuid.UUID] | None = None) -> list[Match]:
    """Every waiting signal's outcome, or just those in ``only`` (refile_account_alerts.py)."""
    picked = (_s.id.in_(only),) if only is not None else ()
    waiting = list((await session.scalars(select(_s).where(_s.triage == "unmatched", _s.source == "salesnav", *picked).order_by(_s.created_at))).all())
    accounts = await load_accounts(session)
    shared_domains = {key for key, hit in accounts.by_domain.items() if hit is None}
    shared_names = {key for key, hit in accounts.by_name.items() if hit is None}
    found = []
    links = links or {}
    for signal in waiting:
        linked_to = links.get(normalize_name(signal.company_name or ""))
        hit = accounts.by_id.get(linked_to) if linked_to else accounts.find(domain=signal.domain, company_url=signal.company_url, name=signal.company_name)
        company = signal.company_name or signal.domain or "Not named"
        if linked_to and hit is None:
            found.append(Match(signal.id, company, GONE_LINK, linked_to, linked=True))
            continue
        if hit is None:
            shared = _shared(signal, shared_domains, shared_names)
            found.append(Match(signal.id, company, SHARED if shared else NOT_IN_CRM))
            continue
        outcome = TO_OWNERS if hit.has_ae else AE_LEFT if hit.ae_left else NEEDS_AE if hit.owned else TO_PARTNER if hit.partner_ae else NO_OWNER
        found.append(Match(signal.id, company, outcome, hit.id, by_name=hit.by_name and not linked_to, linked=bool(linked_to), partner_ae=hit.partner_ae))
    ids = {item.account_id for item in found if item.account_id and item.outcome != GONE_LINK}
    excluded = await excluded_companies(session, ids)
    rows = {row.id: row for row in (await session.execute(select(AccountRecord.id, AccountRecord.name, AccountRecord.assigned_to_id, AccountRecord.sdr_id).where(AccountRecord.id.in_(ids)))).all()} if ids else {}
    people = {who for row in rows.values() for who in (row.assigned_to_id, row.sdr_id) if who} | {item.partner_ae for item in found if item.partner_ae}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people)))).tuples().all()) if people else {}
    for item in found:
        if item.account_id in excluded:
            item.outcome = DO_NOT_TARGET
        if item.account_id in rows:
            row = rows[item.account_id]
            item.account, item.ae, item.sdr = row.name, names.get(row.assigned_to_id or item.partner_ae, "Someone"), names.get(row.sdr_id, "Someone")
    return found


def _shared(signal: Any, domains: set[str], names: set[str]) -> bool:
    return bool({root_domain(signal.domain), root_domain(signal.company_url)} & domains) or normalize_name(signal.company_name or "") in names


async def apply(session: Any, found: list[Match]) -> int:
    now = utc_now_naive()
    moved = 0
    for account_id in {item.account_id for item in found if item.outcome in ON_ACCOUNT}:
        account = await session.get(AccountRecord, account_id)
        ids = [item.signal_id for item in found if item.account_id == account_id and item.outcome in ON_ACCOUNT]
        signals = list((await session.scalars(select(_s).where(_s.id.in_(ids), _s.triage == "unmatched").with_for_update())).all())
        for signal in signals:
            signal.company_id, signal.domain = account.id, account.domain
        # A confirmed link is a rule from now on: the account answers to that name too.
        _remember(account, {item.company for item in found if item.account_id == account_id and item.linked and item.outcome in ON_ACCOUNT})
        await triage.to_owners(session, account, signals, now)
        moved += len(signals)
    await session.commit()
    return moved


def _remember(account: AccountRecord, names: set[str]) -> None:
    known = list(account.alternative_names or [])
    seen = {normalize_name(name) for name in known}
    for name in sorted(names):
        if normalize_name(name) and normalize_name(name) not in seen:
            known.append(name)
            seen.add(normalize_name(name))
    if known != list(account.alternative_names or []):
        account.alternative_names = known


def report(found: list[Match], *, applied: bool) -> list[str]:
    counts = Counter(item.outcome for item in found)
    owned = [item for item in found if item.outcome == TO_OWNERS]
    partner = [item for item in found if item.outcome == TO_PARTNER]
    ae_left = [item for item in found if item.outcome == AE_LEFT]
    needs_ae = [item for item in found if item.outcome == NEEDS_AE]
    unowned = [item for item in found if item.outcome == NO_OWNER]
    placed = owned + partner + ae_left + needs_ae + unowned
    # One per name as matching sees it ("Coupa" and "Coupa Software" are the same).
    first: dict[tuple[str, str], tuple[str, str]] = {}
    for item in sorted(found, key=lambda item: item.company):
        if item.linked and item.outcome in ON_ACCOUNT:
            first.setdefault((normalize_name(item.company), item.account), (item.company, item.account))
    named = sorted(first.values())
    lines = [
        f"Signals waiting in Unmatched ({'applied' if applied else 'dry run, nothing changed'}): {len(found)}",
        *(f"  {outcome}: {counts[outcome]}" for outcome in (TO_OWNERS, TO_PARTNER, AE_LEFT, NEEDS_AE, NO_OWNER, NOT_IN_CRM, SHARED, DO_NOT_TARGET, GONE_LINK)),
        f"  By a confirmed link: {sum(item.linked for item in found)}, alternative names {'saved' if applied else 'to save'}: {len(named)}",
        *(f"    {company} → {account}" for company, account in named),
        f"  By name only (no domain), of every one placed on an account: {sum(item.by_name for item in placed)} of {len(placed)}",
        "  To owners, by AE:",
        *(f"    {ae}: {count}" for ae, count in sorted(Counter(item.ae for item in owned).items())),
        "  To partner owner, by partner AE (Partnerships' My day):",
        *(f"    {ae}: {account}, {count} signal{'s' if count != 1 else ''}" for (ae, account), count in sorted(Counter((item.ae, item.account) for item in partner).items())),
        "  AE has left, by account (Annie assigns a new AE):",
        *(f"    {account} (was {ae}): {count} signal{'s' if count != 1 else ''}" for (account, ae), count in sorted(Counter((item.account, item.ae) for item in ae_left).items())),
        "  Needs an AE, by account (its SDR is nudged; Annie assigns the AE):",
        *(f"    {account} (SDR {sdr}): {count} signal{'s' if count != 1 else ''}" for (account, sdr), count in sorted(Counter((item.account, item.sdr) for item in needs_ae).items())),
        "  No owner, by account (for Rakesh):",
        *(f"    {account}: {count} signal{'s' if count != 1 else ''}{' (by name only)' if all(item.by_name for item in unowned if item.account == account) else ''}"
          for account, count in sorted(Counter(item.account for item in unowned).items())),
    ]  # fmt: skip
    return lines


async def run(session: Any, *, apply_it: bool, links: dict[str, uuid.UUID] | None = None) -> tuple[list[Match], list[str]]:
    found = await find(session, links)
    if apply_it:
        await apply(session, found)
    return found, report(found, applied=apply_it)


async def main(apply_it: bool, links_path: str | None) -> None:
    links = read_links(links_path) if links_path else None
    async with get_session_factory()() as session:
        _, lines = await run(session, apply_it=apply_it, links=links)
        if not apply_it:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report only, changing nothing. The default.")
    mode.add_argument("--apply", action="store_true", help="Move them, and print what was done.")
    parser.add_argument("--links", metavar="FILE", help="CSV of signal_company,account_id: matches a person confirmed. Saved as alternative names on --apply.")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.links))
