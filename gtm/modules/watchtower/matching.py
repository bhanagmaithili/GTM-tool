"""Who and which company a LinkedIn signal is about (spec 14.2 and 14.4)."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import unquote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.extension.service import profile_slug
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.intent.vocabulary import SEGMENT_ORDER
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.names import normalize_name, root_domain

_LEAD = re.compile(r"linkedin\.com(/sales/lead/[^/?#\s]+)", re.IGNORECASE)
_COMPANY_PAGE = re.compile(r"linkedin\.com/company/([^/?#\s]+)", re.IGNORECASE)


def person_key(url: str | None) -> str | None:
    """A LinkedIn address reduced to what identifies the person: a lower-case /in/ slug, or a /sales/lead/ address as it is."""
    slug = profile_slug(url)
    if slug:
        return f"/in/{slug}"
    lead = _LEAD.search(url or "")
    return lead.group(1) if lead else None


def web_url(value: object, limit: int = 2000) -> str | None:
    """Only real web addresses are kept, as they end up as links."""
    return value[:limit] if isinstance(value, str) and value.startswith(("http://", "https://")) else None


def clip(value: object, limit: int = 500) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text[:limit] or None


def when(value: object, fallback: datetime) -> datetime:
    """A timestamp as naive UTC, as the database keeps them, or the fallback if it isn't one."""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return fallback
    return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed


@dataclass(frozen=True)
class ContactHit:
    id: uuid.UUID
    company_id: uuid.UUID
    domain: str


async def contacts_by_person(session: AsyncSession, keys: set[str]) -> dict[str, ContactHit]:
    """The contacts these people are, at live companies. Of two records for one person, the newest speaks for them."""
    if not keys:
        return {}
    pattern = "|".join(re.escape(key) for key in sorted(keys))
    rows = (await session.execute(
        select(ProspectRecord.id, ProspectRecord.linkedin_url, ProspectRecord.company_id, AccountRecord.domain)
        .join(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(AccountRecord.deleted_at.is_(None), ProspectRecord.linkedin_url.op("~*")(rf"({pattern})(/|\?|#|$)"))
        .order_by(ProspectRecord.created_at)
    )).all()  # fmt: skip
    found: dict[str, ContactHit] = {}
    for row in rows:
        key = person_key(row.linkedin_url)
        if key in keys:
            found[key] = ContactHit(row.id, row.company_id, root_domain(row.domain))
    return found


@dataclass
class Watched:
    """The watchlist, every way a signal can name a company on it."""

    by_company: dict[uuid.UUID, IntentWatchRecord] = field(default_factory=dict)
    by_domain: dict[str, IntentWatchRecord] = field(default_factory=dict)
    by_name: dict[str, IntentWatchRecord] = field(default_factory=dict)

    def of_company(self, company_id: uuid.UUID | None, domain: str | None = None) -> IntentWatchRecord | None:
        return self.by_company.get(company_id) if company_id and company_id in self.by_company else self.by_domain.get(domain or "")

    def find(self, *, domain: str | None = None, company_url: str | None = None, name: str | None = None) -> IntentWatchRecord | None:
        """By domain, then by normalized name. A LinkedIn company page's address usually spells the name too."""
        for value in (domain, company_url):
            found = self.by_domain.get(root_domain(value)) if value and "linkedin.com" not in value.lower() else None
            if found:
                return found
        if name and (found := self.by_name.get(normalize_name(name))):
            return found
        page = _COMPANY_PAGE.search(company_url or "")
        return self.by_name.get(normalize_name(unquote(page.group(1)).replace("-", " "))) if page else None


async def load_watched(session: AsyncSession) -> Watched:
    rows = sorted((await session.scalars(select(IntentWatchRecord))).all(), key=lambda row: SEGMENT_ORDER.index(row.segment), reverse=True)
    watched = Watched()
    # Most urgent last, so it's the one a shared name lands on.
    for row in rows:
        watched.by_domain[row.domain] = row
        if row.company_id:
            watched.by_company[row.company_id] = row
        if row.company_name:
            watched.by_name[normalize_name(row.company_name)] = row
    return watched


async def excluded_companies(session: AsyncSession, company_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Marked do not target, on the company or any of its deals: never tracked (spec 15.1)."""
    if not company_ids:
        return set()
    marked = set((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(company_ids), AccountRecord.disposition == "do_not_target"))).all())
    deals = set((await session.scalars(select(DealRecord.company_id).where(DealRecord.company_id.in_(company_ids), DealRecord.do_not_target.is_(True), DealRecord.deleted_at.is_(None)))).all())
    return marked | deals


def trigger_watch(watch: IntentWatchRecord, reason: str, now: datetime) -> None:
    """Make the account due at the next nightly plan. What's already waiting keeps its reason."""
    if not watch.trigger_reason:
        watch.trigger_reason, watch.triggered_at = reason, now
