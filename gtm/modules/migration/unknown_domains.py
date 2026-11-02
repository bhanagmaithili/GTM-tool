"""M8 (spec 31.9): finding the real domain of companies that only have a placeholder. The Sourcing Qualifier's DOMAIN mode looks them up, ten at a time.

A domain is written only at high confidence, with no duplicate and no parent named. Anything else waits for Annie, with the evidence.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.migration import journal
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.platform.domains import is_ours, is_personal_mail

MODE = "DOMAIN"
SLOT = "sourcing.rework"
BATCH_SIZE = 10
_RELATED_SHOWN = 5
_DOMAINS_SHOWN = 5
_SHORTEST_WORD = 4
_UNKNOWN = text("SELECT id, name, domain, headquarters, region FROM companies WHERE deleted_at IS NULL AND lower(domain) LIKE :like ORDER BY name")
_REAL = text("SELECT name, domain FROM companies WHERE deleted_at IS NULL AND domain IS NOT NULL AND lower(domain) NOT LIKE :like")
# Deleted companies count too: they keep their domain, and the unique index covers them.
_TAKEN = text("SELECT deleted_at IS NOT NULL AS deleted FROM companies WHERE lower(domain) = :domain AND id <> :id ORDER BY deleted_at IS NOT NULL LIMIT 1")
_WORD = re.compile(r"[a-z0-9]+")


def is_lookup(run: StudioRunRecord) -> bool:
    """One of these runs goes through the re-research agent's slot, but isn't a re-research."""
    return (run.request or {}).get("mode") == MODE


async def unknown(session: AsyncSession) -> list[Any]:
    return list((await session.execute(_UNKNOWN, {"like": f"%{UNRESOLVED_DOMAIN_SUFFIX}"})).all())


def _words(name: str | None) -> set[str]:
    return {word for word in _WORD.findall(normalize_name(name or "")) if len(word) >= _SHORTEST_WORD}


def related_to(name: str | None, accounts: list[Any]) -> list[dict[str, str]]:
    """CRM accounts sharing a real word with this name, so the agent can spot a duplicate or a parent. Closest first."""
    wanted = _words(name)
    if not wanted:
        return []
    scored = [(len(wanted & _words(account.name)), account) for account in accounts]
    found = sorted((pair for pair in scored if pair[0]), key=lambda pair: (-pair[0], pair[1].name))
    return [{"name": account.name, "domain": account.domain} for _, account in found[:_RELATED_SHOWN]]


async def _email_domains(session: AsyncSession, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """Where their people's work email is, the best hint there is. Personal mail and our own say nothing."""
    rows = (await session.execute(select(ProspectRecord.company_id, ProspectRecord.email).where(ProspectRecord.company_id.in_(company_ids), ProspectRecord.email.is_not(None)))).all()
    found: dict[uuid.UUID, list[str]] = {}
    for company_id, email in rows:
        domain = root_domain(str(email).rpartition("@")[2])
        if not domain or is_personal_mail(email) or is_ours(email) or domain.endswith(UNRESOLVED_DOMAIN_SUFFIX):
            continue
        shown = found.setdefault(company_id, [])
        if domain not in shown and len(shown) < _DOMAINS_SHOWN:
            shown.append(domain)
    return found


async def lookups_for(session: AsyncSession, companies: list[Any]) -> list[dict[str, Any]]:
    """Each company as the agent wants it (Claude's 20:45 note): the name, and whatever could point at the right one."""
    accounts = list((await session.execute(_REAL, {"like": f"%{UNRESOLVED_DOMAIN_SUFFIX}"})).all())
    domains = await _email_domains(session, [company.id for company in companies])
    return [
        {
            "company_id": str(company.id), "name": company.name,
            "hints": {"contact_emails_domains": domains.get(company.id, []), "country": company.region or company.headquarters, "notes": None, "related_accounts": related_to(company.name, accounts)},
        }
        for company in companies
    ]  # fmt: skip


