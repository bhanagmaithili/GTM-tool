"""Finding people at an account, adding them as prospects, and enriching prospects."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.enrichment import providers
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospecting.people_sources import PeopleCriteria, PeopleSource
from gtm.modules.prospecting.schemas import (
    AddPeopleRequest,
    AddPeopleResult,
    EnrichmentRunRead,
    PeopleSearchRequest,
    PeopleSearchResult,
    PersonCandidateRead,
    SourceInfo,
)
from gtm.modules.prospecting.service import run_read, under_way
from gtm.modules.prospects import commands as prospects
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.service import ensure_can_edit, may_edit
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.db import SessionFactory
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)


async def _account(session: AsyncSession, account_id: uuid.UUID) -> AccountRecord:
    account = await session.get(AccountRecord, account_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    return account


def _domains(account: AccountRecord) -> tuple[str, ...]:
    domains = [d for d in (account.domain, *(account.additional_domains or [])) if d and not d.endswith(UNRESOLVED_DOMAIN_SUFFIX)]
    if not domains:
        raise Unprocessable("This account has no real domain yet. Add one to find people there.")
    return tuple(dict.fromkeys(domains))


async def search_people(session: AsyncSession, source: PeopleSource, request: PeopleSearchRequest) -> PeopleSearchResult:
    account = await _account(session, request.account_id)
    criteria = PeopleCriteria(
        domains=_domains(account),
        titles=tuple(t.strip() for t in request.titles if t.strip()),
        seniorities=tuple(request.seniorities),
        locations=tuple(loc.strip() for loc in request.locations if loc.strip()),
        keywords=(request.keywords or "").strip() or None,
        page=request.page,
        per_page=request.per_page,
    )
    candidates, total = await source.search_people(criteria)
    key = ProspectRecord.enrichment_data["provider_ids"][source.name].astext
    existing = dict(
        (await session.execute(select(key, ProspectRecord.id).where(key.in_([c.source_id for c in candidates])))).all()
    ) if candidates else {}
    return PeopleSearchResult(
        source=SourceInfo(name=source.name, is_demo=source.is_demo),
        items=[
            PersonCandidateRead(
                source_id=c.source_id,
                first_name=c.first_name,
                last_name=c.last_name,
                title=c.title,
                organization=c.organization,
                has_email=c.has_email,
                has_phone=c.has_phone,
                prospect_id=existing.get(c.source_id),
            )
            for c in candidates
        ],
        total=total,
        page=request.page,
        per_page=request.per_page,
    )


async def add_people(session: AsyncSession, actor: Actor, source: PeopleSource, request: AddPeopleRequest) -> AddPeopleResult:
    """Reveal the chosen people (a provider credit each) and add them to the account."""
    account = await _account(session, request.account_id)
    wanted = list(dict.fromkeys(request.source_ids))
    revealed = await source.reveal(wanted)
    facts = [revealed[source_id] for source_id in wanted if source_id in revealed]
    created, skipped = await prospects.create_prospects(session, actor, account, facts, source=source.name)
    return AddPeopleResult(created=len(created), skipped=skipped, not_found=len(wanted) - len(facts), prospect_ids=created)


def _run(prospect_id: uuid.UUID, actor: Actor, source: PeopleSource) -> EnrichmentRun:
    return EnrichmentRun(
        id=uuid.uuid4(),
        prospect_id=prospect_id,
        status="queued",
        source=source.name,
        requested_by_id=actor.user_id,
        fields_updated=[],
        created_at=datetime.now(timezone.utc),
    )


async def queue_prospect_enrichment(
    session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, source: PeopleSource
) -> tuple[EnrichmentRun, bool]:
    """A new run for the prospect, or the one already under way (False), so a second click doesn't spend a second credit."""
    await ensure_can_edit(session, actor, prospect_id)
    # Concurrent clicks queue one at a time, so the second sees the first's run.
    await session.execute(select(ProspectRecord.id).where(ProspectRecord.id == prospect_id).with_for_update())
    running = await session.scalar(under_way(EnrichmentRun.prospect_id == prospect_id))
    if running is not None:
        return running, False
    run = _run(prospect_id, actor, source)
    session.add(run)
    await session.commit()
    return run, True


async def queue_bulk_prospect_enrichment(
    session: AsyncSession, actor: Actor, prospect_ids: list[uuid.UUID], source: PeopleSource
) -> tuple[list[EnrichmentRun], int]:
    """A run per prospect the actor may edit that isn't already enriching; returns the runs and the skipped count."""
    wanted = list(dict.fromkeys(prospect_ids))
    p = ProspectRecord
    rows = await session.execute(select(p.id, p.assigned_to_id, p.sdr_id, p.lead_origin).where(p.id.in_(wanted)))
    editable = {row.id for row in rows if may_edit(actor, row.assigned_to_id, row.sdr_id, row.lead_origin)}
    busy = set(
        await session.scalars(
            select(EnrichmentRun.prospect_id).where(
                EnrichmentRun.prospect_id.in_(editable), EnrichmentRun.status.in_(("queued", "running"))
            )
        )
    )
    runs = [_run(prospect_id, actor, source) for prospect_id in wanted if prospect_id in editable and prospect_id not in busy]
    session.add_all(runs)
    await session.commit()
    return runs, len(wanted) - len(runs)


