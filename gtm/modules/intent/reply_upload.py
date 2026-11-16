"""Newsletter replies from a CSV (build 5 of the 33, 16 Nov 2026).

Marketing exports who replied to a newsletter; each row becomes one marketing signal on that person's account, once (a second upload of the
same row is counted as a duplicate). Matching: the email to a known contact, else the work domain of the address to a company. A free-mail
address that matches no contact has no account to sit on, so the row is reported and not kept. Behind ``marketing_signals_enabled`` like every
marketing signal. Nothing is sent and no alert is raised.
"""
from __future__ import annotations

import csv
import hashlib
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent import marketing, reply_tasks
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.intent.marketing import Company, MarketingEvent, Person
from gtm.platform.account_check import is_work_domain
from gtm.platform.domains import domain_of

MAX_ROWS = 5000
MAX_BYTES = 2_000_000
_EMAIL = ("email", "work email", "e-mail", "email address")
_TEXT = ("reply", "reply text", "text", "message", "body", "response")
_DATE = ("date", "replied at", "replied_at", "reply date", "received", "received at")
_NAME = ("name", "full name")
_NEWSLETTER = ("newsletter", "campaign", "issue", "subject")
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("email", String), column("first_name", String), column("last_name", String))
_companies = table("companies", column("id", UUID), column("domain", String), column("name", String))


class RowNote(BaseModel):
    row: int
    reason: str


class ReplyUploadResult(BaseModel):
    rows: int
    stored: int = 0
    tasks: int = Field(0, description="Tasks made on My day, one per kept reply.")
    duplicates: int = 0
    no_account: int = Field(0, description="A work address that matched no company, or a free-mail one that matched no contact: not kept.")
    bad: int = 0
    disabled: bool = False
    dry_run: bool = False
    notes: list[RowNote] = Field(default_factory=list, description="The first rows that were refused, and why.")
    owner_notes: list[str] = Field(default_factory=list, description="Why some tasks went to the uploader: the account, the channel and the Content reply owner setting had no Marketing owner to give them to.")


def _pick(row: dict[str, str], names: tuple[str, ...]) -> str:
    return next((row[name].strip() for name in names if row.get(name, "").strip()), "")


def _when(text: str) -> datetime | None:
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y", "%m/%d/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text[:19] if "T" in text or ":" in text else text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def read_rows(content: bytes) -> list[dict[str, str]]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [{(key or "").strip().lower(): (value or "") for key, value in row.items()} for row in reader]


async def _account(session: AsyncSession, email: str) -> dict[str, Any] | None:
    found = (await session.execute(select(_contacts.c.id, _contacts.c.company_id, _contacts.c.first_name, _contacts.c.last_name).where(_contacts.c.email == email).limit(1))).first()
    domain = domain_of(email)
    who = f"{found.first_name or ''} {found.last_name or ''}".strip() if found else None
    if found and found.company_id:
        return {"contact_id": found.id, "company_id": found.company_id, "domain": await session.scalar(select(_companies.c.domain).where(_companies.c.id == found.company_id)) or domain, "name": who}
    if domain and is_work_domain(domain):
        company = (await session.execute(select(_companies.c.id, _companies.c.domain).where(_companies.c.domain == domain).limit(1))).first()
        if company:
            return {"contact_id": found.id if found else None, "company_id": company.id, "domain": company.domain, "name": who}
    return None


async def upload(session: AsyncSession, content: bytes, now: datetime, *, uploader_id: uuid.UUID | None = None, dry_run: bool = False) -> ReplyUploadResult:
    """Keep each row once. The caller commits (and rolls back a dry run)."""
    rows = read_rows(content)
    result = ReplyUploadResult(rows=len(rows), dry_run=dry_run)
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows in one upload.")
    if not await marketing.enabled(session):
        return result.model_copy(update={"disabled": True})

    def refuse(number: int, reason: str, *, key: str = "bad") -> None:
        setattr(result, key, getattr(result, key) + 1)
        if len(result.notes) < 20:
            result.notes.append(RowNote(row=number, reason=reason))

    for number, row in enumerate(rows, start=2):  # row 1 is the header
        email = _pick(row, _EMAIL).lower()
        text = _pick(row, _TEXT)
        if "@" not in email:
            refuse(number, "No email address.")
            continue
        replied = _when(_pick(row, _DATE)) if _pick(row, _DATE) else None
        if _pick(row, _DATE) and replied is None:
            refuse(number, "The date isn't one I can read (use YYYY-MM-DD).")
            continue
        who = await _account(session, email)
        if who is None:
            refuse(number, "No known contact or company for this address.", key="no_account")
            continue
        key = hashlib.sha1(f"{email}|{replied.date() if replied else ''}|{text}".encode()).hexdigest()[:20]  # noqa: S324  a fingerprint, not a secret
        event = MarketingEvent(
            event_id=f"csvreply:{key}", type="newsletter_reply", occurred_at=replied, company=Company(domain=who["domain"]), person=Person(email=email, name=_pick(row, _NAME) or who["name"]),
            source="email", campaign=_pick(row, _NEWSLETTER) or None, detail=text[:500] or None,
        )  # fmt: skip
        one = await marketing.ingest(session, [event], now, {event.event_id: who})
        if one.failed:
            refuse(number, "This row could not be kept.")
        else:
            result.stored += one.stored
            if one.stored:
                saved = await session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == event.event_id, IntentSignalRecord.source == "marketing"))
                if saved is not None and await reply_tasks.add_task(session, saved, uploader_id, now, result.owner_notes):
                    result.tasks += 1
            result.duplicates += one.duplicates
    return result
