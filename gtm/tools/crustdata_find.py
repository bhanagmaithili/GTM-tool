"""Track F of the Crustdata backfill: find people for accounts that have 3 or fewer prospects, up to 5 each, and add them as prospects.

Per account: the titles (the account's own research personas, else its motion's defaults: gtm/modules/enrichment/crustdata_personas.py), one people search by company domain and those titles, the
people already at the account dropped (same LinkedIn address, email, or first and last name), the first ones that are left kept up to the slots missing, the people created from the search result itself (name, title, seniority, LinkedIn address) and, with ``with_email`` (the default), enriched with person enrich's contact field (2 credits: business email, and a phone when held; unverified) or, without it, enriched (1 credit) only when the result lacks a title, and the people created through the existing prospect-creation path (prospects.commands.create_prospects, source ``crustdata``): owners follow the account, no sequence
enrollment, nothing is sent. The account is stamped so it isn't looked up again inside RECHECK days. The undo removes the people a run created, if nobody has touched them since.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import crustdata_accounts, crustdata_personas, identity, providers
from gtm.modules.prospecting.crustdata_people import CrustdataPeople, facts_from_crustdata
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from gtm.tools import crustdata_apply as apply
from gtm.tools import crustdata_journal as journal
from gtm.tools import crustdata_tiers as tiers
from gtm.tools.crustdata_limits import Ledger

FIELD = "find"


def _name_key(first: str | None, last: str | None) -> str:
    return f"{(first or '').strip().lower()} {(last or '').strip().lower()}"


async def _known(session: Any, account_id: uuid.UUID) -> tuple[list[str], set[str], set[str]]:
    rows = (await session.execute(select(ProspectRecord.linkedin_url, ProspectRecord.email, ProspectRecord.first_name, ProspectRecord.last_name).where(ProspectRecord.company_id == account_id))).all()
    urls = [commands.normalize_linkedin(u) for u, *_ in rows if u]
    return [u for u in urls if u], {(e or "").strip().lower() for _, e, *_ in rows if e}, {_name_key(f, l) for *_, f, l in rows}


def keep_new(candidates: list[Any], urls: list[str], emails: set[str], names: set[str], slots: int) -> list[Any]:
    """The candidates not already at the account (and not repeated among themselves), at most ``slots`` of them, in the order Crustdata ranked them."""
    kept: list[Any] = []
    for person in candidates:
        try:
            url = commands.normalize_linkedin(person.linkedin_url)
        except Exception:  # noqa: BLE001 - an address that can't be normalised is not a person to add
            continue
        key = _name_key(person.first_name, person.last_name)
        if not url or any(commands.same_linkedin(url, known) for known in urls) or key in names:
            continue
        urls.append(url)
        names.add(key)
        kept.append(person)
        if len(kept) >= slots:
            break
    return kept


async def apply_find(plan: dict[str, list[tiers.AccountFacts]], order: list[str], *, size: int, ceiling: float, started_by: str, path: str | None, with_email: bool = True,
                     make_client: apply.ClientFactory = CrustdataClient, ledger: Ledger | None = None, client: CrustdataClient | None = None) -> int:
    """Run track F over the chosen tiers. Returns 0 on a clean stop or finish, 1 on an error stop."""
    user_id, key = await apply._start(started_by, path)
    client = client or make_client(key)
    ledger = ledger or Ledger(ceiling)
    source = CrustdataPeople(client)
    done = journal.done_ids(path) if path else set()
    journal.write(path, {"event": "start", "kind": "find", "tiers": {t: len(plan[t]) for t in order}, "ceiling": ledger.ceiling, "by": started_by})
    async with apply.get_session_factory()() as session:
        user = await session.get(apply.UserRecord, user_id)
        actor = Actor(user_id=user.id, email=user.email, name=user.name, role=user.role)
    for tier in order:
        for number, batch in enumerate(apply._chunks([f for f in plan[tier] if str(f.id) not in done], size), 1):
            worst = sum(tiers.find_cost(f, with_email) for f in batch)
            if why := await apply._gate(ledger, client, worst):
                journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": why})
                return 0
            before, errors, created_total = source.spent, 0, 0
            for f in batch:
                spent_here = source.spent
                try:
                    async with apply.get_session_factory()() as session:
                        line = await _find_one(session, source, actor, f, with_email)
                except ProviderUnavailable as error:
                    errors += 1
                    line = {"outcome": "error", "why": str(error)[:200]}
                    if source.out_of_credits:
                        ledger.halt(str(error))
                except Exception as error:  # noqa: BLE001 - one account's failure is a line, never the run
                    errors += 1
                    line = {"outcome": "error", "why": type(error).__name__}
                created_total += len(line.get("created", []))
                async with apply.get_session_factory()() as session:
                    await _log(session, f, line, source.spent - spent_here, user_id)
                    await session.commit()
                journal.write(path, {"event": "unit", "kind": "find", "tier": tier, "id": str(f.id), "domain": f.domain, **line})
                if ledger.halted:
                    break
            ledger.settle(worst, source.spent - before)
            journal.write(path, {"event": "batch", "tier": tier, "batch": number, "accounts": len(batch), "created": created_total, "errors": errors, "credits": round(source.spent - before, 2), "spent_total": round(ledger.spent, 2)})
            if why := journal.stop_reason(len(batch), errors, 0, bool(ledger.halted)):
                journal.write(path, {"event": "stopped", "tier": tier, "batch": number, "why": why})
                return 1
    journal.write(path, {"event": "done", "kind": "find", "credits": round(source.spent, 2)})
    return 0


async def _find_one(session: Any, source: CrustdataPeople, actor: Actor, f: tiers.AccountFacts, with_email: bool = True) -> dict[str, Any]:
    account = await session.get(AccountRecord, f.id)
    if account is None:
        return {"outcome": "gone"}
    count = await session.scalar(select(func.count()).select_from(ProspectRecord).where(ProspectRecord.company_id == f.id)) or 0
    slots = max(0, crustdata_personas.TARGET_PER_ACCOUNT - int(count))  # the count now, not the snapshot's
    if not slots:
        return {"outcome": "full", "created": []}
    titles, whence = crustdata_personas.titles_for(f.personas, f.motion)
    found = await source.find_people(f.domain, titles, min(25, max(slots, slots * tiers.FIND_LIMIT_FACTOR)))
    urls, emails, names = await _known(session, f.id)
    chosen = keep_new(found, urls, emails, names, slots)
    # The search result already carries name, title, seniority and LinkedIn address. With ``with_email`` (the default) every person is enriched with the contact field (2 credits: profile + business email, and a phone when
    # Crustdata holds one); without it, person enrich (1 credit) is bought only for a person whose result lacks a title.
    lacking = [p.linkedin_url for p in chosen] if with_email else [p.linkedin_url for p in chosen if not p.title]
    answers = await source.enrich_profiles(lacking, contact=with_email) if lacking else {}
    people = []
    for person in chosen:
        data = answers.get(person.linkedin_url)
        richer = facts_from_crustdata(data) if data else None
        email = richer.email if richer and richer.email and identity.email_kind(richer.email, (person.first_name, person.last_name), (person.first_name, person.last_name)) != "role" else None  # a role address (info@) is never written
        people.append(type(person)(**{**person.__dict__, "title": person.title or (richer.title if richer else None), "seniority": person.seniority or (richer.seniority if richer else None), "email": email, "email_verified": False, "phone": richer.phone if richer else None}))
    created, _skipped = await commands.create_prospects(session, actor, account, people, source="crustdata") if people else ([], 0)
    account.enrichment_sources = {**(account.enrichment_sources or {}), "crustdata_find": {"fetched_at": utc_now_naive().isoformat() + "Z", "found": len(found), "created": len(created), "titles_from": whence}}
    return {"outcome": "found" if created else "none", "created": [str(i) for i in created], "candidates": len(found), "titles_from": whence}


async def _log(session: Any, f: tiers.AccountFacts, line: dict[str, Any], credits: float, user_id: uuid.UUID) -> None:
    import math

    outcome = {"found": "found", "none": "none", "error": "out_of_credits" if "out of credits" in str(line.get("why", "")) else "error"}.get(line["outcome"])
    if outcome is None:
        return
    providers.record(session, crustdata_accounts.PROVIDER, FIELD, None, outcome, utc_now_naive(), credits=math.ceil(credits - 1e-9) if credits > 0 else 0, reason=(line.get("why") or f"{len(line.get('created', []))} people added")[:300], by=user_id, estimated=False)
