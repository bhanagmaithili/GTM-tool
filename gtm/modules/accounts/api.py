from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from gtm.modules.analytics import drill_links
from gtm.modules.accounts import partner_vocabulary  # noqa: F401  registers Partnerships' tags (46.4a)
from gtm.modules.accounts import industry as industries
from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts.motion_api import router as motion_router
from gtm.modules.accounts import agents, icp_verdict, not_a_fit, opportunity, service
from gtm.modules.prospects import deciders
from gtm.modules.accounts.campaign_people import CampaignPeople, CampaignPeopleIn, campaign_people
from gtm.modules.accounts.engagement import account_engagement
from gtm.modules.accounts.export import MAX_ROWS, export_csv
from gtm.modules.accounts.facets import CONTINENT_LABELS, VERDICT_LABELS
from gtm.modules.accounts.intent import account_signals
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts import repo
from gtm.modules.accounts.names import terms_of
from gtm.modules.accounts.repo import AccountFilters
from gtm.modules.meetings import records as meeting_records
from gtm.modules.meetings.records import RecordMeetings
from gtm.modules.research import views as research_views
from gtm.modules.research.schemas import AccountResearchView
from gtm.modules.sourcing import queue as sourcing_queue
from gtm.modules.sourcing.queue_schemas import SourcedAccountDetail
from gtm.modules.accounts.schemas import AccountDetail, AccountEngagement, AccountSignals, AccountListItem, AccountOptions, AccountPatch, AccountSort, OutreachFilter, AccountSummary, Option
from gtm.modules.accounts.vocabulary import DISPOSITION_LABELS, JOURNEY_STAGES, LANE_LABELS, QUIET_AFTER, STATUS_LABELS, TIER_LABELS, UNASSIGNED
from gtm.platform.schemas import HistoryEntry
from gtm.platform.assigned_window import AssignedWithin, assigned_cutoff
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform import access_log
from gtm.platform.errors import Forbidden, Gone, NotFound, Unprocessable
from gtm.platform.pagination import Page, Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/accounts", tags=["accounts"])
router.include_router(motion_router)
_NOTHING = uuid.UUID(int=0)  # a drill link to an empty set lists nothing, not everything


def _people(values: list[str], label: str) -> tuple[str, ...]:
    for value in values:
        if value != UNASSIGNED:
            try:
                uuid.UUID(value)
            except ValueError:
                raise Unprocessable(f"{label} must be a user id or {UNASSIGNED}.") from None
    return tuple(values)


