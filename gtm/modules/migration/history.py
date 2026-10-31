"""M4 (spec 31.6), the reading half: Instantly's leads and emails become activities on the right contact. It only reads from Instantly.

Long, and it comes back to where it stopped: job.cursor holds the stage, the campaign and the page, and each page commits.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from gtm.modules.migration import journal
from gtm.modules.migration.history_fields import classify_reply
from gtm.modules.migration.matching import Index, Person, email_key, load_people, name_key
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.records import Companies, load_companies, new_contact
from gtm.modules.sourcing.names import root_domain

# April to October (spec 31.6).
HISTORY_FROM = datetime(2026, 4, 1)
EXTERNAL = "instantly_history"
SOURCE = "instantly"
COUNT, LEADS, EMAILS, LINK, FIELDS = "count", "leads", "emails", "link", "fields"
_BOUNCED, _UNSUBSCRIBED = -1, -2
_POSITIVE_INTEREST = frozenset({1, 2, 3})


class SourceBusy(Exception):
    """Instantly's asked us to slow down. The next tick carries on from the same page."""


class HistorySource(Protocol):
    async def campaigns(self) -> list[dict[str, Any]]: ...
    async def leads(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]: ...
    async def emails(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]: ...


def _when(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None)
    except ValueError:
        return None


def _bump(counts: dict[str, Any], name: str, by: int = 1) -> None:
    counts[name] = int(counts.get(name) or 0) + by


@dataclass
class Reading:
    session: AsyncSession
    job: MigrationJobRecord
    index: Index
    companies: Companies
    now: datetime
    batch: MigrationBatchRecord | None = None

    @property
    def counts(self) -> dict[str, Any]:
        if self.job.counts is None:
            self.job.counts = {}
        return self.job.counts


def _lead_person(reading: Reading, lead: dict[str, Any]) -> Person | None:
    address = email_key(lead.get("email"))
    domain = root_domain(lead.get("company_domain") or lead.get("website")) or (root_domain(address.split("@", 1)[1]) if address else "")
    company = reading.companies.by_domain.get(domain)
    place = root_domain(company.domain) or str(company.id) if company else domain
    return reading.index.find(email=address, name=name_key(lead.get("first_name"), lead.get("last_name")), place=place)


def _count_lead(reading: Reading, report: dict[str, Any], lead: dict[str, Any]) -> None:
    """The dry run: what taking in this lead would do. A lead in several campaigns counts once for each."""
    _bump(report, "leads")
    address = email_key(lead.get("email"))
    if not address:
        _bump(report, "would_skip_no_email")
    elif _lead_person(reading, lead) is not None:
        _bump(report, "would_match")
    elif reading.companies.by_domain.get(root_domain(lead.get("company_domain") or lead.get("website")) or root_domain(address.split("@", 1)[1])):
        _bump(report, "would_create")
    else:
        _bump(report, "would_hold_no_company")
    if lead.get("status") == _BOUNCED:
        _bump(report, "would_mark_bounced")
    if lead.get("status") == _UNSUBSCRIBED:
        _bump(report, "would_suppress_unsubscribed")


async def _hold(reading: Reading, lead: dict[str, Any], campaign: dict[str, Any]) -> None:
    address = email_key(lead.get("email"))
    known = await reading.session.scalar(text("SELECT 1 FROM migration_unmatched_row WHERE file_name = 'Instantly' AND data->>'email' = :email LIMIT 1"), {"email": address})
    if known:
        return
    reading.session.add(MigrationUnmatchedRowRecord(
        id=uuid.uuid4(), batch_id=reading.batch.id, file_name="Instantly", tab=campaign.get("name"), data={"email": address, "first_name": lead.get("first_name") or "", "last_name": lead.get("last_name") or "", "company": lead.get("company_name") or "", "domain": lead.get("company_domain") or lead.get("website") or "", "title": lead.get("job_title") or lead.get("title") or ""},
        reason="No company in the CRM matches", status="open", created_at=reading.now,
    ))  # fmt: skip
    _bump(reading.counts, "held_no_company")


