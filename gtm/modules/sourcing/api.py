"""Sales and Partnership Account Sourcing: the research queues, their runs, and Settings → Agents & Workflows."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from gtm.integrations.studio import looks_like_id
from gtm.modules.sourcing import known, queue, queue_export, runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.schemas import (
    SourcedAccountDetail, ExclusionWindows, KnownDomain, MotionChange, MotionSettings, QueueFacets, QueuePage, QueueSort, RunPage, RunRead, RunStart, SectionOverview,
    SlotChange, SlotCheck, SlotCreate, SlotRead, SourcingSettingsView, WindowsChange, FxRates, PartnerSdrChange,
)  # fmt: skip
from gtm.modules.sourcing.vocabulary import MOTION_LABELS, MOTIONS, REVIEW_CAPABILITY, SECTION_OF, SHOWN_STATUSES, TEST_RUN_DEFAULTS, Motion, Section, may_review
from gtm.platform import access_log
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import Paging
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing", tags=["sourcing"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _may_review(actor: Actor, section: str) -> bool:
    return may_review(actor.can, section)


def _require_section(actor: Actor, section: str) -> None:
    if not _may_review(actor, section):
        raise Forbidden("This sourcing section isn't part of your role.")


def _require_set_up(actor: Actor) -> None:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up sourcing isn't part of your role.")


def queue_filters(
    section: Section, motion: Motion | None = None, status_filter: Annotated[list[str], Query(alias="status")] = [], verdict: str | None = None, tier: str | None = None, fit_type: str | None = None,
    confidence: str | None = None, money_band: str | None = None, ownership: str | None = None, region: str | None = None, category: Annotated[list[str], Query()] = [],
    negative: Annotated[str | None, Query(description='"any", or one negative signal type.')] = None, min_icp_fit: Annotated[int | None, Query(ge=0, le=10)] = None, min_intent: Annotated[int | None, Query(ge=0, le=10)] = None,
    min_revenue_usd: Annotated[float | None, Query(ge=0)] = None, min_funding_usd: Annotated[float | None, Query(ge=0)] = None, round_within_months: Annotated[int | None, Query(ge=1, le=240)] = None,
    min_impl_months: Annotated[float | None, Query(ge=0)] = None, ps_hiring: bool = False, has_past_context: bool = False, source: str | None = None, round_filter: Annotated[int | None, Query(alias="round")] = None,
    show_test: bool = False, q: str | None = None,
) -> queue.QueueFilters:  # fmt: skip
    return queue.QueueFilters(
        section=section, motion=motion, statuses=tuple(status_filter) if status_filter else SHOWN_STATUSES, verdict=verdict, tier=tier, fit_type=fit_type, confidence=confidence, money_band=money_band, ownership=ownership, region=region,
        categories=tuple(category), negative=negative, min_icp_fit=min_icp_fit, min_intent=min_intent, min_revenue_usd=min_revenue_usd, min_funding_usd=min_funding_usd, round_within_months=round_within_months,
        min_impl_months=min_impl_months, ps_hiring=ps_hiring, has_past_context=has_past_context, source=source, round=round_filter, show_test=show_test, q=q,
    )  # fmt: skip


Filters = Annotated[queue.QueueFilters, Depends(queue_filters)]


@router.get("/overview", response_model=SectionOverview)
async def get_sourcing_overview(section: Section, session: DbSession, actor: CurrentActor) -> SectionOverview:
    """Each motion's counts, its run going now, its last run and its schedule."""
    _require_section(actor, section)
    return await queue.overview(session, section, can_run=True, can_set_up=actor.can("manage_sourcing"))


@router.get("/queue", response_model=QueuePage)
async def list_sourcing_queue(filters: Filters, session: DbSession, actor: CurrentActor, paging: Paging, sort: QueueSort = "default") -> QueuePage:
    _require_section(actor, filters.section)
    items, total = await queue.list_queue(session, filters, sort, paging.limit, paging.offset)
    return QueuePage(items=items, total=total, limit=paging.limit, offset=paging.offset)


@router.get("/queue/facets", response_model=QueueFacets)
async def get_sourcing_queue_facets(section: Section, session: DbSession, actor: CurrentActor, motion: Motion | None = None, show_test: bool = False) -> QueueFacets:
    _require_section(actor, section)
    return await queue.facets(session, queue.QueueFilters(section=section, motion=motion, show_test=show_test))