async def account_filters(
    actor: CurrentActor,
    session: DbSession,
    q: str | None = None,
    exact: Annotated[bool, Query(description="With two or more names in q: each is an account's name or domain, ignoring case, spaces and endings like Inc.")] = False,
    mine: bool = False,
    ae: Annotated[list[str], Query()] = [],
    sdr: Annotated[list[str], Query()] = [],
    status: Annotated[list[str], Query()] = [],
    tier: Annotated[list[str], Query()] = [],
    disposition: Annotated[list[str], Query()] = [],
    lane: Annotated[list[str], Query()] = [],
    event: Annotated[list[str], Query()] = [],
    channel: Annotated[list[str], Query(description="Marketing channel: a key for any of its options, or key:option for one.")] = [],
    origin: Literal["marketing", "sales", "all"] | None = None,
    batch_id: uuid.UUID | None = None,
    enriched: bool | None = None,
    fit: Annotated[list[Literal["A", "B", "C", "__empty__"]], Query(description="Sourcing 1's tier.")] = [],
    agent_intent: Annotated[list[Literal["high", "low", "__empty__"]], Query(description="Intent 1's latest score: high is 6 or more; __empty__ = not checked.")] = [],
    intent: Annotated[list[Literal["hot", "warm", "cold", "__empty__"]], Query(description="Recotap's intent level.")] = [],
    journey: Annotated[list[str], Query()] = [],
    touched: Literal["never", "quiet", "recent"] | None = None,
    assigned_within: Annotated[AssignedWithin | None, Query(description="Assigned to its current AE or SDR in the last 7, 30 or 90 days (a rolling window from now).")] = None,
    hq: Annotated[
        list[Literal["asia", "africa", "europe", "australia", "north_america", "south_america", "other", "__empty__"]],
        Query(description="Headquarters continent; other = a country we don't recognise, __empty__ = no headquarters."),
    ] = [],
    prospects_min: Annotated[int | None, Query(ge=0)] = None,
    prospects_max: Annotated[int | None, Query(ge=0)] = None,
    verdict: Annotated[list[Literal["target", "watch", "exclude", "__empty__"]], Query(description="The research's verdict, else the imported file's.")] = [],
    researched: bool | None = None,
    domain_unresolved: bool | None = None,
    open_deal: Annotated[bool | None, Query(description="True: a live deal someone is working now; Reprospect doesn't count.")] = None,
    industry: Annotated[list[str], Query(description="The account's industry, exactly (any case); (No industry) for blank.")] = [], industry_contains: Annotated[str | None, Query(max_length=100, description="Industry has these words.")] = None,
    tag: Annotated[list[uuid.UUID], Query(description="Rep tags on the account itself (a person's tag is found on Prospects).")] = [], designation: Annotated[list[str], Query(description="Accounts with a person whose job title is exactly one of these (any case).")] = [],
    designation_contains: Annotated[str | None, Query(max_length=100, description="Accounts with a person whose title has these words; VP, SVP and EVP read as vice president.")] = None,
    outreach: Annotated[OutreachFilter | None, Query(description="How its campaigns are going. on_time takes in those not started yet, as nothing's overdue on them either. idle: no campaign was ever set up, and it isn't parked, held or on a live deal.")] = None,
    motion: Annotated[list[Literal["M1", "M2", "M4", "__empty__"]], Query(description="The account's Sales motion; __empty__ = not set.")] = [],
    abm_tier: Annotated[list[Literal["tier_1", "tier_2", "tier_3", "__empty__"]], Query(description="The account's ABM tier; __empty__ = not on the hunt list.")] = [],
    set_aside: Annotated[Literal["do_not_target", "review_later"] | None, Query(description="Someone's said to leave it alone: marked do not target, or ignored until a later date.")] = None,
    drill: Annotated[str | None, Query(description="A figure on My numbers: the accounts behind it (see analytics/drill.py).")] = None,
    drill_user: Annotated[uuid.UUID | None, Query(description="Whose figure; yours when empty. Someone else's needs the right to see every scorecard.")] = None,
    drill_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included, unless drill_from is set.")] = 7,
    drill_from: date | None = None,
    drill_to: date | None = None,
    drill_tz: Annotated[str | None, Query(max_length=64, description="The time zone the figure's days were counted in; the workspace's when empty. Only the Sales review sets it.")] = None,
) -> AccountFilters:
    behind = await drill_links.optional_ids(session, actor, "accounts", drill, drill_user, drill_days, drill_from, drill_to, drill_tz)
    return AccountFilters(
        ids=tuple(behind) or (_NOTHING,) if behind is not None else (),
        q=q,
        exact=exact,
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
        fit=tuple(fit),
        agent_intent=tuple(agent_intent),
        intent=tuple(intent),
        journey=tuple(journey),
        touched=touched,
        assigned_since=assigned_cutoff(assigned_within),
        continents=tuple(hq),
        prospects_min=prospects_min,
        prospects_max=prospects_max,
        verdicts=tuple(verdict),
        researched=researched,
        domain_unresolved=domain_unresolved,
        open_deal=open_deal,
        outreach=outreach,
        industries=tuple(industry), industry_contains=industry_contains, designations=tuple(designation), designation_contains=designation_contains,
        tags=tuple(tag), viewer_id=actor.user_id,
        set_aside=set_aside,
        motions=tuple(motion), abm_tiers=tuple(abm_tier),
    )


Filters = Annotated[AccountFilters, Depends(account_filters)]


async def editable_account(account_id: uuid.UUID, actor: CurrentActor, session: DbSession) -> Actor:
    await service.ensure_can_edit(session, actor, account_id)
    return actor


@router.get("", response_model=Page[AccountListItem])
async def list_accounts(session: DbSession, filters: Filters, paging: Paging, sort: AccountSort = "recent"):
    return await service.list_accounts(session, filters, sort, paging)


class AccountTermFound(BaseModel):
    term: str
    accounts: int = Field(description="Accounts with exactly this name or domain, before any other filter.")


@router.get("/search-terms", response_model=list[AccountTermFound])
async def get_account_search_terms(session: DbSession, filters: Filters) -> list[AccountTermFound]:
    """For a list of names in q: how many accounts each found, so one that found nothing shows. Empty for a single search."""
    terms = terms_of(filters.q or "")
    if len(terms) < 2:
        return []
    return [AccountTermFound(term=term, accounts=await repo.count_matching(session, AccountFilters(q=term, exact=True))) for term in terms]