async def run_prospect_enrichment(sessions: SessionFactory, run_id: uuid.UUID, source: PeopleSource, bulk: bool = False) -> None:
    """Execute one queued prospect run after the response; every outcome is recorded on the run.

    One order for all three fields (gtm/modules/enrichment): what MoltSets can serve goes to it first, through the Contact Fixer, and Apollo fills what that leaves blank when
    its run ends. What MoltSets can't serve right now (phone tokens at the floor, the hourly limit, the fixer off) goes to Apollo straight away. Only a person's own click asks
    for a phone; a bulk selection asks for email and LinkedIn only.
    """
    async with sessions() as session:
        run = await session.get(EnrichmentRun, run_id)
        if run is None or run.status != "queued" or run.prospect_id is None:
            return
        run.status, run.started_at = "running", datetime.now(timezone.utc)
        await session.commit()
        try:
            prospect = await session.get(ProspectRecord, run.prospect_id)
            if prospect is None:
                raise NotFound("The prospect was deleted.")
            if run.requested_by_id:
                await bind_actor(session, run.requested_by_id)
            now = utc_now_naive()
            settings = await providers.load_settings(session)
            serve = await providers.availability(session, now)
            # A rep's click may ask for a phone; a bulk selection never does.
            blank = providers.blank_fields(prospect, phone=not bulk)
            moltsets = {field for field in blank if providers.moltsets_first(settings.order, field) and serve[field]}
            slot = await queueing.usable_slot(session, "fix_contact") if moltsets and prospect.company_id else None
            asked_moltsets: set[str] = set()
            holding = False
            if slot is not None:
                queued = await queueing.queue_run(session, slot, prospect.company_id, "fix_contact", now, section=await queueing.section_for(session, prospect.company_id), contact_id=prospect.id, started_by=run.requested_by_id, extra={"origin": "click", "enrichment_run": str(run.id)} if not bulk else None)
                asked_moltsets = moltsets
                # The click stays "looking" until the Contact Fixer's run ends and Apollo has filled what it left (gtm/modules/enrichment/hooks).
                holding = queued is not None and not bulk
            now_apollo = {field for field in blank if providers.apollo_may_fill(settings.order, field) and field not in asked_moltsets}
            unserved = sorted(field for field in blank if field not in asked_moltsets)
            reason = ("MoltSets (the Contact Fixer) isn't available" if moltsets and slot is None else f"MoltSets can't serve {', '.join(unserved)} right now") if unserved else None
            updated = await providers.apollo_fill(session, prospect.id, now_apollo, now, by=run.requested_by_id, reason=reason, force=not bulk, rest=not bulk, source=source)
            if settings.crustdata_fill_on and not holding:
                # The third step for a click answered at once (Studio wasn't asked): what Apollo left blank goes to Crustdata.
                from gtm.modules.enrichment import crustdata_fill

                if left := await crustdata_fill.still_blank(session, prospect.id, set(blank)):
                    updated = [*updated, *await crustdata_fill.crustdata_fill(session, prospect.id, left, now, by=run.requested_by_id, reason=reason, force=not bulk)]
            if settings.prospeo_fill_on and not holding:
                # The fourth step for a click answered at once: what Apollo and Crustdata left blank goes to Prospeo.
                from gtm.modules.enrichment import prospeo_fill

                if left := await prospeo_fill.still_blank(session, prospect.id, set(blank) & {"phone"}):  # only a mobile is asked of Prospeo
                    updated = [*updated, *await prospeo_fill.prospeo_fill(session, prospect.id, left, now, by=run.requested_by_id, reason=reason, force=not bulk)]
            run.fields_updated = updated
            if holding:
                await session.commit()
                return
            waiting = await providers.pending_reveal(session, prospect.id) if "phone" in now_apollo else None
            if waiting is not None:
                # Apollo is looking up the mobile number: it arrives by webhook, and the run stays "looking" until it does (or a few hours pass).
                waiting.enrichment_run_id = run.id
                await session.commit()
                return
            run.status = "succeeded"
        except Exception as exc:  # noqa: BLE001 - recorded on the run for the user to see
            await session.rollback()
            run = await session.get(EnrichmentRun, run_id)
            if run is None:
                return
            run.status, run.error = "failed", str(exc) or "Enrichment failed."
            log.warning("prospect enrichment run %s failed: %s", run_id, exc)
        run.finished_at = datetime.now(timezone.utc)
        await session.commit()


async def reenrich_in_background(sessions: SessionFactory, prospect_id: uuid.UUID, source: PeopleSource) -> None:
    """A re-enrich nobody clicked a button for: someone accepted a suggested task. The same order and the same run row as the button's."""
    async with sessions() as session:
        run = EnrichmentRun(id=uuid.uuid4(), prospect_id=prospect_id, status="queued", source=source.name, fields_updated=[], created_at=datetime.now(timezone.utc))
        session.add(run)
        await session.commit()
        run_id = run.id
    await run_prospect_enrichment(sessions, run_id, source)


async def run_prospect_batch(sessions: SessionFactory, run_ids: list[uuid.UUID], source: PeopleSource) -> None:
    """One after another, so a large selection doesn't burst the provider's rate limit. One person is a rep's click (the call queue's Re-enrich sends one); two or more are a bulk selection."""
    for run_id in run_ids:
        await run_prospect_enrichment(sessions, run_id, source, bulk=len(run_ids) > 1)


async def latest_prospect_runs(session: AsyncSession, prospect_id: uuid.UUID, limit: int = 5) -> list[EnrichmentRunRead]:
    runs = await session.scalars(
        select(EnrichmentRun).where(EnrichmentRun.prospect_id == prospect_id).order_by(EnrichmentRun.created_at.desc()).limit(limit)
    )
    return [run_read(run) for run in runs]
