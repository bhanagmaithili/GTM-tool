"""M8 (spec 31.9): finding the real domain of companies that only have a placeholder. Written only at high confidence, otherwise it waits for Annie."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.migration import journal
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord
from gtm.modules.sourcing import ingest
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import RESEARCH_SLOT

_a = SourcingAccountRecord
MODE = "REWORK"
BATCH_SIZE = 10
_UNKNOWN = text("SELECT id, name, domain FROM companies WHERE deleted_at IS NULL AND lower(domain) LIKE :like ORDER BY name")
_TAKEN = text("SELECT id FROM companies WHERE deleted_at IS NULL AND lower(domain) = :domain AND id <> :id LIMIT 1")


async def unknown(session: AsyncSession) -> list[Any]:
    return list((await session.execute(_UNKNOWN, {"like": f"%{UNRESOLVED_DOMAIN_SUFFIX}"})).all())


def queue(session: AsyncSession, slot: StudioJobSlotRecord, companies: list[Any], now: datetime, *, job: str) -> StudioRunRecord:
    request = {"mode": MODE, "migration_job": job, "accounts": [{"company_id": str(company.id), "company": company.name, "domain": company.domain} for company in companies], "company_ids": [str(company.id) for company in companies]}
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=RESEARCH_SLOT, workflow_id=slot.studio_id, status="queued", section="sales", motion="M1", is_test=False, queued_at=now, counts={}, skipped=[], request=request)
    session.add(run)
    return run


def build(run: StudioRunRecord) -> dict[str, Any]:
    accounts = (run.request or {}).get("accounts") or []
    if not accounts:
        raise StudioError("There's nothing in this run to look up.")
    return {"mode": MODE, "motion": run.motion, "accounts": accounts, "find": ["domain", "linkedin_company_url"]}


async def write_domain(session: AsyncSession, batch: MigrationBatchRecord, company_id: uuid.UUID, domain: str, now: datetime) -> str | None:
    """Why it can't be written, or None once it has been. No two companies share a domain (spec 31.14)."""
    if await session.scalar(_TAKEN, {"domain": domain, "id": company_id}):
        return "Another company already has that domain"
    await journal.update_row(session, batch, "companies", {"id": str(company_id)}, {"domain": domain, "migration_batch_id": str(batch.id), "updated_at": now.isoformat()}, now)
    return None


async def _place_research(session: AsyncSession, batch: MigrationBatchRecord, run: StudioRunRecord, account: dict[str, Any], company_id: uuid.UUID, company_name: str, domain: str, now: datetime) -> None:
    """Into Account Research as usual, tied to the company it's about."""
    if await session.scalar(select(_a.id).where(_a.section == "sales", _a.domain == domain, _a.is_test.is_(False))):
        return
    row = _a(id=uuid.uuid4(), section="sales", motion="M1", domain=domain, company_name=company_name, company_id=company_id, status="pending_review", research_history=[], routing_notes=[{"motion": "M1", "reason": "Found the real domain of a company with a placeholder", "at": now.isoformat()}], review_loop_state="none", created_at=now, updated_at=now)
    ingest.apply_research(row, account, run.execution_id, sourcing_settings.rates_of(await sourcing_settings.load(session)))
    row.company_name = company_name
    session.add(row)
    await session.flush()
    journal.note_insert(session, batch, "sourcing_accounts", {"id": str(row.id)}, now)


async def take_output(session: AsyncSession, batch: MigrationBatchRecord, job: MigrationJobRecord, run: StudioRunRecord, output: dict[str, Any], now: datetime) -> dict[str, int]:
    """Each company's domain, and its research for Account Research."""
    tally = {"domains_written": 0, "waiting_for_annie": 0, "not_found": 0}
    wanted = {item["company_id"]: item for item in (run.request or {}).get("accounts", [])}
    raw = output.get("accounts") if isinstance(output.get("accounts"), list) else []
    waiting = list((job.report or {}).get("waiting") or [])
    for account in raw:
        if not isinstance(account, dict) or str(account.get("company_id")) not in wanted:
            continue
        company_id = str(account["company_id"])
        domain = root_domain(account.get("domain"))
        if not domain:
            tally["not_found"] += 1
            continue
        confidence = str(account.get("confidence") or "").lower()
        reason = await write_domain(session, batch, uuid.UUID(company_id), domain, now) if confidence == "high" else f"Confidence is {confidence or 'not given'}"
        if reason is None:
            tally["domains_written"] += 1
        else:
            tally["waiting_for_annie"] += 1
            waiting.append({"company_id": company_id, "company": wanted[company_id].get("company"), "domain": domain, "linkedin_company_url": account.get("linkedin_company_url"), "reason": reason})
        await _place_research(session, batch, run, account, uuid.UUID(company_id), str(wanted[company_id].get("company") or domain), domain, now)
    job.report = {**(job.report or {}), "waiting": waiting[-200:]}
    return tally


async def accept(session: AsyncSession, batch: MigrationBatchRecord, job: MigrationJobRecord, company_id: uuid.UUID, now: datetime) -> str | None:
    """Annie says the domain's right."""
    found = next((item for item in (job.report or {}).get("waiting") or [] if item.get("company_id") == str(company_id)), None)
    if found is None:
        return "That company isn't waiting for a domain."
    reason = await write_domain(session, batch, company_id, found["domain"], now)
    if reason is None:
        job.report = {**job.report, "waiting": [item for item in job.report["waiting"] if item.get("company_id") != str(company_id)]}
    return reason