@router.get("/summary", response_model=AccountSummary)
async def get_account_summary(session: DbSession, filters: Filters) -> AccountSummary:
    return await service.summarize(session, filters)


@router.get("/industries", response_model=list[industries.IndustryOption])
async def list_industries(session: DbSession, _actor: CurrentActor, q: str | None = Query(None, max_length=100), limit: int = Query(industries.MAX_OPTIONS, ge=1, le=industries.MAX_OPTIONS)):  # fmt: skip
    """The industries accounts have, each with how many accounts, for the Industry filter."""
    return await industries.options(session, q, limit)


@router.get("/options", response_model=AccountOptions)
async def get_account_options(session: DbSession, _actor: CurrentActor) -> AccountOptions:
    configured = await session.scalar(text("SELECT event_options FROM workspace_settings WHERE id = 1"))
    events = {str(e.get("name") if isinstance(e, dict) else e) for e in configured or [] if e}
    used = await session.scalars(select(func.unnest(AccountRecord.events)).distinct())
    events.update(e for e in used if e)
    return AccountOptions(
        statuses=[Option(value=v, label=label) for v, label in STATUS_LABELS.items()],
        tiers=[Option(value=v, label=label) for v, label in TIER_LABELS.items()],
        dispositions=[Option(value="do_not_target", label=DISPOSITION_LABELS["do_not_target"])],
        lanes=[Option(value=v, label=label) for v, label in LANE_LABELS.items()],
        events=sorted(events, key=str.lower),
        journey_stages=list(JOURNEY_STAGES),
        quiet_after_days=QUIET_AFTER.days,
        continents=[Option(value=v, label=label) for v, label in CONTINENT_LABELS.items()],
        verdicts=[Option(value=v, label=label) for v, label in VERDICT_LABELS.items()],
        opportunity_fields=[Option(value=v, label=label) for v, label in opportunity.LABELS.items()],
        motions=[Option(value=m, label=account_motion.label(m) or m) for m in account_motion.motions_for("sales")],
    )


class AccountExport(BaseModel):
    ids: list[uuid.UUID] = Field(default=[], max_length=MAX_ROWS, description="Only these accounts (the picked rows); empty exports the whole filtered list.")


