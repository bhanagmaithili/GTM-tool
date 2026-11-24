"""The apply loops of the Crustdata backfill: batches of 25, a ceiling, a live balance check, a journal with prior values, resume, and the stop rules. Used by crustdata_backfill.

Every batch first checks: the credits this run may still spend (--ceiling, against the worst case of the batch) and the account's live balance (a free call). It stops, and says why, on: out of credits (402),
errors on more than 5 or 20% of a batch's lookups, or (people) more than 40% of lookups coming back as a different person. Nothing is overwritten that a person set; every write has a journal line with the
values before it, so ``undo_crustdata_backfill`` can put them back.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select

from gtm.integrations.crustdata import CrustdataClient, CrustdataError
from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts import motion_rule
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import crustdata_accounts, crustdata_fill, crustdata_gap as gap
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.intent import crustdata_signals
from gtm.modules.prospecting.crustdata_company import CrustdataSource, clean_domain
from gtm.modules.prospecting.crustdata_people import CrustdataPeople
from gtm.modules.prospecting.sources import ProviderUnavailable, normalize_domain
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.db import get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive
from gtm.tools import crustdata_journal as journal
from gtm.tools.crustdata_limits import Ledger
from gtm.tools.crustdata_tiers import AccountFacts, PersonFacts, account_cost, person_cost

ACCOUNT_PRIOR = ("industry", "employee_count", "headquarters", "description", "funding_stage", "tech_stack", "arr_estimate", "motion")
PERSON_PRIOR = ("linkedin_url", "title", "email", "email_verified", "email_status", "phone", "phone_source")
ClientFactory = Callable[[str], CrustdataClient]
MAX_PER_ACCOUNT = 5.0  # a company call (2) with technographics (2) is 4: a batch that really costs more than 5 an account stops the run


async def _start(started_by: str, path: str | None) -> tuple[uuid.UUID, str]:
    async with get_session_factory()() as session:
        user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == started_by.lower()))
        if user is None:
            raise SystemExit(f"No user with the email {started_by}.")
        key = await crustdata_fill.saved_key(session)
        if not key:
            raise SystemExit("No Crustdata API key is saved: enter it on Settings > Integrations first.")
        return user.id, key


async def _balance(client: CrustdataClient) -> float | None:
    try:
        credits = ((await client.balance()).data or {}).get("account", {}).get("credits")
    except CrustdataError:
        return None
    return float(credits) if isinstance(credits, int | float) and not isinstance(credits, bool) else None


def _chunks(rows: list[Any], size: int) -> list[list[Any]]:
    return [rows[i : i + size] for i in range(0, len(rows), size)]


def _balance_short(balance: float | None, worst: float) -> str | None:
    if balance is not None and balance < worst:
        return f"Crustdata's balance is {balance:g}, under the {worst:g} the next batch could cost"
    return None


async def _gate(ledger: Ledger, client: CrustdataClient, worst: float) -> str | None:
    """Set the batch's worst case aside in the shared ledger and check the live balance; None means go. A refusal gives the credits back."""
    balance = await _balance(client)
    ledger.observe_balance(balance)
    if why := ledger.reserve(worst):
        return why
    if why := _balance_short(balance, worst):
        ledger.settle(worst, 0.0)
        return why
    return None


