"""Taking in what the extension read from Sales Navigator (spec 14.2)."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.linkedin_watch import salesnav_items
from gtm.modules.watchtower.accounts_match import Accounts, load_accounts
from gtm.modules.watchtower import nudges
from gtm.modules.watchtower.account_alerts import as_account_alert
from gtm.modules.watchtower.config import ensure_person, is_enabled_for
from gtm.modules.watchtower.matching import ContactHit, clip, contacts_by_person, excluded_companies, load_watched, person_key, trigger_watch, web_url, when
from gtm.modules.watchtower.models import SalesNavRunRecord
from gtm.modules.watchtower.schemas import IncomingSignal, SignalsBody, SignalsResult
from gtm.modules.watchtower.vocabulary import CHAMPION_MOVES, NEGATIVE_TYPES, PAIN_KEYWORDS, SIGNAL_TYPES, STRONG_TYPES

_s = IntentSignalRecord
# Written out, as a bound value stops matching the partial index once Postgres caches the plan, around the sixth signal.
_ONE_PER_AE = text("source = 'salesnav'")


def strength_of(signal_type: str, text: str | None) -> str:
    if signal_type == "profile_view":
        return "weak"
    if signal_type in STRONG_TYPES or (signal_type == "post" and PAIN_KEYWORDS.search(text or "")):
        return "strong"
    return "medium"


def trigger_for(watch: IntentWatchRecord | None, signal_type: str, strength: str, contact_id: uuid.UUID | None) -> str | None:
    """A strong signal gets the account checked tonight. A client is only checked when someone we know there moves on (spec 15.1)."""
    if watch is None:
        return None
    if watch.segment == "client":
        return "champion_moved" if signal_type in CHAMPION_MOVES and contact_id else None
    return "salesnav" if strength == "strong" else None


def _key_of(signal: IncomingSignal) -> str:
    """Sales Navigator's alert ID, which is stable. Should one ever be missing, the alert's own content stands in."""
    if signal.key and signal.key.strip():
        return signal.key.strip()[:300]
    return "derived:" + hashlib.sha256("|".join(str(part or "") for part in (signal.type, signal.person_url, signal.company, signal.post_url, signal.detail, signal.headline)).encode()).hexdigest()


POST_URL_SOURCES = ("link", "id")


def _source_of(signal: IncomingSignal) -> str | None:
    return signal.post_url_source if signal.post_url_source in POST_URL_SOURCES and web_url(signal.post_url) else None


async def _fill_post_url(session: AsyncSession, where: tuple[Any, ...], signal: IncomingSignal) -> None:
    """The same alert read again, now with its post address: fill it in where the first read had none, never replace one that's there."""
    url = web_url(signal.post_url)
    if url is None:
        return
    row = await session.scalar(select(_s).where(*where, _s.source_url.is_(None)).limit(1).execution_options(populate_existing=True))
    if row is not None:
        row.source_url = url
        row.extra = {**(row.extra or {}), **({"post_url_source": _source_of(signal)} if _source_of(signal) else {})}