@router.post("/campaign-people", response_model=CampaignPeople)
async def get_campaign_people(session: DbSession, _actor: CurrentActor, body: CampaignPeopleIn) -> CampaignPeople:
    """The people at the picked accounts a sequence could take (all, or only those never in one), and how many enrollments are running there."""
    return await campaign_people(session, body)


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
async def get_account_meetings(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RecordMeetings:
    """The account's meetings and its deals': what's coming up, and what happened at each call, with who was there, who
    spoke, tl;dv's notes, the next steps and the result. A recorded call shows once, as its calendar meeting."""
    account = await session.get(AccountRecord, account_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    return await meeting_records.for_record(session, meeting_records.account_scope(account_id), utc_now_naive(), viewer=actor.user_id)


@router.get("/{account_id}/signals", response_model=AccountSignals)
async def get_account_signals(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountSignals:
    """Intent 1's score, open alert and signals, the Recotap activity that feeds it, and warm intros."""
    return await account_signals(session, account_id)


@router.get("/{account_id}/sourcing", response_model=SourcedAccountDetail | None)
async def get_account_sourcing(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> SourcedAccountDetail | None:
    """What Sourcing 1 found when it qualified the account, for whoever works it. The reviewers' thread stays on Sales Sourcing."""
    row = await agents.evidence_row(session, account_id)
    found = await sourcing_queue.detail(session, row) if row else None
    return found.model_copy(update={"thread": [], "deliveries": [], "comments": 0}) if found else None


@router.get("/{account_id}/research", response_model=AccountResearchView)
async def get_account_research(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountResearchView:
    """The CRM's earlier AI research, from before the agents: who they are, why now, buying signals, the Beacon angle, how to
    approach them, what we'd tried and heard, and the fit. Kept to read; nothing starts a new one."""
    return await research_views.account(session, account_id)


@router.post("/{account_id}/research", include_in_schema=False)
async def account_research_moved(account_id: uuid.UUID, _actor: CurrentActor) -> None:
    """Retired. An explicit 410, so a tab left open gets a clear message and starts no paid run."""
    raise Gone("Account research moved to the agents: Sourcing 1 researches each account, and Intent 1 keeps its signals current.")




# ── Spec 51: the account's ICP verdict and Not a fit ─────────────────────────


class IcpState(BaseModel):
    check: Literal["needed", "checking", "done", "failed"] | None = Field(description="needed until it has a verdict; None for accounts from before spec 51 or from Sales Sourcing.")
    gated: bool = Field(description="True while it needs a verdict: no prospecting, and none of its people in a queue.")
    verdict: str | None
    motion: str | None
    tier: str | None
    reason: str | None
    checked_at: datetime | None
    not_a_fit: bool = Field(description="Parked as Not a fit with this reason, undoable by an admin.")
    not_a_fit_reason: str | None


class IcpVerdictIn(BaseModel):
    verdict: Literal["Target", "Needs review", "Non-target"]
    motion: Literal["M1", "M2", "M3", "M4", "M5"] | None = None
    tier: Literal["A", "B", "C"] | None = None
    reason: str | None = Field(None, max_length=2000)


class NotAFitIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=5, max_length=500, description="Why it isn't a fit. Its prospects are rejected with \"Account not a fit: <reason>\".")


class NotAFitUndone(BaseModel):
    prospects_restored: int


def _may_judge_fit(actor: Actor) -> None:
    if not deciders.reviews_sales(actor):
        raise Forbidden("Setting an account's ICP verdict or Not a fit is for admins and Annie (sales sourcing reviewers).")


async def _icp_state(session, account: AccountRecord) -> IcpState:
    record = await not_a_fit.open_record(session, account.id) if account.account_status == not_a_fit.STATUS else None
    return IcpState(
        check=account.icp_check, gated=await icp_verdict.is_gated(session, account.id), verdict=account.icp_verdict, motion=account.icp_motion, tier=account.icp_verdict_tier,
        reason=account.icp_reason, checked_at=account.icp_checked_at, not_a_fit=record is not None, not_a_fit_reason=record.reason if record else None,
    )  # fmt: skip


async def _live_account(session, account_id: uuid.UUID) -> AccountRecord:
    account = await session.get(AccountRecord, account_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    return account


@router.get("/{account_id}/icp", response_model=IcpState)
async def get_account_icp(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> IcpState:
    """The account's own ICP verdict, whether it still needs one before it's prospected, and whether it's Not a fit."""
    return await _icp_state(session, await _live_account(session, account_id))


@router.post("/{account_id}/icp", response_model=IcpState)
async def set_account_icp(account_id: uuid.UUID, body: IcpVerdictIn, session: DbSession, actor: CurrentActor) -> IcpState:
    """Set the verdict by hand (admins and Annie), while the Sourcing 3 qualifier is off. Non-target makes the account Not a fit
    and rejects its prospects with the reason."""
    _may_judge_fit(actor)
    account = await _live_account(session, account_id)
    from gtm.modules.sourcing import returning

    now = utc_now_naive()
    # A returning account's verdict set by hand counts as its re-qualification; its Non-target is only recorded (Rakesh, 5 Nov).
    back = await returning.is_returning(session, account.id)
    await icp_verdict.set_verdict(session, account, body.verdict, motion=body.motion, tier=body.tier, reason=body.reason, by=actor.user_id, now=now, park=not back)
    if back:
        await returning.decided(session, account.id, body.verdict, body.reason, now)
    await session.commit()
    return await _icp_state(session, account)


@router.post("/not-a-fit", response_model=not_a_fit.NotAFitResult)
async def mark_accounts_not_a_fit(body: NotAFitIn, session: DbSession, actor: CurrentActor) -> not_a_fit.NotAFitResult:
    """Bulk Not a fit (admins and Annie): parks each account with the reason and rejects its prospects, so they leave every queue.
    Nothing is deleted. An account with a live deal is skipped and named."""
    _may_judge_fit(actor)
    result = await not_a_fit.mark_many(session, body.ids, " ".join(body.reason.split()), actor.user_id, utc_now_naive())
    await session.commit()
    return result


@router.post("/{account_id}/not-a-fit/undo", response_model=NotAFitUndone)
async def undo_account_not_a_fit(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> NotAFitUndone:
    """An admin undoes Not a fit: the account's status comes back, and so do the prospects it rejected, unless someone has decided them since."""
    if actor.impersonated_by or not actor.is_admin:
        raise Forbidden("Undoing Not a fit is for admins.")
    account = await _live_account(session, account_id)
    if await not_a_fit.open_record(session, account.id) is None:
        raise Unprocessable("This account isn't marked Not a fit by this tool, so there's nothing to undo.")
    restored = await not_a_fit.undo(session, account, actor.user_id, utc_now_naive())
    await session.commit()
    return NotAFitUndone(prospects_restored=restored)