async def _create_from(reading: Reading, lead: dict[str, Any], campaign: dict[str, Any]) -> Person | None:
    address = email_key(lead.get("email"))
    company = reading.companies.by_domain.get(root_domain(lead.get("company_domain") or lead.get("website")) or root_domain(address.split("@", 1)[1]))
    if company is None:
        await _hold(reading, lead, campaign)
        return None
    first = str(lead.get("first_name") or "").strip() or address.split("@", 1)[0].split(".", 1)[0].title()
    values = new_contact(
        company, reading.batch, reading.now, first_name=first, last_name=str(lead.get("last_name") or "").strip(), source=SOURCE, source_detail=str(campaign.get("name") or ""),
        title=str(lead.get("job_title") or lead.get("title") or "").strip() or None, email=address, email_source=SOURCE, email_grade="B", enrichment_data={"source": SOURCE},
    )  # fmt: skip
    await journal.insert_row(reading.session, reading.batch, "contacts", values, now=reading.now)
    person = Person(id=uuid.UUID(values["id"]), company_id=company.id, first_name=values["first_name"], last_name=values["last_name"], email=address, linkedin_url=None, created_at=None, updated_at=None, domain=company.domain)
    reading.index.add(person)
    _bump(reading.counts, "contacts_created")
    return person


async def _add_activity(reading: Reading, person: Person, key: str, **fields: Any) -> bool:
    if await reading.session.scalar(text("SELECT 1 FROM activities WHERE external_source = :source AND external_source_id = :key LIMIT 1"), {"source": EXTERNAL, "key": key}):
        return False
    await journal.insert_row(reading.session, reading.batch, "activities", {"id": str(uuid.uuid4()), "type": "email", "source": SOURCE, "medium": "email", "contact_id": str(person.id), "external_source": EXTERNAL, "external_source_id": key, "migration_batch_id": str(reading.batch.id), **fields}, now=reading.now)
    _bump(reading.counts, "activities")
    return True


async def _take_lead(reading: Reading, lead: dict[str, Any], campaign: dict[str, Any]) -> None:
    address = email_key(lead.get("email"))
    if not address:
        return
    person = _lead_person(reading, lead) or await _create_from(reading, lead, campaign)
    if person is None:
        return
    _bump(reading.counts, "leads")
    base = {"campaign_id": campaign.get("id"), "campaign_name": campaign.get("name"), "lead_email": address}
    lead_key = f"{campaign.get('id')}:{address}"
    touched = _when(lead.get("timestamp_last_contact")) or _when(lead.get("timestamp_updated")) or reading.now
    status = lead.get("status")
    if status == _BOUNCED:
        await _add_activity(reading, person, f"{lead_key}:bounced", content=f"Email bounced: {address}", created_at=touched.isoformat(), metadata={**base, "event": "bounced"})
    if status == _UNSUBSCRIBED:
        await _add_activity(reading, person, f"{lead_key}:unsubscribed", content=f"Unsubscribed: {address}", created_at=touched.isoformat(), metadata={**base, "event": "unsubscribed"})
    opens = int(lead.get("email_open_count") or 0)
    if opens:
        # Kept, and never used for scoring or reporting: opens aren't reliable (spec 31.6).
        await _add_activity(reading, person, f"{lead_key}:opened", content=f"Opened {opens} times, by Instantly's count: {address}", created_at=(_when(lead.get("timestamp_last_open")) or touched).isoformat(), metadata={**base, "event": "opened", "open_reliable": False, "opens": opens})
    if lead.get("lt_interest_status") in _POSITIVE_INTEREST:
        await _add_activity(reading, person, f"{lead_key}:interest", content=f"Marked interested in Instantly: {address}", created_at=touched.isoformat(), metadata={**base, "event": "interest", "reply_class": "replied_positive"})


def _step_number(email: dict[str, Any]) -> int | None:
    step = email.get("step")
    try:
        return int(str(step).split("_")[1]) + 1 if isinstance(step, str) and "_" in step else int(step) if step is not None else None
    except (ValueError, IndexError):
        return None


