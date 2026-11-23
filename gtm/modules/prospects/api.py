from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from pydantic import BaseModel, Field

from gtm.modules.analytics import drill_links
from gtm.modules.engagement import service as engagement_service
from gtm.modules.engagement import store as engagement_store
from gtm.modules.engagement.schemas import EngagementDetail
from gtm.modules.meetings import records as meeting_records
from gtm.modules.meetings.records import RecordMeetings
from gtm.modules.prospect_runs.schemas import FindStarted
from gtm.modules.prospects import terms as search_terms
from gtm.modules.prospects import commands, decide, designation, history, intel, more_contacts, reach, restore, service, zones
from gtm.modules.prospects.repo import ProspectFilters
from gtm.modules.prospects.schemas import (
    DeletedProspect,
    ProspectDetail,
    ProspectHistoryEntry,
    ProspectIntel,
    ProspectListItem,
    ProspectOptions,
    ProspectReach,
    ProspectPatch,
    ProspectSort,
    ProspectSummary,
    TheirTime,
    ZoneCount,
)
from gtm.platform import workspace
from gtm.platform.assigned_window import AssignedWithin, assigned_cutoff
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.pagination import Page, Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/prospects", tags=["prospects"])

Many = Annotated[list[str], Query()]


async def prospect_filters(
    session: DbSession,
    actor: CurrentActor,
    q: str | None = None,
    exact: Annotated[bool, Query(description="With two or more names in q: each is an account's name or domain, a person's full name or an email, ignoring case and spaces.")] = False,
    mine: bool = False,
    owner: Many = [],
    ae: Many = [],
    sdr: Many = [],
    status: Many = [],
    account_status: Many = [],
    account_motion: Annotated[list[Literal["M1", "M2", "M3", "M4", "M5", "__empty__"]], Query(description="The account's motion (Sales M1, M2, M4; Partnerships M3, M5); __empty__ = not set.")] = [],
    persona: Many = [],
    tag: Annotated[list[uuid.UUID], Query(description="Rep tags: people who carry one (their own, or their account's).")] = [],
    designation: Annotated[list[str], Query(description="Job titles, exactly (any case).")] = [],
    designation_contains: Annotated[str | None, Query(max_length=100, description="Title has these words; VP, SVP and EVP read as vice president.")] = None,
    role: Annotated[list[str], Query(description="Buying role, or none.")] = [],
    prospect_status: Annotated[list[str], Query(description="ready, pending_review, rejected, suppressed, none, or do_not_contact.")] = [],
    sequence: Many = [],
    call: Many = [],
    linkedin: Many = [],
    email: Many = [],
    event: Many = [],
    channel: Annotated[list[str], Query(description="Marketing channel: a key for any of its options, or key:option for one.")] = [],
    account_id: uuid.UUID | None = None,
    outreach: Annotated[Literal["late"] | None, Query(description="late: a campaign step more than a working day past due and not done.")] = None,
    origin: Literal["marketing", "all"] | None = None,
    followup: Literal["today", "overdue", "week"] | None = None,
    assigned_within: Annotated[AssignedWithin | None, Query(description="Assigned to their current AE or SDR in the last 7, 30 or 90 days (a rolling window from now). Sales only: Partnerships' owners live on the company.")] = None,
    calls: Annotated[Literal["never", "not_since_sdr", "3plus"] | None, Query(description="never: nobody has ever called them. not_since_sdr: called, but not since their current SDR took them. 3plus: three or more calls since then.")] = None,
    meetings_booked: Annotated[bool, Query(description="Has a real meeting, coming up or held.")] = False,
    open_deal: Annotated[bool, Query(description="On a live deal someone is working now; Reprospect doesn't count.")] = False,
    ceo: Annotated[bool, Query(description="Their title says CEO or Chief Executive. Nothing adds them to a campaign by itself.")] = False,
    emails_opened: bool = False,
    tz: Annotated[str, Query(max_length=64, description="Your time zone, for 'today' and 'overdue'.")] = "UTC",
    phone: Annotated[Literal["has", "missing"] | None, Query(description="Has a number we don't know to be wrong, or doesn't.")] = None,
    needs_data: Annotated[bool, Query(description="Missing an email, LinkedIn or title, and not marked do not contact.")] = False,
    campaign: Annotated[Literal["in"] | None, Query(description="In a sequence right now.")] = None,
    zone: Annotated[list[str], Query(description="Where they are: us_pacific, us_mountain, us_central, us_eastern, canada, uk_ireland, europe, india, apac, other, unknown.")] = [],
    working_now: Annotated[bool, Query(description="A weekday, 08:00 to 17:30 where they are.")] = False,
    drill: Annotated[str | None, Query(description="A figure on My numbers: the people behind it (see analytics/drill.py).")] = None,
    drill_user: Annotated[uuid.UUID | None, Query(description="Whose figure; yours when empty. Someone else's needs the right to see every scorecard.")] = None,
    drill_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included, unless drill_from is set.")] = 7,
    drill_from: date | None = None,
    drill_to: date | None = None,
    drill_tz: Annotated[str | None, Query(max_length=64, description="The time zone the figure's days were counted in; the workspace's when empty. Only the Sales review sets it.")] = None,
) -> ProspectFilters:
    """Search ignores "mine": a rep can find any prospect before claiming it."""
    behind = await drill_links.optional_ids(session, actor, "people", drill, drill_user, drill_days, drill_from, drill_to, drill_tz)
    matched = await zones.matching(session, tuple(zone), working_now, utc_now_naive())
    return ProspectFilters(
        q=q,
        exact=exact,
        mine_for=actor.user_id if mine else None,
        owner_ids=tuple(owner),
        ae_ids=tuple(ae),
        sdr_ids=tuple(sdr),
        statuses=tuple(status),
        account_statuses=tuple(account_status),
        account_motions=tuple(account_motion),
        personas=tuple(persona),
        designations=tuple(designation),
        tags=tuple(tag),
        designation_contains=designation_contains,
        buying_roles=tuple(role),
        prospect_statuses=tuple(prospect_status),
        sequence_statuses=tuple(sequence),
        call_outcomes=tuple(call),
        linkedin_statuses=tuple(linkedin),
        email_states=tuple(email),
        events=tuple(event),
        channels=tuple(channel),
        account_id=account_id,
        outreach=outreach,
        origin=origin,
        followup=followup,
        assigned_since=None if workspace.current() == workspace.PARTNER else assigned_cutoff(assigned_within),
        calls=calls,
        meetings_booked=meetings_booked,
        emails_opened=emails_opened,
        tz=tz,
        phone=phone,
        open_deal=open_deal,
        ceo=ceo,
        needs_data=needs_data,
        campaign=campaign,
        zone_names=matched[0] if matched else None,
        zone_unknown=bool(matched and matched[1]),
        viewer=actor,
        ids=(tuple(behind) or (uuid.UUID(int=0),)) if behind is not None else (),
        drilled=behind is not None,
    )


