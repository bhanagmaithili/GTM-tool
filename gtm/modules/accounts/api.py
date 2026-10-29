from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from gtm.modules.accounts import opportunity, service
from gtm.modules.accounts.engagement import account_engagement
from gtm.modules.accounts.export import MAX_ROWS, export_csv
from gtm.modules.accounts.facets import CONTINENT_LABELS, VERDICT_LABELS
from gtm.modules.accounts.intent import account_signals
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.repo import AccountFilters
from gtm.modules.meetings import records as meeting_records
from gtm.modules.meetings.records import RecordMeetings
from gtm.modules.research import account as account_research_run
from gtm.modules.research import budget as research_budget
from gtm.modules.research import runs as research_runs
from gtm.modules.research import views as research_views
from gtm.modules.research.schemas import AccountResearchView, ResearchRun
from gtm.modules.accounts.schemas import (
    AccountDetail,
    AccountEngagement,
    AccountSignals,
    AccountListItem,
    AccountOptions,
    AccountPatch,
    AccountSort,
    AccountSummary,
    Option,
)
from gtm.modules.accounts.vocabulary import (
    DISPOSITION_LABELS,
    JOURNEY_STAGES,
    LANE_LABELS,
    QUIET_AFTER,
    STATUS_LABELS,
    TIER_LABELS,
    UNASSIGNED,
)
from gtm.platform.schemas import HistoryEntry
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import BackgroundSessions, DbSession
from gtm.platform import access_log
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.pagination import Page, Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/accounts", tags=["accounts"])


def _people(values: list[str], label: str) -> tuple[str, ...]:
    for value in values:
        if value != UNASSIGNED:
            try:
                uuid.UUID(value)
            except ValueError:
                raise Unprocessable(f"{label} must be a user id or {UNASSIGNED}.") from None
    return tuple(values)


def account_filters(
    actor: CurrentActor,
    q: str | None = None,
    mine: bool = False,
    ae: Annotated[list[str], Query()] = [],
    sdr: Annotated[list[str], Query()] = [],
    status: Annotated[list[str], Query()] = [],
    tier: Annotated[list[str], Query()] = [],
    disposition: Annotated[list[str], Query()] = [],
    lane: Annotated[list[str], Query()] = [],
    event: Annotated[list[str], Query()] = [],
    channel: Annotated[list[str], Query(description="Marketing channel: a key for any of its options, or key:option for one.")] = [],
    origin: Literal["marketing", "all"] | None = None,
    batch_id: uuid.UUID | None = None,
    enriched: bool | None = None,
    intent: Annotated[list[Literal["hot", "warm", "cold", "__empty__"]], Query()] = [],
    journey: Annotated[list[str], Query()] = [],
    touched: Literal["never", "quiet", "recent"] | None = None,
    hq: Annotated[
        list[Literal["asia", "africa", "europe", "australia", "north_america", "south_america", "other", "__empty__"]],
        Query(description="Headquarters continent; other = a country we don't recognise, __empty__ = no headquarters."),
    ] = [],
    prospects_min: Annotated[int | None, Query(ge=0)] = None,
    prospects_max: Annotated[int | None, Query(ge=0)] = None,
    verdict: Annotated[list[Literal["target", "watch", "exclude", "__empty__"]], Query(description="The research's verdict, else the imported file's.")] = [],
    researched: bool | None = None,
    domain_unresolved: bool | None = None,
) -> AccountFilters:
    return AccountFilters(
        q=q,
        mine_for=actor.user_id if mine else None,
        ae_ids=_people(ae, "ae"),
        sdr_ids=_people(sdr, "sdr"),
        statuses=tuple(status),
        tiers=tuple(tier),
        dispositions=tuple(disposition),
        lanes=tuple(lane),
        events=tuple(event),
        channels=tuple(channel),
        origin=origin,
        batch_id=batch_id,
        enriched=enriched,
        intent=tuple(intent),
        journey=tuple(journey),
        touched=touched,
        continents=tuple(hq),
        prospects_min=prospects_min,
        prospects_max=prospects_max,
        verdicts=tuple(verdict),
        researched=researched,
        domain_unresolved=domain_unresolved,
    )


Filters = Annotated[AccountFilters, Depends(account_filters)]


async def editable_account(account_id: uuid.UUID, actor: CurrentActor, session: DbSession) -> Actor:
    await service.ensure_can_edit(session, actor, account_id)
    return actor


@router.get("", response_model=Page[AccountListItem])
async def list_accounts(session: DbSession, filters: Filters, paging: Paging, sort: AccountSort = "recent"):
    return await service.list_accounts(session, filters, sort, paging)


@router.get("/summary", response_model=AccountSummary)
async def get_account_summary(session: DbSession, filters: Filters) -> AccountSummary:
    return await service.summarize(session, filters)


