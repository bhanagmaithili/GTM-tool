"""The Signado webhook (spec 14.4): LinkedIn topic and competitor listening.

The spec describes what each lead holds but not its keys, so the names below are generous until Signado's payload is confirmed.
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.repo import find_by_domains
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.watchtower.matching import ContactHit, clip, contacts_by_person, excluded_companies, load_watched, person_key, trigger_watch, web_url
from gtm.modules.watchtower.vocabulary import COMPETITORS, PAIN_KEYWORDS
from gtm.platform.config import get_settings

_s = IntentSignalRecord
# Written out, as a bound value stops matching the partial index once Postgres caches the plan, around the sixth lead.
_ONE_EACH = text("source = 'signado'")
_ALIASES: dict[str, tuple[str, ...]] = {
    "id": ("id", "lead_id", "event_id"),
    "person": ("person", "person_name", "name", "full_name", "lead_name"),
    "person_url": ("linkedin_url", "person_url", "profile_url", "person_linkedin_url", "linkedin"),
    "title": ("title", "job_title", "position", "headline"),
    "company": ("company", "company_name", "organization", "organisation"),
    "domain": ("domain", "company_domain", "website", "company_website"),
    "engagement": ("engagement_type", "engagement", "interaction", "action", "type"),
    "monitor": ("monitor", "monitored_source", "source_name", "source", "keyword", "competitor", "creator"),
    "monitor_type": ("monitor_type", "source_type"),
    "text": ("post_text", "snippet", "post_snippet", "text", "content", "comment"),
    "post_url": ("post_url", "url", "source_url", "link"),
    "date": ("date", "engaged_at", "occurred_at", "created_at", "timestamp"),
}  # fmt: skip


def authorized(secret: str | None) -> bool:
    """Whether a request carries the shared secret. With none configured, nothing does."""
    expected = get_settings().signado_webhook_secret
    return bool(expected and secret) and hmac.compare_digest(expected.encode(), (secret or "").encode())


def leads_of(body: Any) -> list[dict[str, Any]]:
    """One lead, a list of them, or either inside an envelope."""
    if isinstance(body, dict):
        for key in ("leads", "data", "items", "results"):
            if isinstance(body.get(key), (list, dict)):
                return leads_of(body[key])
        return [body]
    return [lead for lead in body if isinstance(lead, dict)] if isinstance(body, list) else []


def read_lead(lead: dict[str, Any]) -> dict[str, Any]:
    return {field: next((lead[name] for name in names if lead.get(name) not in (None, "")), None) for field, names in _ALIASES.items()}


def engagement_of(value: object) -> str:
    text = str(value or "").lower()
    if "comment" in text:
        return "comment"
    if "react" in text or "like" in text:
        return "reaction"
    return "post" if "post" in text else "other"


def strength_of(engagement: str, monitor: str | None, monitor_type: str | None, text: str | None, *, at_watched: bool) -> str:
    """A comment on a competitor's post, or a pain-keyword post, from someone at a watched company is strong. A reaction never is."""
    if engagement == "reaction" or not at_watched:
        return "medium"
    on_competitor = str(monitor_type or "").lower() == "competitor" or any(name in str(monitor or "").lower() for name in COMPETITORS)
    has_pain = PAIN_KEYWORDS.search(" ".join(part for part in (text, monitor) if part)) is not None
    return "strong" if (engagement == "comment" and on_competitor) or (engagement in ("post", "comment") and has_pain) else "medium"


def _key_of(fields: dict[str, Any], engagement: str) -> str:
    if fields["id"]:
        return f"id:{str(fields['id'])[:200]}"
    return "derived:" + hashlib.sha256("|".join(str(part or "") for part in (fields["person_url"] or fields["person"], fields["post_url"], engagement, fields["date"] if not fields["post_url"] else "")).encode()).hexdigest()


async def _crm_company(session: AsyncSession, domain: str, name: str | None) -> uuid.UUID | None:
    if domain and (found := (await find_by_domains(session, [domain])).get(domain)):
        return found
    if not name:
        return None
    return await session.scalar(select(AccountRecord.id).where(func.lower(AccountRecord.name) == name.strip().lower(), AccountRecord.deleted_at.is_(None)).limit(1))


async def take_in(session: AsyncSession, body: Any, now: datetime) -> dict[str, int]:
    """Each lead is kept once. People at companies we don't watch wait for Annie: they never go to research by themselves."""
    tally = {"received": 0, "stored": 0, "duplicates": 0, "candidates": 0, "ignored": 0, "triggered": 0}
    leads = [read_lead(lead) for lead in leads_of(body)]
    tally["received"] = len(leads)
    contacts = await contacts_by_person(session, {key for fields in leads if (key := person_key(str(fields["person_url"] or "")))})
    watched = await load_watched(session)
    for fields in leads:
        domain = root_domain(fields["domain"])
        hit: ContactHit | None = contacts.get(person_key(str(fields["person_url"] or "")) or "")
        watch: IntentWatchRecord | None = watched.find(domain=domain or None, name=clip(fields["company"])) or (watched.of_company(hit.company_id, hit.domain) if hit else None)
        company_id = (watch.company_id if watch else None) or (hit.company_id if hit else None) or await _crm_company(session, domain, clip(fields["company"]))
        if company_id and await excluded_companies(session, {company_id}):
            tally["ignored"] += 1
            continue
        engagement = engagement_of(fields["engagement"])
        monitor, text = clip(fields["monitor"]), clip(fields["text"], 4000)
        strength = strength_of(engagement, monitor, clip(fields["monitor_type"]), text, at_watched=watch is not None)
        triage = None if watch is not None else "candidate"
        # Signado listens to everyone, but a client is only checked when a champion moves (spec 15.1).
        triggers = watch is not None and strength == "strong" and watch.segment != "client"
        inserted = await session.execute(insert(_s).values(
            id=uuid.uuid4(), domain=(watch.domain if watch else domain) or None, deal_id=watch.deal_id if watch else None, sourcing_account_id=watch.sourcing_account_id if watch else None, source="signado", polarity="positive", type=engagement,
            detail=text, date=clip(fields["date"], 40) or now.date().isoformat(), source_url=web_url(fields["post_url"]), strength=strength, is_trigger=triggers, contact_id=hit.id if hit else None, company_id=company_id, signal_key=_key_of(fields, engagement),
            person=clip(fields["person"]), person_url=web_url(fields["person_url"]), title=clip(fields["title"]), company_name=clip(fields["company"]), monitor=monitor, captured_at=now, triage=triage, created_at=now,
        ).on_conflict_do_nothing(index_elements=["signal_key"], index_where=_ONE_EACH))  # fmt: skip
        if not inserted.rowcount:
            tally["duplicates"] += 1
            continue
        tally["stored"] += 1
        tally["candidates"] += 1 if triage else 0
        if triggers and watch is not None:
            trigger_watch(watch, "signado", now)
            tally["triggered"] += 1
    await session.commit()
    return tally
