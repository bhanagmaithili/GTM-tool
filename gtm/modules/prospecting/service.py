"""Find companies, add them as accounts, and enrich accounts."""
from __future__ import annotations

import logging
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import service as accounts
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospecting.schemas import (
    AddCompaniesRequest,
    AddCompaniesResult,
    CompanyCandidateRead,
    CompanySearchRequest,
    CompanySearchResult,
    EnrichmentRunRead,
    SourceInfo,
)
from gtm.modules.prospecting.sources import CompanyCriteria, CompanySource, normalize_domain
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.db import SessionFactory
from gtm.platform.errors import NotFound

logger = logging.getLogger(__name__)

def source_info(source: CompanySource) -> SourceInfo:
    return SourceInfo(name=source.name, is_demo=source.is_demo)


async def search_companies(
    session: AsyncSession, source: CompanySource, request: CompanySearchRequest
) -> CompanySearchResult:
    criteria = CompanyCriteria(
        keywords=tuple(k.strip() for k in request.keywords if k.strip()),
        locations=tuple(loc.strip() for loc in request.locations if loc.strip()),
        employee_ranges=tuple(request.employee_ranges),
        name=(request.name or "").strip() or None,
        page=request.page,
        per_page=request.per_page,
    )
    candidates, total = await source.search(criteria)
    existing = await accounts.existing_by_domain(session, [c.domain for c in candidates])
    items = [
        CompanyCandidateRead(**asdict(candidate), account_id=existing.get(candidate.domain.lower()))
        for candidate in candidates
    ]
    return CompanySearchResult(
        source=source_info(source), items=items, total=total, page=request.page, per_page=request.per_page
    )


async def add_companies(
    session: AsyncSession, actor: Actor, source: CompanySource, request: AddCompaniesRequest
) -> AddCompaniesResult:
    unique: dict[str, accounts.NewAccount] = {}
    for company in request.companies:
        domain = normalize_domain(company.domain)
        if domain and domain not in unique:
            facts = {
                "found_by": "prospecting",
                "source_id": company.source_id,
                "website": company.website,
                "linkedin_url": company.linkedin_url,
            }
            unique[domain] = accounts.NewAccount(
                name=company.name.strip(), domain=domain, source=source.name, facts={k: v for k, v in facts.items() if v}
            )
    label = f"Prospecting · {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC"
    created = await accounts.create_accounts(session, actor, list(unique.values()), batch_label=label)
    run_ids = [(await queue_enrichment(session, actor, account_id, source)).id for account_id in created] if request.enrich else []
    return AddCompaniesResult(
        created=len(created),
        skipped_existing=len(request.companies) - len(created),
        account_ids=created,
        enrichment_run_ids=run_ids,
    )


async def queue_enrichment(
    session: AsyncSession, actor: Actor, account_id: uuid.UUID, source: CompanySource
) -> EnrichmentRun:
    run = EnrichmentRun(
        id=uuid.uuid4(),
        account_id=account_id,
        status="queued",
        source=source.name,
        requested_by_id=actor.user_id,
        fields_updated=[],
        created_at=datetime.now(timezone.utc),
    )
    session.add(run)
    await session.commit()
    return run


ACTIVE = ("queued", "running")
# A run still under way after this long died with the process running it, so it no longer blocks a new one.
STUCK_AFTER = timedelta(hours=1)


def under_way(*where) -> Select:
    """The record's latest run that's queued or running, unless it's been stuck too long to be."""
    since = datetime.now(timezone.utc) - STUCK_AFTER
    return (
        select(EnrichmentRun)
        .where(*where, EnrichmentRun.status.in_(ACTIVE), EnrichmentRun.created_at >= since)
        .order_by(EnrichmentRun.created_at.desc())
        .limit(1)
    )


async def start_account_enrichment(
    session: AsyncSession, actor: Actor, account_id: uuid.UUID, source: CompanySource
) -> tuple[EnrichmentRun, bool]:
    """A new run for the account, or the one already under way (False), so a second click doesn't spend a second credit."""
    # Concurrent clicks queue one at a time, so the second sees the first's run.
    await session.execute(select(AccountRecord.id).where(AccountRecord.id == account_id).with_for_update())
    running = await session.scalar(under_way(EnrichmentRun.account_id == account_id))
    if running is not None:
        return running, False
    return await queue_enrichment(session, actor, account_id, source), True


