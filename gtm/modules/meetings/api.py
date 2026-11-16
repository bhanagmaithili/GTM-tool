"""Meetings: the list (upcoming, needing an outcome, past), one meeting with its prep and outcome, and the picklists.

Reads, and the fallback prep. Creating, editing, linking, outcomes and call levels write through the classic
/api/v1/meetings endpoints, which own the calendar locks and the deal-contact linking.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Query
from sqlalchemy import Text, and_, cast, false, func, or_, select

from gtm.modules.context import service as context_service
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import attendance, notetaker, recordings, repo, vocabulary, work
from gtm.modules.meetings.levels import suggest_level
from gtm.modules.accounts import segment
from gtm.modules.meetings.repo import companies, meetings
from gtm.modules.plan import links as plan_links
from gtm.modules.meetings.schemas import (
    AgentResearch, IgnoreMeetingIn, MeetingHidden, MeetingLevel, MeetingCounts, MeetingDetail, MeetingList, MeetingOptions, MeetingView, MeetingOutcome, NotetakerNote, PastMeeting,
)  # fmt: skip
from gtm.modules.research import budget, runs
from gtm.modules.research import notes as prep_notes
from gtm.modules.research import meeting as meeting_prep
from gtm.modules.research import views as research_views
from gtm.modules.research.schemas import MeetingPrepView, PrepContext, PrepNotesIn, ResearchRun
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import BackgroundSessions, DbSession
from gtm.platform.errors import BadRequest, NotFound
from gtm.platform.picklists import options
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/meetings", tags=["meetings"])

SOON = timedelta(hours=24)
PREVIOUS = 5


@router.get("/options", response_model=MeetingOptions)
async def get_meeting_options(session: DbSession, actor: CurrentActor) -> MeetingOptions:
    e = vocabulary.ENTITY
    return MeetingOptions(
        types=await options(session, e, "type"), outcomes=await options(session, e, "outcome"),
        call_levels=await options(session, e, "call_level"), zippy_documents=await options(session, e, "zippy_document"),
    )  # fmt: skip


@router.get("", response_model=MeetingList)
async def list_meetings(
    session: DbSession,
    actor: CurrentActor,
    view: MeetingView = "upcoming",
    scope: Literal["mine", "team"] = "mine",
    rep: str | None = Query(None, description='A teammate\'s id, or "unassigned".'),
    q: str | None = Query(None, max_length=200, description="Title, account, or an attendee's name or email."),
    meeting_type: list[str] = Query([], alias="type"),
    level: list[str] = Query([], description='L1, L2, L3 or "none".'),
    prep: Literal["ready", "missing", "review"] | None = Query(None, description="missing: a brief should come and hasn't. review: no account or no deal."),
    source: list[str] = Query([], description="google_calendar, tldv, fireflies or manual."),
    abm_tier: list[segment.TierValue] = Query([], description="Only meetings with an account on this ABM tier; __empty__ = not on the hunt list."),
    segment_motion: list[segment.SegmentValue] = Query([], alias="segment", description="Only meetings with an account in this segment (its Sales motion); __empty__ = not set."),
    internal: Literal["exclude", "only", "include"] = "exclude",
    hidden: Literal["exclude", "only", "needs_account"] = Query(
        "exclude", description="only: customers' calls, what someone ignored and calls with nobody outside Beacon. needs_account: no account or deal yet. The list otherwise leaves both out."
    ),
    plan: str | None = Query(None, description="The first meetings behind a Quota figure (counted, pending, qualified, self_sourced, marked, waiting, waiting_all, waiting_no_sdr), or held / roi_review for an AE's held meetings."),
    plan_user: uuid.UUID | None = Query(None, description="Whose figure; yours when empty. Someone else's needs the right to see every scorecard."),
    plan_period: Literal["week", "month", "quarter"] = "month",
    plan_on: date | None = Query(None, description="A day in the period the figure covers; today when empty."),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    part: Literal["all", "list", "summary"] = Query(
        "all",
        description="list: just the rows and the total for this view, so the page can show them first. summary: just the three counts, the next meeting and the in-24-hours counts. all: both.",
    ),
) -> MeetingList:
    """Upcoming soonest first; the rest newest first. Mine is what's on my calendar or my deals and accounts."""
    now = utc_now_naive()
    m = meetings
    # Each workspace lists its own meetings (46.8).
    # Only the meetings you're in, whoever you are (gtm.modules.mailboxes.privacy).
    viewer = await privacy.viewer(session, actor.user_id)
    scoped = [workspace.mine(m.c.workspace), privacy.meetings_seen(m, viewer), *([repo.mine(actor.user_id)] if scope == "mine" else [])]
    if internal == "exclude":
        scoped.append(m.c.is_internal.is_not(True))
    elif internal == "only":
        scoped.append(m.c.is_internal.is_(True))
    is_work = m.c.id.not_in(work.hidden_ids())
    # One that sounds like a sale stays on the list asking to be linked, though it isn't work yet, so it's not asking for an outcome.
    in_front = or_(is_work, m.c.id.in_(work.to_link_ids()))
    wanted = {"exclude": in_front, "only": m.c.id.in_(work.settled_ids()), "needs_account": m.c.id.in_(work.needs_account_ids())}
    filters = [*scoped, wanted[hidden]]

    def in_view(name: MeetingView):
        return and_(repo.view_filter(name, now), is_work, m.c.id.not_in(work.hold_ids())) if name == "needs_outcome" and hidden == "exclude" else repo.view_filter(name, now)

    if rep == "unassigned":
        filters.append(repo.rep_column().is_(None))
    elif rep:
        try:
            filters.append(repo.rep_column() == uuid.UUID(rep))
        except ValueError as error:
            raise BadRequest('rep must be a teammate\'s id or "unassigned"') from error
    if q and q.strip():
        like = f"%{q.strip()}%"
        filters.append(or_(m.c.title.ilike(like), companies.c.name.ilike(like), cast(m.c.attendees, Text).ilike(like)))
    if meeting_type:
        filters.append(m.c.meeting_type.in_(meeting_type))
    if level:
        named = [value for value in level if value != "none"]
        filters.append(or_(m.c.call_level.in_(named), m.c.call_level.is_(None)) if "none" in level else m.c.call_level.in_(named))
    if prep == "ready":
        filters.append(repo.has_prep())
    elif prep == "missing":
        filters.append(and_(repo.brief_due(), ~repo.has_prep()))
    elif prep == "review":
        filters.append(repo.needs_review())
    if source:
        filters.append(func.coalesce(m.c.external_source, "manual").in_(source))
    for clause in (segment.one_of(companies.c.abm_tier, abm_tier), segment.one_of(companies.c.motion, segment_motion)):
        if clause is not None:
            filters.append(clause)
    plan_points = plan_total = plan_private = None
    if plan:
        behind = await plan_links.meeting_list(session, actor, plan, plan_user, plan_period, plan_on)
        plan_points, plan_total = behind.points, len(behind.ids)
        filters.append(m.c.id.in_(behind.ids))
        # What the figure counts that this viewer's privacy hides, so the page can say so instead of coming up short without a word.
        plan_private = await session.scalar(repo.base_query().with_only_columns(func.count()).where(m.c.id.in_(behind.ids), func.coalesce(privacy.meetings_seen(m, viewer), false()).is_(False))) or 0

    counts = MeetingCounts(upcoming=0, needs_outcome=0, past=0)
    rows: list[Any] = []
    if part == "list":
        # Only this view's count, which the pager needs: the three chips and the notices come in a second request.
        total = (await session.execute(repo.base_query().with_only_columns(func.count()).where(*filters, in_view(view)))).scalar_one()
    else:
        counted = (
            await session.execute(
                repo.base_query()
                .with_only_columns(*(func.count().filter(in_view(v)) for v in ("upcoming", "needs_outcome", "past")))
                .where(*filters)
            )
        ).one()
        counts = MeetingCounts(upcoming=counted[0], needs_outcome=counted[1], past=counted[2])
        total = getattr(counts, view)
    if part != "summary":
        order = m.c.scheduled_at.asc().nulls_last() if view == "upcoming" else m.c.scheduled_at.desc().nulls_last()
        rows = (await session.execute(repo.base_query().where(*filters, in_view(view)).order_by(order, m.c.id).limit(limit).offset(offset))).all()
    next_row = None
    review_soon = needs_account_soon = 0
    if part != "list":
        upcoming = repo.base_query().where(*scoped, in_front, repo.view_filter("upcoming", now), m.c.scheduled_at.is_not(None))
        next_row = (await session.execute(upcoming.order_by(m.c.scheduled_at).limit(1))).first()
        review_soon = await session.scalar(
            repo.base_query().with_only_columns(func.count()).where(*scoped, is_work, repo.is_open(), m.c.scheduled_at >= now, m.c.scheduled_at < now + SOON, repo.needs_review())
        )
        needs_account_soon = await session.scalar(
            repo.base_query().with_only_columns(func.count()).where(*scoped, m.c.id.in_(work.needs_account_ids()), repo.is_open(), m.c.scheduled_at >= now, m.c.scheduled_at < now + SOON)
        )
    items = await repo.to_items(session, [*rows, *([next_row] if next_row else [])])
    return MeetingList(
        items=items[: len(rows)], total=total, counts=counts,
        next=items[len(rows)] if next_row else None, review_soon=review_soon or 0, needs_account_soon=needs_account_soon or 0, plan_points=plan_points, plan_total=plan_total, plan_private=plan_private,
    )  # fmt: skip