Filters = Annotated[ProspectFilters, Depends(prospect_filters)]


@router.get("", response_model=Page[ProspectListItem])
async def list_prospects(session: DbSession, filters: Filters, paging: Paging, sort: ProspectSort = "recent"):
    """Everyone on the team sees every prospect; automated noise and parked accounts' prospects are left out."""
    return await service.list_prospects(session, filters, sort, paging)


@router.get("/search-terms", response_model=list[search_terms.TermFound])
async def get_search_terms(session: DbSession, filters: Filters) -> list[search_terms.TermFound]:
    """For a list of names in q: how many accounts and people each found, so one that found nothing shows. Empty for a single search."""
    return await search_terms.found(session, filters.q or "", filters)


@router.get("/summary", response_model=ProspectSummary)
async def get_prospect_summary(session: DbSession, filters: Filters) -> ProspectSummary:
    return await service.summarize(session, filters)


@router.get("/zone-counts", response_model=list[ZoneCount])
async def get_prospect_zone_counts(session: DbSession, filters: Filters) -> list[ZoneCount]:
    """How many people are in each time zone group, given every other filter."""
    return await zones.counts(session, filters)


@router.get("/their-times", response_model=list[TheirTime])
async def get_their_times(session: DbSession, _actor: CurrentActor, email: Annotated[list[str], Query(max_length=320)] = []) -> list[TheirTime]:
    return await zones.their_times(session, email[:20])


