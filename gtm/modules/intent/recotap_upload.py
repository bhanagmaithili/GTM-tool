"""Recotap engaged and visiting accounts from a CSV export (Ask 18, 16 Nov 2026).

Each row names an account (by domain) and what it did: engaged with an ad, or visited the site. A row becomes one marketing signal on that
account (``ad_engagement`` or ``high_intent_page_visit``), once: a second upload of the same row is counted as a duplicate. It reuses the
marketing-signal path, so it is behind ``marketing_signals_enabled`` (ships OFF: while off nothing is kept and the answer says disabled),
makes no alert and sends nothing. Rows for a domain the CRM has no company or watch for are kept in triage as unmatched.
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

from gtm.modules.intent import marketing
from gtm.modules.intent.marketing import Company, MarketingEvent
from gtm.modules.sourcing.names import root_domain

MAX_ROWS = 5000
MAX_BYTES = 2_000_000
_DOMAIN = ("domain", "account domain", "company domain", "website", "account website", "url", "rtp_domain")
_NAME = ("name", "account", "account name", "company", "company name")
_KIND = ("type", "signal", "activity", "activity type", "engagement", "engagement type", "kind")
_DATE = ("date", "last activity", "last activity date", "last account date", "engaged on", "visited on", "rtp_last_account_date")
_CAMPAIGN = ("campaign", "campaign name", "ad campaign")
_PAGE = ("page", "page url", "landing page", "visited page")
_SCORE = ("score", "account score", "rtp_account_score")
_STAGE = ("journey stage", "stage", "rtp_journey_stage")
_VISIT_WORDS = ("visit", "website", "web", "page", "intent")
_companies = table("companies", column("id", UUID), column("domain", String))


class RowNote(BaseModel):
    row: int
    reason: str


class RecotapUploadResult(BaseModel):
    rows: int
    stored: int = Field(0, description="Signals kept.")
    on_account: int = Field(0, description="Of those, tied to a company the CRM knows (they show on its timeline).")
    unmatched: int = Field(0, description="Kept in triage: no company or watch for this domain.")
    duplicates: int = 0
    bad: int = 0
    disabled: bool = Field(False, description="The marketing-signals switch is off: nothing was kept.")
    dry_run: bool = False
    notes: list[RowNote] = Field(default_factory=list, description="The first rows that were refused, and why.")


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
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig", errors="replace")))
    return [{(key or "").strip().lower(): (value or "") for key, value in row.items()} for row in reader]


def kind_of(text: str, default: str) -> str:
    """Words like visit / website / page mean a site visit; anything else (ad, impression, click, engaged) an ad engagement; empty takes the default."""
    value = text.lower()
    if not value:
        return default
    return "high_intent_page_visit" if any(word in value for word in _VISIT_WORDS) else "ad_engagement"


async def upload(session: AsyncSession, content: bytes, now: datetime, *, default_kind: str = "ad_engagement", dry_run: bool = False) -> RecotapUploadResult:
    """Keep each row once. The caller commits (and rolls back a dry run)."""
    rows = read_rows(content)
    result = RecotapUploadResult(rows=len(rows), dry_run=dry_run)
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows in one upload.")
    if rows and not any(key in rows[0] for key in _DOMAIN):
        raise ValueError("The file needs a domain column (domain, website or account domain).")
    if not await marketing.enabled(session):
        return result.model_copy(update={"disabled": True})

    def refuse(number: int, reason: str) -> None:
        result.bad += 1
        if len(result.notes) < 20:
            result.notes.append(RowNote(row=number, reason=reason))

    for number, row in enumerate(rows, start=2):  # row 1 is the header
        domain = root_domain(_pick(row, _DOMAIN))
        if not domain:
            refuse(number, "No usable domain on this row.")
            continue
        raw_date = _pick(row, _DATE)
        when = _when(raw_date) if raw_date else None
        if raw_date and when is None:
            refuse(number, "The date isn't one I can read (use YYYY-MM-DD).")
            continue
        kind = kind_of(_pick(row, _KIND), default_kind)
        campaign, page = _pick(row, _CAMPAIGN) or None, _pick(row, _PAGE) or None
        score, stage = _pick(row, _SCORE), _pick(row, _STAGE)
        detail = ", ".join(filter(None, [f"Recotap score {score}" if score else "", f"stage {stage}" if stage else ""])) or "Recotap"
        key = hashlib.sha1(f"{domain}|{kind}|{when.date() if when else ''}|{campaign or ''}|{page or ''}".encode()).hexdigest()[:20]  # noqa: S324  a fingerprint, not a secret
        event = MarketingEvent(
            event_id=f"recotap:{key}", type=kind, occurred_at=when, company=Company(domain=domain, name=_pick(row, _NAME) or None), source="linkedin_ads" if kind == "ad_engagement" else "website",
            campaign=campaign, url=page, detail=detail,
        )  # fmt: skip
        company_id: Any = await session.scalar(select(_companies.c.id).where(_companies.c.domain == domain).limit(1))
        one = await marketing.ingest(session, [event], now, {event.event_id: {"company_id": company_id}} if company_id else None)
        if one.failed:
            refuse(number, "This row could not be kept.")
            continue
        result.duplicates += one.duplicates
        result.stored += one.stored
        if one.stored:
            if company_id is not None:
                result.on_account += 1
            else:
                result.unmatched += one.unmatched
    return result