@router.get("/{meeting_id}", response_model=MeetingDetail)
async def get_meeting(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MeetingDetail:
    """Everything the meeting page shows: who's in the room, the prep, the outcome and the earlier meetings."""
    seen_by = await privacy.viewer(session, actor.user_id)
    row = (await session.execute(repo.base_query().where(meetings.c.id == meeting_id, privacy.meetings_seen(meetings, seen_by)))).first()
    if row is None:
        raise NotFound("That meeting doesn't exist, or it was deleted.")
    internal = await repo.internal_domains(session)
    # tl;dv keeps its own row for a call the calendar has: show the two as one meeting.
    twin = await recordings.twin_of(session, row, internal)
    recorded = row if recordings.is_recording(row) else twin
    lookup = await repo.prospect_lookup(session, [row, *([twin] if twin else [])])
    attendees = repo.attendees_of(row, internal, lookup)
    if twin is not None:
        attendees = recordings.merge_attendees(attendees, repo.attendees_of(twin, internal, lookup))
    ids = {row.deal_ae_id, row.account_ae_id, row.owner_user_id, row.deal_sdr_id, row.account_sdr_id, row.call_level_set_by_id, row.synced_by_user_id}
    notes_from = await notetaker.for_meeting(session, [row.id, *([twin.id] if twin else [])])
    reason = (await work.reasons(session, [row.id])).get(row.id)
    names = await repo.people_names(session, ids | {n["user_id"] for n in notes_from} | ({reason.by_id} if reason else set()))
    item = repo.to_item(row, attendees, names, reason)
    theirs = [{"name": a.name, "email": a.email, "title": a.title} for a in attendees if not a.internal]

    anchor = meetings.c.company_id == row.company_id if row.company_id else meetings.c.deal_id == row.deal_id if row.deal_id else None
    earlier = []
    if anchor is not None:
        query = select(meetings).where(anchor, meetings.c.id != row.id, privacy.meetings_seen(meetings, seen_by)).order_by(meetings.c.scheduled_at.desc().nulls_last()).limit(PREVIOUS * 2)
        earlier = (await session.execute(query)).all()
        paired = recordings.pair(earlier, internal)
        earlier = [p for p in earlier if not (recordings.is_recording(p) and p.id in paired) and (twin is None or p.id != twin.id)][:PREVIOUS]
    recording = recordings.recording_of(recorded) if recorded else None

    def told(own: str | None, other: str | None) -> str | None:
        return (own or "").strip() or (other or "").strip() or None

    return MeetingDetail(
        **{**item.model_dump(), "has_recording": item.has_recording or recorded is not None},
        attendees=attendees,
        level=MeetingLevel(
            source=row.call_level_source, set_by=repo.person(names, row.call_level_set_by_id), set_at=row.call_level_set_at,
            suggestion=suggest_level(theirs),
        ),
        brief=row.pre_brief or None, story=row.demo_strategy or None, research=repo.intel_of(row), recording=recording,
        recording_page=(recorded.meeting_url or None) if recorded else None, recording_id=recorded.id if recorded else None,
        twin_id=twin.id if twin else None, speakers=await recordings.speakers(session, recording, attendees),
        notes=recordings.notes(recording), duration_minutes=recordings.minutes(recording),
        notetaker_notes=[NotetakerNote(**{k: v for k, v in n.items() if k not in ("user_id", "client_joined", "client_joined_why")}, mailbox=repo.person(names, n["user_id"])) for n in notes_from],
        account_research=await repo.account_research(session, row.company_id),
        outcome=MeetingOutcome(
            notes=told(row.raw_notes, twin.raw_notes if twin else None),
            summary=told(row.ai_summary, twin.ai_summary if twin and (twin.ai_summary or "").strip() != (twin.title or "").strip() else None),
            minutes=row.mom_draft or None, score=row.meeting_score, went_right=row.what_went_right or None,
            went_wrong=row.what_went_wrong or None, next_steps=told(row.next_steps, twin.next_steps if twin else None),
        ),
        client_check=await _client_check(session, row, twin, internal),
        manually_linked=bool(row.manually_linked),
        added_by=repo.person(names, row.synced_by_user_id), added_at=row.synced_at or row.created_at,
        previous=[
            PastMeeting(
                id=p.id, title=p.title or "Untitled meeting", scheduled_at=p.scheduled_at, status=p.status or "scheduled",
                type=p.meeting_type, summary=((p.ai_summary or p.next_steps or "").strip()[:280] or None),
            )
            for p in earlier
        ],
    )  # fmt: skip


async def _client_check(session: DbSession, row: Any, twin: Any, internal: set[str]) -> str | None:
    """Why a meeting with a recording or notes isn't marked held. Only what's been read already: opening a page runs no AI."""
    if (row.status or "scheduled") != "scheduled" or row.is_internal:
        return None
    verdict = await attendance.for_meeting(session, row, twin, internal)
    return verdict.why if verdict.joined != attendance.YES else None


async def _meeting_exists(session: DbSession, meeting_id: uuid.UUID, actor: Actor) -> None:
    """It's there and you're in it: someone else's meeting reads as not there (gtm.modules.mailboxes.privacy)."""
    if not await session.scalar(select(meetings.c.id).where(meetings.c.id == meeting_id, privacy.meetings_seen(meetings, await privacy.viewer(session, actor.user_id)))):
        raise NotFound("This meeting doesn't exist.")


@router.post("/{meeting_id}/ignore", response_model=MeetingHidden)
async def ignore_meeting(meeting_id: uuid.UUID, body: IgnoreMeetingIn, session: DbSession, actor: CurrentActor) -> MeetingHidden:
    """It stops asking anything of anyone, for everyone, and stays in the account's history. Later meetings of a series come back when the time's up."""
    await _meeting_exists(session, meeting_id, actor)
    await work.ignore(session, meeting_id, actor.user_id, body.span, utc_now_naive())
    await session.commit()
    reason = (await work.reasons(session, [meeting_id]))[meeting_id]
    return repo.hidden_of(reason, await repo.people_names(session, {reason.by_id}))


@router.delete("/{meeting_id}/ignore", status_code=204)
async def stop_ignoring_meeting(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """Back on everyone's lists. A customer's call stays off them, as nobody chose that."""
    await _meeting_exists(session, meeting_id, actor)
    await work.stop_ignoring(session, meeting_id, actor.user_id, utc_now_naive())
    await session.commit()


@router.get("/{meeting_id}/agent-research", response_model=AgentResearch)
async def get_meeting_agent_research(meeting_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AgentResearch:
    """What the Sourcing Qualifier and the Intent agent found about the meeting's account, as the Deal Assistant is told it. No AI runs here."""
    row = (await session.execute(select(meetings.c.company_id, meetings.c.deal_id).where(meetings.c.id == meeting_id, privacy.meetings_seen(meetings, await privacy.viewer(session, _actor.user_id))))).first()
    if row is None:
        raise NotFound("This meeting doesn't exist.")
    found = await context_service.research_of(session, row.company_id, row.deal_id, utc_now_naive()) if row.company_id else None
    account = (found or {}).get("account") or {}
    return AgentResearch(
        research=account.get("research_summary") or {}, motion=account.get("motion"), package=account.get("lead_package"), personas=account.get("personas") or [],
        signals=(found or {}).get("signals") or [], events=(found or {}).get("events") or [],
    )  # fmt: skip


@router.get("/{meeting_id}/prep", response_model=MeetingPrepView)
async def get_meeting_prep(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MeetingPrepView:
    """The researched prep: why they came, the goal and risk, who's in the room, their situation, pains to test, the agenda,
    discovery mapped to MEDDPICC, the talk track and demo, objections, competition, proof and success; every fact sourced."""
    await _meeting_exists(session, meeting_id, actor)
    return await research_views.meeting(session, meeting_id)


@router.get("/{meeting_id}/prep/context", response_model=PrepContext)
async def get_meeting_prep_context(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PrepContext:
    """What our prep would read about this meeting (who's coming and our history with each, the deal, earlier meetings, the
    account's research, Beacon's knowledge), written as a prompt to take to your own AI. No AI runs here; copying it costs nothing."""
    await _meeting_exists(session, meeting_id, actor)
    text = await meeting_prep.copy_context(session, meeting_id, actor)
    if text is None:
        raise NotFound("This meeting doesn't exist.")
    return PrepContext(text=text)


@router.put("/{meeting_id}/prep/notes", response_model=MeetingPrepView)
async def save_meeting_prep_notes(meeting_id: uuid.UUID, body: PrepNotesIn, session: DbSession, actor: CurrentActor) -> MeetingPrepView:
    """Keep your own prep notes for this meeting, pasted from wherever you gathered them. Saving again replaces them; the team
    sees who added them and when."""
    await _meeting_exists(session, meeting_id, actor)
    await prep_notes.save(session, "meeting", actor, body.text, meeting_id=meeting_id)
    return await research_views.meeting(session, meeting_id)


@router.delete("/{meeting_id}/prep/notes", response_model=MeetingPrepView)
async def remove_meeting_prep_notes(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MeetingPrepView:
    """Take the pasted prep notes off this meeting (they stay on record, hidden)."""
    await _meeting_exists(session, meeting_id, actor)
    await prep_notes.remove(session, "meeting", meeting_id=meeting_id)
    return await research_views.meeting(session, meeting_id)


@router.post("/{meeting_id}/prep", response_model=ResearchRun, status_code=202)
async def start_meeting_prep(
    meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor, background: BackgroundTasks, sessions: BackgroundSessions
) -> ResearchRun:
    """Prepare the meeting (a minute or three: it researches every attendee). A run under way comes back instead of a new one."""
    await _meeting_exists(session, meeting_id, actor)
    await budget.check(session, actor)
    brief, new = await runs.start(session, "meeting", actor.user_id, meeting_id=meeting_id)
    if new:
        background.add_task(meeting_prep.prepare, sessions, brief.id, meeting_id, actor)
    return await research_views.run_view(session, brief)
