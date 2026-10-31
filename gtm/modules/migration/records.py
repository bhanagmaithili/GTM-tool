"""Companies as the jobs need them, and the fields every contact a job creates starts with."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration.models import MigrationBatchRecord
from gtm.modules.prospects.persona import classify_persona
from gtm.modules.sourcing.names import root_domain

_COMPANIES = text(
    """
    SELECT c.id, c.name, c.domain, c.additional_domains, c.assigned_to_id, c.sdr_id, ae.email AS ae_email, sdr.name AS sdr_name
    FROM companies c LEFT JOIN users ae ON ae.id = c.assigned_to_id LEFT JOIN users sdr ON sdr.id = c.sdr_id
    WHERE c.deleted_at IS NULL
    """
)
_PAGES = text("SELECT company_id, research->>'linkedin_company_url' AS url FROM sourcing_accounts WHERE company_id IS NOT NULL AND research ? 'linkedin_company_url'")
_LEGAL = re.compile(r"\b(incorporated|inc|llc|ltd|limited|corp|corporation|co|company|gmbh|plc|pvt|private|sa|bv|ag)\b")
_COMPANY_PAGE = re.compile(r"linkedin\.com/company/([^/?#\s]+)", re.IGNORECASE)


def name_key(value: Any) -> str:
    plain = re.sub(r"[^a-z0-9 ]+", " ", str(value or "").lower())
    return re.sub(r"\s+", " ", _LEGAL.sub(" ", plain)).strip()


def page_key(value: Any) -> str | None:
    found = _COMPANY_PAGE.search(str(value or ""))
    return found.group(1).lower() if found else None


@dataclass
class Company:
    id: uuid.UUID
    name: str
    domain: str | None
    assigned_to_id: uuid.UUID | None
    sdr_id: uuid.UUID | None
    ae_email: str | None
    sdr_name: str | None


class Companies:
    """Live companies by domain (with their aliases), LinkedIn page and name. A name two companies share finds neither."""

    def __init__(self, rows: list[dict[str, Any]], pages: list[tuple[uuid.UUID, str | None]]) -> None:
        self.by_id: dict[uuid.UUID, Company] = {}
        self.by_domain: dict[str, Company] = {}
        self.by_page: dict[str, Company] = {}
        self.by_name: dict[str, list[Company]] = {}
        for row in rows:
            company = Company(id=row["id"], name=row["name"], domain=row["domain"], assigned_to_id=row["assigned_to_id"], sdr_id=row["sdr_id"], ae_email=row["ae_email"], sdr_name=row["sdr_name"])
            self.by_id[company.id] = company
            for domain in [company.domain, *(row["additional_domains"] or [])]:
                key = root_domain(domain)
                if key:
                    self.by_domain.setdefault(key, company)
            key = name_key(company.name)
            if key:
                self.by_name.setdefault(key, []).append(company)
        for company_id, url in pages:
            key = page_key(url)
            if key and company_id in self.by_id:
                self.by_page.setdefault(key, self.by_id[company_id])

    def match(self, *, domain: Any = None, page: Any = None, name: Any = None) -> tuple[Company | None, str | None]:
        """Domain, then LinkedIn page, then name (spec 31.4). The second value says why nothing fits."""
        found = self.by_domain.get(root_domain(domain)) if domain else None
        if found is not None:
            return found, None
        page_name = page_key(page)
        if page_name and page_name in self.by_page:
            return self.by_page[page_name], None
        same = self.by_name.get(name_key(name), []) if name else []
        if len(same) == 1:
            return same[0], None
        if len(same) > 1:
            return None, "More than one company has that name"
        return None, "No company in the CRM matches"


async def load_companies(session: AsyncSession) -> Companies:
    rows = [dict(row) for row in (await session.execute(_COMPANIES)).mappings().all()]
    pages = [(row.company_id, row.url) for row in (await session.execute(_PAGES)).all()]
    return Companies(rows, pages)


def new_contact(company: Company, batch: MigrationBatchRecord, now: datetime, *, first_name: str, last_name: str, source: str, source_detail: str, title: str | None = None, **fields: Any) -> dict[str, Any]:
    """A contact no job has seen before, owned as its company is. The caller adds what it knows."""
    return {
        "id": str(uuid.uuid4()), "company_id": str(company.id), "first_name": first_name, "last_name": last_name, "title": title, "persona": classify_persona(title, None),
        "assigned_to_id": str(company.assigned_to_id) if company.assigned_to_id else None, "assigned_rep_email": company.ae_email, "sdr_id": str(company.sdr_id) if company.sdr_id else None, "sdr_name": company.sdr_name,
        "sdr_assigned_at": now.isoformat() if company.sdr_id else None, "source": source, "source_detail": source_detail, "migration_batch_id": str(batch.id), "created_at": now.isoformat(), "updated_at": now.isoformat(), "version": 1,
        "email_verified": False, "email_open_count": 0, "email_click_count": 0, "instantly_open_baseline": 0, "instantly_click_baseline": 0, "events": [], "email_status": "unknown", "phone_status": "unknown", "do_not_contact": False, **fields,
    }  # fmt: skip