async def queue(session: AsyncSession, slot: StudioJobSlotRecord, companies: list[Any], now: datetime, *, job: str) -> StudioRunRecord:
    accounts = await lookups_for(session, companies)
    request = {"mode": MODE, "migration_job": job, "accounts": accounts, "company_ids": [item["company_id"] for item in accounts]}
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", is_test=False, queued_at=now, counts={}, skipped=[], request=request)
    session.add(run)
    return run


def build(run: StudioRunRecord) -> dict[str, Any]:
    accounts = (run.request or {}).get("accounts") or []
    if not accounts:
        raise StudioError("There's nothing in this run to look up.")
    return {"mode": MODE, "accounts": accounts}


def message(run: StudioRunRecord) -> str:
    """What the agent reads: its mode, then the list. The run's ID goes with the call's metadata and comes back on the result."""
    return f"{MODE}: {json.dumps((run.request or {}).get('accounts') or [], default=str)}"


async def write_domain(session: AsyncSession, batch: MigrationBatchRecord, company_id: uuid.UUID, domain: str, now: datetime) -> str | None:
    """Why it can't be written, or None once it has been. No two companies share a domain (spec 31.14)."""
    holder = (await session.execute(_TAKEN, {"domain": domain, "id": company_id})).first()
    if holder is not None:
        return "A deleted company still has that domain" if holder.deleted else "Another company already has that domain"
    try:
        # One domain that won't fit waits for a person. It mustn't take down the tick, and every other job's work with it.
        async with session.begin_nested():
            await journal.update_row(session, batch, "companies", {"id": str(company_id)}, {"domain": domain, "migration_batch_id": str(batch.id), "updated_at": now.isoformat()}, now)
    except IntegrityError:
        return "Another company already has that domain"
    return None


def _found_in(output: dict[str, Any]) -> list[Any]:
    """A list of them, or just the one when the agent was asked about one."""
    if isinstance(output.get("accounts"), list):
        return output["accounts"]
    return [output] if output.get("company_id") else []


def _why_a_person_looks(found: dict[str, Any]) -> str | None:
    confidence = str(found.get("confidence") or "").lower()
    if found.get("duplicate_of"):
        return f"It may be a duplicate of {found['duplicate_of']}"
    if found.get("parent_name"):
        return f"Its parent may be {found['parent_name']}"
    return None if confidence == "high" else f"Confidence is {confidence or 'not given'}"


async def take_output(session: AsyncSession, batch: MigrationBatchRecord, job: MigrationJobRecord, run: StudioRunRecord, output: dict[str, Any], now: datetime) -> dict[str, int]:
    """Each company's domain, or why it waits for Annie."""
    tally = {"domains_written": 0, "waiting_for_annie": 0, "not_found": 0}
    wanted = {item["company_id"]: item for item in (run.request or {}).get("accounts", [])}
    waiting = list((job.report or {}).get("waiting") or [])
    for found in _found_in(output):
        if not isinstance(found, dict) or str(found.get("company_id")) not in wanted:
            continue
        company_id = str(found["company_id"])
        domain = root_domain(found.get("domain"))
        if not domain:
            tally["not_found"] += 1
            continue
        reason = _why_a_person_looks(found) or await write_domain(session, batch, uuid.UUID(company_id), domain, now)
        if reason is None:
            tally["domains_written"] += 1
            continue
        tally["waiting_for_annie"] += 1
        waiting = [item for item in waiting if item.get("company_id") != company_id]
        waiting.append({
            "company_id": company_id, "company": wanted[company_id].get("name"), "domain": domain, "linkedin_company_url": found.get("linkedin_company_url"), "reason": reason, "confidence": found.get("confidence"), "parent_name": found.get("parent_name"), "duplicate_of": found.get("duplicate_of"),
            "evidence_url": found.get("evidence_url"), "note": found.get("note"),
        })  # fmt: skip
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