async def apply_accounts(tiers: dict[str, list[AccountFacts]], order: list[str], *, size: int, ceiling: float, started_by: str, path: str | None, make_client: ClientFactory = CrustdataClient, technographics: bool = False, ledger: Ledger | None = None, client: CrustdataClient | None = None, first_batch: int = 5) -> int:
    """Ask Crustdata for each account (25 domains a request), write what comes back, a motion where there is none (Sales only), and the intent signals. Returns 0 on a clean stop or finish, 1 on an error stop."""
    user_id, key = await _start(started_by, path)
    client = client or make_client(key)
    ledger = ledger or Ledger(ceiling)
    source = CrustdataSource(client, technographics=technographics)
    done = journal.done_ids(path) if path else set()
    started_any = bool(done)  # a resumed run has had its small first batch
    journal.write(path, {"event": "start", "kind": "accounts", "tiers": {t: len(tiers[t]) for t in order}, "ceiling": ledger.ceiling, "by": started_by, "balance": await _balance(client)})
    for tier in order:
        todo = [f for f in tiers[tier] if str(f.id) not in done]
        if not started_any and todo and first_batch < size:
            batches = [todo[:first_batch], *_chunks(todo[first_batch:], size)]  # the run's very first batch is small: the real cost per account is seen before the rest goes
        else:
            batches = _chunks(todo, size)
        started_any = started_any or bool(todo)
        for number, batch in enumerate(batches, 1):
            worst = len(batch) * account_cost(technographics)
            if why := await _gate(ledger, client, worst):
                journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": why})
                return 0
            before = source.spent
            try:
                found = await source.enrich_many([f.domain for f in batch])
            except ProviderUnavailable as error:
                ledger.settle(worst, source.spent - before)
                if "out of credits" in str(error):
                    ledger.halt(str(error))
                journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": str(error)})
                return 1
            matched = sum(1 for f in batch if found.get(clean_domain(f.domain) or ""))
            refused = {f.domain: ("malformed domain" if clean_domain(f.domain) is None else "Crustdata refused this domain") for f in batch if clean_domain(f.domain) is None or clean_domain(f.domain) in source.refused}
            share = (source.spent - before) / matched if matched else 0.0
            errors = 0
            async with get_session_factory()() as session:
                for f in batch:
                    try:
                        async with session.begin_nested():
                            line = await _write_account(session, f, found.get(clean_domain(f.domain) or ""), user_id, share, refused.get(f.domain))
                    except Exception as error:  # noqa: BLE001 - one account's failure is a line, never the batch
                        errors += 1
                        line = {"outcome": "error", "why": type(error).__name__}
                    journal.write(path, {"event": "unit", "kind": "account", "tier": tier, "id": str(f.id), "domain": f.domain, **line})
                await session.commit()
            ledger.settle(worst, source.spent - before)
            ledger.observe_balance(await _balance(client))
            per_account = (source.spent - before) / matched if matched else 0.0
            journal.write(path, {"event": "batch", "tier": tier, "batch": number, "accounts": len(batch), "matched": matched, "refused": sorted(refused), "credits": round(source.spent - before, 2), "per_account": round(per_account, 2), "credits_reported": source.reported, "spent_total": round(ledger.spent, 2)})
            if per_account > MAX_PER_ACCOUNT:
                journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": f"the real cost was {per_account:.2f} credits an account, over the {MAX_PER_ACCOUNT:g} this run was planned on (worst case {account_cost(technographics):g})"})
                return 1
            if errors > journal.MAX_ERRORS or errors / len(batch) > journal.MAX_ERROR_SHARE:
                journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": f"{errors} of {len(batch)} accounts failed to write"})
                return 1
    journal.write(path, {"event": "done", "credits": round(source.spent, 2)})
    return 0


async def _write_account(session: Any, f: AccountFacts, facts: Any, user_id: uuid.UUID, share: float, refused: str | None = None) -> dict[str, Any]:
    company = await session.get(AccountRecord, f.id)
    if company is None:
        return {"outcome": "gone"}
    now = utc_now_naive()
    prior = {name: (str(v) if name == "arr_estimate" and (v := getattr(company, name)) is not None else getattr(company, name)) for name in ACCOUNT_PRIOR}
    if facts is None:
        stamp = {"matched": False, "fetched_at": now.isoformat() + "Z", **({"refused": True, "reason": refused} if refused else {})}  # a refused domain is stamped too, so RECHECK holds it back
        company.enrichment_sources = {**(company.enrichment_sources or {}), "crustdata": stamp}
        crustdata_accounts.record_none(session, now, by=user_id, reason=refused or "Crustdata had no company for this domain")
        return {"outcome": "refused" if refused else "none", "prior": prior, **({"reason": refused} if refused else {})}
    changed = await crustdata_accounts.write_company(session, f.id, facts, now=now, credits=share, by=user_id)
    note, motion = "", None
    if f.partner:
        note = "partner account: data written, no Sales motion set"
    else:
        revenue = company.arr_estimate
        funding = (facts.raw.get("funding") or {}).get("total_investment_usd") if isinstance(facts.raw.get("funding"), dict) else None
        offered, _ = motion_rule.from_numbers(company.employee_count, float(revenue) if revenue is not None else None, float(funding) if funding is not None else None)
        change, note = await account_motion.fill_if_empty(session, company, offered=offered, by=user_id, why="Crustdata", how="Filled from", offered_as="its Crustdata numbers")
        motion = change.after if change is not None else None
    signals = await crustdata_signals.write_signals(session, clean_domain(company.domain) or normalize_domain(company.domain), facts.raw, now, company.id)
    return {"outcome": "found", "changed": changed, "motion_set": motion, "note": note, "signals": [str(s) for s in signals], "prior": prior}