@router.get("/designations", response_model=list[designation.DesignationOption])
async def list_designations(
    session: DbSession, _actor: CurrentActor, q: str | None = Query(None, max_length=100, description="Words in the title; VP, SVP and EVP read as vice president."),
    sequence_id: uuid.UUID | None = Query(None, description="Only people in this sequence."), limit: int = Query(designation.MAX_OPTIONS, ge=1, le=designation.MAX_OPTIONS),
) -> list[designation.DesignationOption]:
    """The job titles people have, each with how many, for the Designation filter."""
    return await designation.options(session, q, sequence_id, limit)


@router.get("/options", response_model=ProspectOptions)
async def get_prospect_options(session: DbSession, _actor: CurrentActor) -> ProspectOptions:
    return await service.get_options(session)


@router.get("/deleted", response_model=list[DeletedProspect])
async def list_deleted_prospects(
    session: DbSession, actor: CurrentActor, q: Annotated[str | None, Query(max_length=100)] = None
) -> list[DeletedProspect]:
    """Prospects deleted for good, newest first: who deleted each, and when (admins, for Settings → Trash)."""
    return await history.deleted_prospects(session, actor, q)


@router.get("/{prospect_id}", response_model=ProspectDetail)
async def get_prospect(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> ProspectDetail:
    return await service.get_prospect(session, prospect_id)


@router.patch("/{prospect_id}", response_model=ProspectDetail)
async def update_prospect(
    prospect_id: uuid.UUID,
    patch: ProspectPatch,
    session: DbSession,
    actor: CurrentActor,
) -> ProspectDetail:
    """Phone, email and LinkedIn: any rep who sees the prospect (Rakesh, 5 Nov). Anything else: their AE or SDR, or an admin."""
    await service.ensure_can_edit_fields(session, actor, prospect_id, set(patch.model_dump(exclude_unset=True, exclude={"version"})))
    return await commands.update_prospect(session, actor, prospect_id, patch)


@router.get("/{prospect_id}/engagement", response_model=EngagementDetail)
async def get_prospect_engagement(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> EngagementDetail:
    """How the prospect is being worked and answering: the state and why, both sides' latest touches, 12 weeks of
    touches on each side, the channels and the latest touches (the meetings they're on included)."""
    await service.load(session, prospect_id)
    now = utc_now_naive()
    return await engagement_service.detail(session, await engagement_store.prospect(session, prospect_id, now), now)


@router.get("/{prospect_id}/meetings", response_model=RecordMeetings)
async def get_prospect_meetings(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RecordMeetings:
    """The meetings they were invited to: what's coming up, and what happened at each call, with who was there, who spoke,
    tl;dv's notes, the next steps and the result. A recorded call shows once, as its calendar meeting."""
    prospect = await service.load(session, prospect_id)
    return await meeting_records.for_record(session, meeting_records.prospect_scope(prospect_id, prospect.email), utc_now_naive(), viewer=actor.user_id)


@router.get("/{prospect_id}/intel", response_model=ProspectIntel)
async def get_prospect_intel(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> ProspectIntel:
    """What the agents say about them and their account: the Sourcing Qualifier's research, the Intent agent's latest check,
    recent signals, events, and any open deal. Empty until those have run."""
    return await intel.for_prospect(session, await service.load(session, prospect_id), utc_now_naive())


@router.post("/accounts/{account_id}/more-contacts", response_model=FindStarted, status_code=202)
async def ask_for_more_contacts(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FindStarted:
    """Retry prospecting: run the Prospecting Agent on this account again, passing in the people it already has and the rejected.
    For the account's AE or SDR and admins; one retry per account per rep unless an admin allows another. Spends MoltSets credits,
    and the credit budgets apply. What it finds waits for the review of whoever asked."""
    return await more_contacts.ask(session, actor, account_id, utc_now_naive())


@router.get("/accounts/{account_id}/retry", response_model=more_contacts.RetryState)
async def get_prospecting_retry(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> more_contacts.RetryState:
    """Whether you can run Retry prospecting on this account, and why not."""
    return await more_contacts.state(session, actor, account_id, utc_now_naive())


@router.post("/accounts/{account_id}/retry/allow", response_model=more_contacts.RetryState)
async def allow_prospecting_retry(account_id: uuid.UUID, body: more_contacts.AllowRetry, session: DbSession, actor: CurrentActor) -> more_contacts.RetryState:
    """An admin lets this rep run Retry prospecting once more on the account."""
    return await more_contacts.allow_more(session, actor, account_id, body.user_id, utc_now_naive())


class ProspectIds(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=decide.FIX_AT_ONCE)


class ProspectBulkReview(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    decision: Literal["approve", "reject"]
    reason: str | None = Field(None, max_length=500, description="Why they're rejected, if you want to say.")


@router.post("/review", response_model=decide.Reviewed)
async def review_prospects(body: ProspectBulkReview, session: DbSession, actor: CurrentActor) -> decide.Reviewed:
    """Approve or reject several people at once. Anyone you can't review is counted as skipped. Replace spends credits, so it's one person at a time."""
    return await decide.review_many(session, actor, body.ids, body.decision, utc_now_naive(), reason=body.reason)


@router.post("/fix-contacts", response_model=FindStarted, status_code=202)
async def fix_prospect_contacts(body: ProspectIds, session: DbSession, actor: CurrentActor) -> FindStarted:
    """Look up the missing email and LinkedIn for these people, leaving phone numbers out. Spends MoltSets credits, so reviewers start it, 50 at a time."""
    return await decide.fix_contacts(session, actor, body.ids, utc_now_naive())


class ProspectRestore(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    note: str | None = Field(None, max_length=500, description="Why they're coming back, kept on their timeline.")


@router.post("/restore", response_model=restore.Restored)
async def restore_prospects(body: ProspectRestore, session: DbSession, actor: CurrentActor) -> restore.Restored:
    """An admin takes back rejections: each person goes back to Waiting for review, decided by spec 51's rule, with a note on
    their timeline. Anyone who can't come back (not rejected, do not contact, their account Not a fit) is named with why."""
    return await restore.restore(session, actor, body.ids, utc_now_naive(), body.note)


class ProspectReview(BaseModel):
    decision: Literal["approve", "reject", "replace"]
    reason: str | None = Field(None, max_length=500, description="Why they're rejected, if you want to say.")
    buying_role: str | None = Field(None, description="Change their buying role as you decide: economic_buyer, champion, second_budget, signer or adjacent.")


@router.post("/{prospect_id}/review", response_model=FindStarted)
async def review_prospect(prospect_id: uuid.UUID, body: ProspectReview, session: DbSession, actor: CurrentActor) -> FindStarted:
    """Answer "Waiting for review". Replace rejects them and looks for someone else at the account, which spends MoltSets credits."""
    return await decide.review(session, actor, prospect_id, body.decision, utc_now_naive(), reason=body.reason, buying_role=body.buying_role)


@router.post("/{prospect_id}/find-email", response_model=FindStarted, status_code=202)
async def find_prospect_email(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FindStarted:
    """Ask the Contact Fixer for this person's email. Spends MoltSets credits."""
    return await decide.find_email(session, actor, prospect_id, utc_now_naive())


@router.get("/{prospect_id}/reach", response_model=ProspectReach)
async def get_prospect_reach(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ProspectReach:
    """Whether Email, Call and LinkedIn are live for them, and why not. The same rule the send route checks."""
    return await reach.for_prospect(session, prospect_id)


@router.get("/{prospect_id}/history", response_model=list[ProspectHistoryEntry])
async def get_prospect_history(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[ProspectHistoryEntry]:
    """Who added, changed or deleted the prospect, and when, from both change logs, newest first."""
    return await history.history_for(session, actor, prospect_id)