async def take_in(session: AsyncSession, user_id: uuid.UUID, body: SignalsBody, client: str | None, now: datetime) -> SignalsResult:
    """Identity comes from the caller's token, never from the body. Each signal is kept once per account, by its key, whoever
    captured it, and once per rep where there's no account yet. One someone can engage with is in both the AE's and the SDR's
    Engage on LinkedIn (spec 48.6)."""
    result = SignalsResult(received=len(body.signals))
    if not await is_enabled_for(session, user_id):
        await session.commit()
        return result.model_copy(update={"disabled": True})
    contacts = await contacts_by_person(session, {key for signal in body.signals if (key := person_key(signal.person_url))})
    watched = await load_watched(session)
    excluded = await excluded_companies(session, {hit.company_id for hit in contacts.values()})
    accounts: Accounts | None = None
    for sent in body.signals:
        # Its key from the alert as sent, so a resent one is still the same alert.
        key = _key_of(sent)
        signal = as_account_alert(sent)
        alerted = signal is not sent
        hit: ContactHit | None = contacts.get(person_key(signal.person_url) or "")
        if hit is not None and hit.company_id in excluded:
            result.ignored += 1
            continue
        watch = watched.of_company(hit.company_id, hit.domain) if hit else watched.find(company_url=signal.company_url, name=signal.company)
        account = None
        if hit is None and watch is None:
            # Any account we have: one with an AE goes to its AE and SDR. One with no AE waits on the list with its account named, for
            # Annie to assign one (Rakesh, 5 Nov); an SDR it has still gets the My day nudge. One only Partnerships works goes to its partner AE.
            accounts = accounts or await load_accounts(session)
            account = accounts.find(company_url=signal.company_url, name=signal.company)
            if account is not None and await excluded_companies(session, {account.id}):
                result.ignored += 1
                continue
        domain = (hit.domain if hit else None) or (watch.domain if watch else None) or (account.domain if account else None)
        company_id = hit.company_id if hit else (watch.company_id if watch else None) or (account.id if account else None)
        # An account only Partnerships works goes to its partner AE (Rakesh, 5 Nov).
        triage = None if hit is not None or watch is not None or (account is not None and (account.has_ae or account.partner_ae)) else "unmatched"
        signal_type = signal.type if signal.type in SIGNAL_TYPES else "other"
        detail = clip(signal.detail, 4000) or clip(signal.headline, 4000)
        strength = strength_of(signal_type, " ".join(part for part in (signal.detail, signal.headline) if part))
        reason = trigger_for(watch, signal_type, strength, hit.id if hit else None)
        captured = when(signal.captured_at, now)
        # The SDR and the AE may both have read it: the account's timeline has it once (spec 48.6).
        if company_id is not None and await session.scalar(select(_s.id).where(_s.source == "salesnav", _s.signal_key == key, _s.company_id == company_id).limit(1)):
            await _fill_post_url(session, (_s.source == "salesnav", _s.signal_key == key, _s.company_id == company_id), signal)
            result.duplicates += 1
            continue
        values: dict[str, Any] = {
            "id": uuid.uuid4(), "domain": domain or None, "deal_id": watch.deal_id if watch else None, "sourcing_account_id": watch.sourcing_account_id if watch else None, "source": "salesnav", "polarity": "negative" if signal_type in NEGATIVE_TYPES else "positive",
            "type": signal_type, "detail": detail, "date": captured.date().isoformat(), "source_url": web_url(signal.post_url), "strength": strength, "is_trigger": reason is not None, "contact_id": hit.id if hit else None, "company_id": company_id, "ae_user_id": user_id,
            "signal_key": key, "person": clip(signal.person), "person_url": web_url(signal.person_url), "title": clip(signal.title), "headline": clip(signal.headline, 1000), "company_name": clip(signal.company), "company_url": web_url(signal.company_url),
            "salesnav_type": clip(signal.salesnav_type, 100), "kind": clip(signal.kind, 20), "time_text": clip(signal.time_text, 100), "captured_at": captured, "triage": triage, "created_at": now,
            "extra": {"post_url_source": _source_of(signal)} if _source_of(signal) else None,
        }  # fmt: skip
        inserted = await session.execute(insert(_s).values(**values).on_conflict_do_nothing(index_elements=["ae_user_id", "signal_key"], index_where=_ONE_PER_AE))
        if not inserted.rowcount:
            await _fill_post_url(session, (_s.source == "salesnav", _s.ae_user_id == user_id, _s.signal_key == key), signal)
            result.duplicates += 1
            continue
        result.stored += 1
        result.unmatched += 1 if triage else 0
        if company_id is not None:
            await salesnav_items.make(
                session, signal_id=values["id"], signal_type=signal_type, company_id=company_id, person=values["person"], person_url=values["person_url"],
                post_url=values["source_url"], detail=detail, strength=strength, now=now, account_alert=alerted, company_url=values["company_url"],
            )  # fmt: skip
            if triage is None or (account is not None and account.owned):
                await nudges.nudge(session, company_id, signal_id=values["id"], signal_type=signal_type, person=values["person"], detail=detail, strength=strength, now=now)
        if reason is not None and watch is not None:
            trigger_watch(watch, reason, now)
            result.triggered += 1
    person = await ensure_person(session, user_id)
    person.last_sync_at, person.updated_at = now, now
    if client:
        person.last_client = client[:100]
    run_id = clip(body.run_id, 200) or now.isoformat()
    run = insert(SalesNavRunRecord).values(id=uuid.uuid4(), ae_user_id=user_id, run_id=run_id, client=clip(client, 100), alerts_read=result.received, signals_stored=result.stored, duplicates=result.duplicates, unmatched=result.unmatched, started_at=now, last_at=now)
    # A sync can post in several parts: they add up.
    await session.execute(run.on_conflict_do_update(
        index_elements=["ae_user_id", "run_id"],
        set_={
            "alerts_read": SalesNavRunRecord.alerts_read + run.excluded.alerts_read, "signals_stored": SalesNavRunRecord.signals_stored + run.excluded.signals_stored,
            "duplicates": SalesNavRunRecord.duplicates + run.excluded.duplicates, "unmatched": SalesNavRunRecord.unmatched + run.excluded.unmatched, "last_at": now,
        },
    ))  # fmt: skip
    await session.commit()
    return result