@router.get("/options", response_model=AccountOptions)
async def get_account_options(session: DbSession, _actor: CurrentActor) -> AccountOptions:
    configured = await session.scalar(text("SELECT event_options FROM workspace_settings WHERE id = 1"))
    events = {str(e.get("name") if isinstance(e, dict) else e) for e in configured or [] if e}
    used = await session.scalars(select(func.unnest(AccountRecord.events)).distinct())
    events.update(e for e in used if e)
    return AccountOptions(
        statuses=[Option(value=v, label=label) for v, label in STATUS_LABELS.items()],
        tiers=[Option(value=v, label=label) for v, label in TIER_LABELS.items()],
        dispositions=[Option(value=v, label=label) for v, label in DISPOSITION_LABELS.items()],
        lanes=[Option(value=v, label=label) for v, label in LANE_LABELS.items()],
        events=sorted(events, key=str.lower),
        journey_stages=list(JOURNEY_STAGES),
        quiet_after_days=QUIET_AFTER.days,
        continents=[Option(value=v, label=label) for v, label in CONTINENT_LABELS.items()],
        verdicts=[Option(value=v, label=label) for v, label in VERDICT_LABELS.items()],
        opportunity_fields=[Option(value=v, label=label) for v, label in opportunity.LABELS.items()],
    )


class AccountExport(BaseModel):
    ids: list[uuid.UUID] = Field(default=[], max_length=MAX_ROWS, description="Only these accounts (the picked rows); empty exports the whole filtered list.")


@router.post("/export", response_class=Response, responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
async def export_accounts(session: DbSession, actor: CurrentActor, filters: Filters, body: AccountExport, sort: AccountSort = "recent") -> Response:
    """The filtered list as CSV, in list order, with each imported account's own file columns at the end. Needs "Export lists"; logged."""
    if not actor.can("export_data"):
        raise Forbidden("Exports aren't part of your role.")
    if body.ids:
        filters = replace(filters, ids=tuple(body.ids))
    content = await export_csv(session, filters, sort)
    await access_log.record(session, actor_id=actor.user_id, action="export", summary=f"Exported {max(0, content.count(chr(10)) - 1)} accounts",
                            detail={"ids": len(body.ids), "sort": sort})  # fmt: skip
    await session.commit()
    name = f"accounts-{utc_now_naive():%Y-%m-%d}.csv"
    return Response(content="\ufeff" + content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/{account_id}", response_model=AccountDetail)
async def get_account(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountDetail:
    return await service.get_account(session, account_id)


@router.patch("/{account_id}", response_model=AccountDetail)
async def update_account(
    account_id: uuid.UUID,
    patch: AccountPatch,
    session: DbSession,
    actor: Annotated[Actor, Depends(editable_account)],
    source: Literal["manual", "linkedin"] = Query("manual", description="Where the values came from: typed in, or the company's LinkedIn page (the extension)."),
) -> AccountDetail:
    """Edit the account; research leaves every field saved here alone."""
    return await service.update_account(session, actor, account_id, patch, source=source)


@router.get("/{account_id}/history", response_model=list[HistoryEntry])
async def get_account_history(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor):
    return await service.get_history(session, account_id)


@router.get("/{account_id}/engagement", response_model=AccountEngagement)
async def get_account_engagement(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountEngagement:
    """The buying committee, who on the team knows the account, and how recently it was worked."""
    return await account_engagement(session, account_id)


@router.get("/{account_id}/meetings", response_model=RecordMeetings)
async def get_account_meetings(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> RecordMeetings:
    """The account's meetings and its deals': what's coming up, and what happened at each call, with who was there, who
    spoke, tl;dv's notes, the next steps and the result. A recorded call shows once, as its calendar meeting."""
    account = await session.get(AccountRecord, account_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    return await meeting_records.for_record(session, meeting_records.account_scope(account_id), utc_now_naive())


@router.get("/{account_id}/signals", response_model=AccountSignals)
async def get_account_signals(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountSignals:
    """Recotap intent, news, the research's buying signals and warm intros."""
    return await account_signals(session, account_id)


@router.get("/{account_id}/research", response_model=AccountResearchView)
async def get_account_research(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountResearchView:
    """The latest research: who they are, why now, buying signals, the Beacon angle, how to approach them, what we've tried
    and heard, and the fit, every point numbered to its sources. While a run is under way, ``run`` says so."""
    return await research_views.account(session, account_id)


@router.post("/{account_id}/research", response_model=ResearchRun, status_code=202)
async def start_account_research(
    account_id: uuid.UUID, session: DbSession, actor: CurrentActor, background: BackgroundTasks, sessions: BackgroundSessions
) -> ResearchRun:
    """Research the account with Claude on the web, our CRM history and Beacon's knowledge (no Apollo or Hunter credits; about a
    minute or two). A run already under way comes back instead of a second one."""
    await service.ensure_can_edit(session, actor, account_id)
    await research_budget.check(session, actor)
    brief, new = await research_runs.start(session, "account", actor.user_id, account_id=account_id)
    if new:
        background.add_task(account_research_run.research, sessions, brief.id, account_id, actor)
    return await research_views.run_view(session, brief)