async def queue_bulk_enrichment(
    session: AsyncSession, actor: Actor, account_ids: list[uuid.UUID], source: CompanySource
) -> tuple[list[EnrichmentRun], int]:
    """Queue a run per account the actor may edit that isn't already enriching; returns the runs and how many were skipped."""
    editable = await accounts.editable_ids(session, actor, account_ids)
    busy = set(
        await session.scalars(
            select(EnrichmentRun.account_id).where(
                EnrichmentRun.account_id.in_(editable), EnrichmentRun.status.in_(("queued", "running"))
            )
        )
    )
    now = datetime.now(timezone.utc)
    runs = [
        EnrichmentRun(
            id=uuid.uuid4(),
            account_id=account_id,
            status="queued",
            source=source.name,
            requested_by_id=actor.user_id,
            fields_updated=[],
            created_at=now,
        )
        for account_id in editable
        if account_id not in busy
    ]
    session.add_all(runs)
    await session.commit()
    return runs, len(dict.fromkeys(account_ids)) - len(runs)


async def run_enrichment_batch(sessions: SessionFactory, run_ids: list[uuid.UUID], source: CompanySource) -> None:
    """One run after another, so a large selection doesn't burst the provider's rate limit."""
    for run_id in run_ids:
        await run_enrichment(sessions, run_id, source)


async def run_enrichment(sessions: SessionFactory, run_id: uuid.UUID, source: CompanySource) -> None:
    """Execute one queued run. Runs after the response; every outcome is recorded on the run row."""
    async with sessions() as session:
        run = await session.get(EnrichmentRun, run_id)
        if run is None or run.status != "queued":
            return
        run.status, run.started_at = "running", datetime.now(timezone.utc)
        await session.commit()
        try:
            account = await accounts.get_account(session, run.account_id)
            facts = await source.enrich(account.domain)
            if run.requested_by_id:
                await bind_actor(session, run.requested_by_id)
            updated = []
            if facts is not None:
                values = {
                    "industry": facts.industry,
                    "employee_count": facts.employee_count,
                    "headquarters": facts.headquarters,
                    "description": facts.description,
                    "funding_stage": facts.funding_stage,
                    "tech_stack": list(facts.technologies) or None,
                }
                updated = await accounts.apply_enrichment(session, run.account_id, values, source=source.name, raw=facts.raw)
            run.status, run.fields_updated = "succeeded", updated
            run.error = None if facts is not None else "The provider had no data for this domain."
        except Exception as exc:  # recorded on the run; the UI shows it and offers a retry
            logger.exception("enrichment run %s failed", run_id)
            await session.rollback()
            run = await session.get(EnrichmentRun, run_id)
            assert run is not None
            run.status, run.error = "failed", str(exc) or exc.__class__.__name__
        run.finished_at = datetime.now(timezone.utc)
        await session.commit()


def run_read(run: EnrichmentRun) -> EnrichmentRunRead:
    return EnrichmentRunRead(
        id=run.id,
        account_id=run.account_id,
        prospect_id=run.prospect_id,
        status=run.status,
        source=run.source,
        fields_updated=list(run.fields_updated or []),
        error=run.error,
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


async def latest_runs(session: AsyncSession, account_id: uuid.UUID, limit: int = 5) -> list[EnrichmentRunRead]:
    runs = await session.scalars(
        select(EnrichmentRun)
        .where(EnrichmentRun.account_id == account_id)
        .order_by(EnrichmentRun.created_at.desc())
        .limit(limit)
    )
    return [run_read(run) for run in runs]


async def get_run(session: AsyncSession, run_id: uuid.UUID) -> EnrichmentRunRead:
    run = await session.get(EnrichmentRun, run_id, populate_existing=True)
    if run is None:
        raise NotFound("That enrichment run doesn't exist.")
    return run_read(run)