async def apply_people(rows: list[tuple[PersonFacts, set[str]]], tier: str, *, size: int, ceiling: float, started_by: str, path: str | None, force: bool = False, pause: float = 0.0, make_client: ClientFactory = CrustdataClient, ledger: Ledger | None = None, client: CrustdataClient | None = None) -> tuple[int, float]:
    """Gap-fill the people of one tier: 25 to a batch, person enrich in one request for the batch, those without a LinkedIn address found first (crustdata_gap). Returns (exit code, credits this call spent)."""
    user_id, key = await _start(started_by, path)
    client = client or make_client(key)
    ledger = ledger or Ledger(ceiling)
    source = CrustdataPeople(client)
    done = journal.done_ids(path) if path else set()
    todo = [(f, w) for f, w in rows if str(f.id) not in done]
    journal.write(path, {"event": "start", "kind": "prospects", "tier": tier, "people": len(todo), "ceiling": ledger.ceiling, "by": started_by, "balance": await _balance(client)})
    for number, batch in enumerate(_chunks(todo, size), 1):
        worst = sum(person_cost(f, w) for f, w in batch)
        if why := await _gate(ledger, client, worst):
            journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": why})
            return 0, source.spent
        before, started = source.spent, utc_now_naive()
        async with get_session_factory()() as session:
            priors = {}
            for f, _ in batch:
                person = await session.get(ProspectRecord, f.id)
                priors[f.id] = {name: getattr(person, name) for name in PERSON_PRIOR} if person is not None else {}
            changed = await gap.gap_fill_batch(session, [(f.id, w) for f, w in batch], utc_now_naive(), source=source, by=user_id, reason=f"backfill {tier}")
            await session.commit()
            rows_now = (await session.execute(select(ProviderCallRecord.contact_id, ProviderCallRecord.outcome).where(ProviderCallRecord.provider == "crustdata", ProviderCallRecord.at >= started, ProviderCallRecord.field == gap.PROFILE, ProviderCallRecord.contact_id.in_([f.id for f, _ in batch])))).all()
        outcome_of = {cid: outcome for cid, outcome in rows_now}
        for f, wanted in batch:
            failed = outcome_of.get(f.id) in ("error", "out_of_credits")
            journal.write(path, {"event": "unit", "kind": "prospect", "tier": tier, "id": str(f.id), "wanted": sorted(wanted), "changed": changed.get(f.id, []), "prior": priors[f.id], "outcome": outcome_of.get(f.id), "errored": failed})  # an errored unit is not 'done': a resume asks again
        outcomes = list(outcome_of.values())
        calls, errors, mismatches = len(outcomes), sum(1 for o in outcomes if o in ("error", "out_of_credits")), sum(1 for o in outcomes if o == "mismatch")
        ledger.settle(worst, source.spent - before)
        journal.write(path, {"event": "batch", "tier": tier, "batch": number, "people": len(batch), "calls": calls, "errors": errors, "mismatches": mismatches, "credits": round(source.spent - before, 2), "spent_total": round(ledger.spent, 2)})
        broke = source.out_of_credits or "out_of_credits" in outcomes
        if why := journal.stop_reason(calls, errors, mismatches, broke):
            if broke:
                ledger.halt(why)
            journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": why})
            return 1, source.spent
    journal.write(path, {"event": "done", "tier": tier, "credits": round(source.spent, 2)})
    return 0, source.spent