async def _log_export(session: DbSession, actor: Actor, filters: queue.QueueFilters, count: int, kind: str) -> None:
    await access_log.record(session, actor_id=actor.user_id, action="export", summary=f"Exported {count} sourcing accounts as {kind}", detail={"section": filters.section, "motion": filters.motion})
    await session.commit()


@router.post("/queue/export", response_class=Response, responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
async def export_sourcing_queue(filters: Filters, session: DbSession, actor: CurrentActor, sort: QueueSort = "default") -> Response:
    """The queue as CSV, with its filters and order, in the workbook's columns. Every export is logged."""
    _require_section(actor, filters.section)
    content, count = await queue_export.as_csv(session, filters, sort)
    await _log_export(session, actor, filters, count, "CSV")
    return Response(content=content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="sourcing-{filters.motion or filters.section}.csv"'})


@router.get("/queue/export.xlsx", response_class=Response, responses={200: {"content": {XLSX: {"schema": {"type": "string", "format": "binary"}}}}})
async def export_sourcing_queue_xlsx(filters: Filters, session: DbSession, actor: CurrentActor, sort: QueueSort = "default") -> Response:
    """The same, as a workbook."""
    _require_section(actor, filters.section)
    content, count = await queue_export.as_xlsx(session, filters, sort)
    await _log_export(session, actor, filters, count, "XLSX")
    return Response(content=content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="sourcing-{filters.motion or filters.section}.xlsx"'})


@router.get("/queue/{account_id}", response_model=SourcedAccountDetail)
async def get_sourcing_account(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SourcedAccountDetail:
    found = await queue.detail(session, account_id)
    if found is None:
        raise NotFound("That sourced account doesn't exist.")
    _require_section(actor, found.section)
    return found


@router.post("/runs", response_model=RunRead, status_code=status.HTTP_202_ACCEPTED)
async def start_sourcing_run(body: RunStart, session: DbSession, actor: CurrentActor) -> RunRead:
    """Find new accounts, or a test run. It starts in Studio within a minute."""
    section = SECTION_OF[body.motion]
    if not (_may_review(actor, section) or actor.can("manage_sourcing")):
        raise Forbidden("This sourcing section isn't part of your role.")
    run = await runs.queue_run(
        session, body.motion, mock_run=body.mock_run, started_by=actor.user_id,
        target_qualified=body.target_qualified, max_researched=body.max_researched, max_rounds=body.max_rounds,
    )  # fmt: skip
    return queue.run_view(run, await queue.person_names(session, [run]))


@router.get("/runs", response_model=RunPage)
async def list_sourcing_runs(session: DbSession, actor: CurrentActor, paging: Paging, section: Section | None = None, motion: Motion | None = None) -> RunPage:
    """The run log, for the sections this person may see."""
    if actor.can("manage_sourcing"):
        allowed = list(REVIEW_CAPABILITY)
    else:
        allowed = [name for name in REVIEW_CAPABILITY if _may_review(actor, name)]
    if not allowed or (section and section not in allowed):
        raise Forbidden("This sourcing section isn't part of your role.")
    items, total = await queue.list_runs(session, [section] if section else allowed, motion, paging.limit, paging.offset, include_intent=actor.can("manage_sourcing") and not section)
    return RunPage(items=items, total=total, limit=paging.limit, offset=paging.offset)


@router.get("/known-domains", response_model=list[KnownDomain])
async def get_known_domains(section: Section, session: DbSession, actor: CurrentActor) -> list[KnownDomain]:
    """What research is told to skip. One list for both sections: a company already in the CRM is known to both."""
    _require_section(actor, section)
    return [KnownDomain(**entry) for entry in known.entries_for_api(await known.build(session, utc_now_naive().date()))]


async def _person(session: DbSession, user_id: uuid.UUID | None) -> PersonRef | None:
    person = await session.get(UserRecord, user_id) if user_id else None
    return PersonRef(id=person.id, name=person.name) if person else None


async def _settings_view(session: DbSession, actor: Actor) -> SourcingSettingsView:
    row = await sourcing_settings.load(session)
    last = await queue.last_runs_by_slot(session)
    slots = [
        SlotRead(
            key=slot.key, kind=slot.kind, studio_id=slot.studio_id, enabled=slot.enabled, schedule=slot.schedule, updated_at=slot.updated_at, last_run=last.get(slot.key), webhook_set=bool(slot.webhook_sealed), webhook_hint=sourcing_settings.webhook_hint(slot),
            max_run_minutes=slot.max_run_minutes, default_max_run_minutes=sourcing_settings.default_max_minutes(slot.key),
        )
        for slot in await sourcing_settings.slots(session)
    ]  # fmt: skip
    motions = [MotionSettings(motion=motion, label=MOTION_LABELS[motion], **sourcing_settings.motion_of(row, motion)) for motion in MOTIONS]
    return SourcingSettingsView(
        can_edit=actor.can("manage_sourcing"), fx_rates=FxRates(**sourcing_settings.rates_of(row)), connected=await runs.studio_connected(session), schedule_allowed=runs.schedule_allowed(), test_defaults=dict(TEST_RUN_DEFAULTS),
        slots=slots, motions=motions, windows=ExclusionWindows(**sourcing_settings.windows_of(row)),
        partner_default_sdr=await _person(session, row.partner_default_sdr_id),
    )  # fmt: skip


@router.get("/settings", response_model=SourcingSettingsView)
async def get_sourcing_settings(session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    _require_set_up(actor)
    return await _settings_view(session, actor)


@router.put("/settings/motions/{motion}", response_model=SourcingSettingsView)
async def save_sourcing_motion(motion: Motion, body: MotionChange, session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    _require_set_up(actor)
    await sourcing_settings.save_motion(session, actor.user_id, motion, body)
    return await _settings_view(session, actor)


@router.put("/settings/windows", response_model=SourcingSettingsView)
async def save_sourcing_windows(body: WindowsChange, session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    _require_set_up(actor)
    await sourcing_settings.save_windows(session, actor.user_id, body)
    return await _settings_view(session, actor)


@router.put("/settings/rates", response_model=SourcingSettingsView)
async def save_sourcing_rates(body: FxRates, session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    """Dollars for one of each currency, for comparing revenue and funding. Used for accounts researched from now on."""
    _require_set_up(actor)
    await sourcing_settings.save_rates(session, actor.user_id, body.model_dump())
    return await _settings_view(session, actor)


@router.put("/settings/partner-sdr", response_model=SourcingSettingsView)
async def save_partner_default_sdr(body: PartnerSdrChange, session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    """Default SDR for partner accounts: given to a partner account that has none when its AE is picked. Nothing existing changes."""
    _require_set_up(actor)
    await sourcing_settings.save_partner_sdr(session, actor.user_id, body.sdr_id)
    return await _settings_view(session, actor)


@router.post("/settings/slots", response_model=SourcingSettingsView, status_code=status.HTTP_201_CREATED)
async def add_sourcing_slot(body: SlotCreate, session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    _require_set_up(actor)
    await sourcing_settings.add_slot(session, actor.user_id, body)
    return await _settings_view(session, actor)


@router.put("/settings/slots/{key}", response_model=SourcingSettingsView)
async def save_sourcing_slot(key: str, body: SlotChange, session: DbSession, actor: CurrentActor) -> SourcingSettingsView:
    _require_set_up(actor)
    await sourcing_settings.save_slot(session, actor.user_id, key, body)
    return await _settings_view(session, actor)


@router.post("/settings/slots/{key}/check", response_model=SlotCheck)
async def check_sourcing_slot(key: str, session: DbSession, actor: CurrentActor) -> SlotCheck:
    """Only its format: Studio has no way to check a webhook or an agent without starting it."""
    _require_set_up(actor)
    slot = await sourcing_settings.get_slot(session, key)
    if slot.kind == "agent":
        if not slot.studio_id:
            return SlotCheck(ok=False, message="This job has no agent ID yet.")
        if not looks_like_id(slot.studio_id):
            return SlotCheck(ok=False, message="That doesn't look like an agent ID.")
        return SlotCheck(ok=None, message="The ID's format is right. Agent Studio can only confirm it when the agent runs.")
    if not slot.webhook_sealed:
        return SlotCheck(ok=False, message="This slot has no webhook yet.")
    return SlotCheck(ok=None, message="The webhook's format is right. Agent Studio can only confirm it when a run starts.")