async def _take_email(reading: Reading, email: dict[str, Any], campaign: dict[str, Any]) -> None:
    at = _when(email.get("timestamp_email")) or _when(email.get("timestamp_created"))
    if at is None or at < HISTORY_FROM:
        _bump(reading.counts, "before_april")
        return
    address = email_key(email.get("lead"))
    person = reading.index.by_email.get(address) if address else None
    if person is None:
        _bump(reading.counts, "emails_no_contact")
        return
    message_id = email.get("message_id")
    if message_id and await reading.session.scalar(text("SELECT 1 FROM activities WHERE email_message_id = :id AND contact_id = :contact LIMIT 1"), {"id": message_id, "contact": person.id}):
        _bump(reading.counts, "already_present")
        return
    received = email.get("ue_type") == 2
    body = email.get("body") if isinstance(email.get("body"), dict) else {}
    content = str(body.get("text") or email.get("content_preview") or "")[:2000] or None
    recipients = email.get("to_address_email_list")
    metadata = {
        "campaign_id": campaign.get("id"), "campaign_name": campaign.get("name"), "step": _step_number(email), "sending_address": email.get("eaccount") or email.get("from_address_email"), "thread_id": email.get("thread_id"),
        "lead_email": address, "event": "replied" if received else "sent", **({"reply_class": classify_reply(content)} if received else {}),
    }  # fmt: skip
    await _add_activity(
        reading, person, str(email.get("id") or f"{campaign.get('id')}:{address}:{at.isoformat()}"), content=content, created_at=at.isoformat(), email_message_id=message_id, email_subject=email.get("subject"), email_from=email.get("from_address_email"),
        email_to=", ".join(recipients) if isinstance(recipients, list) else recipients, metadata=metadata,
    )  # fmt: skip


async def _next_page(reading: Reading, source: HistorySource, stage: str, cursor: dict[str, Any], *, report: dict[str, Any] | None = None) -> bool:
    """One page of one campaign. True once every campaign's been read."""
    campaigns = cursor["campaigns"]
    position = cursor.get("campaign", 0)
    if position >= len(campaigns):
        return True
    campaign = campaigns[position]
    reader = source.emails if stage == EMAILS else source.leads
    items, after = await reader(campaign["id"], cursor.get("after"))
    for item in items:
        if stage == COUNT:
            _count_lead(reading, report, item)
        elif stage == LEADS:
            await _take_lead(reading, item, campaign)
        else:
            await _take_email(reading, item, campaign)
    cursor["after"] = after
    if not after or not items:
        cursor["campaign"], cursor["after"] = position + 1, None
    return cursor["campaign"] >= len(campaigns) if not after or not items else False


async def _save(reading: Reading, cursor: dict[str, Any]) -> None:
    reading.job.cursor = dict(cursor)
    # The counts change in place as each page goes, which wouldn't count as a change on its own.
    flag_modified(reading.job, "counts")
    reading.job.updated_at = reading.now
    await reading.session.commit()


async def walk(reading: Reading, source: HistorySource, stage: str, *, deadline: float, report: dict[str, Any] | None = None) -> bool:
    """Read pages until this stage is finished (True) or the time's up (False)."""
    cursor = dict(reading.job.cursor or {})
    if not cursor.get("campaigns"):
        found = await source.campaigns()
        cursor["campaigns"] = [{"id": str(item.get("id")), "name": item.get("name")} for item in found if item.get("id")]
    while time.monotonic() < deadline:
        finished = await _next_page(reading, source, stage, cursor, report=report)
        if report is not None:
            cursor["report"] = dict(report)
        await _save(reading, cursor)
        await reading.session.refresh(reading.job, attribute_names=["status"])
        if finished:
            return True
        if reading.job.status == "stopped":
            return False
    return False


async def link_gmail(reading: Reading) -> None:
    """Mail the personal sync already holds, on known contacts' addresses, gets its contact. Its thread ID is already there (spec 31.6)."""
    rows = (await reading.session.execute(text("SELECT id, email_from, email_to FROM activities WHERE type = 'email' AND contact_id IS NULL AND email_message_id IS NOT NULL"))).all()
    for row in rows:
        candidates = [email_key(row.email_from), *(email_key(part) for part in str(row.email_to or "").split(","))]
        person = next((reading.index.by_email[address] for address in candidates if address and address in reading.index.by_email), None)
        if person is not None:
            await journal.update_row(reading.session, reading.batch, "activities", {"id": row.id}, {"contact_id": str(person.id)}, reading.now)
            _bump(reading.counts, "gmail_linked")
    flag_modified(reading.job, "counts")
    await reading.session.commit()


async def start(session: AsyncSession, job: MigrationJobRecord, now: datetime, batch: MigrationBatchRecord | None = None) -> Reading:
    return Reading(session=session, job=job, index=Index(await load_people(session)), companies=await load_companies(session), now=now, batch=batch)
