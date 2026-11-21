from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from gtm.modules.deals import board, files, merge, name_check, options, record, stage_notes
from gtm.modules.deals.filters import DealFilters
from gtm.modules.analytics import drill_links
from gtm.modules.plan import links as plan_links
from gtm.modules.deals.merge_schemas import MergeIn, MergePreview, MergeView
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.schemas import DealBoard, DealDetail, DealOptions, StageNoteView, WatchingChange
from gtm.modules.engagement import service as engagement_service
from gtm.platform import account_check
from gtm.modules.engagement import store as engagement_store
from gtm.modules.engagement.schemas import EngagementDetail, State
from gtm.modules.meetings import records as meeting_records
from gtm.modules.meetings.records import RecordMeetings
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.schemas import HistoryEntry
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/deals", tags=["deals"])

Many = Annotated[list[str], Query()]
CloseWindow = Literal["overdue", "this_week", "next_30", "missing"]
HasOrMissing = Literal["has", "missing"]
Activity = Literal["7d", "14d", "30d", "none", "engaged", "gone_quiet", "chasing", "cooling"]


async def deal_filters(
    actor: CurrentActor,
    session: DbSession,
    q: str | None = None,
    mine: Annotated[bool, Query(description="Deals where you're the AE or the SDR.")] = False,
    stage: Many = [],
    owner: Annotated[list[str], Query(description="AE user ids; __unassigned__ for none.")] = [],
    sdr: Many = [],
    geography: Annotated[list[str], Query(description="India, America, Rest of the World, or unassigned.")] = [],
    tag: Many = [],
    source: Many = [],
    marketing: Annotated[list[str], Query(description="Channels; __any__ for every marketing lead, __none__ for none, __junk__ for those the MQL gate marked junk.")] = [],
    event: Many = [],
    priority: Many = [],
    health: Many = [],
    close: Annotated[list[CloseWindow], Query()] = [],
    close_month: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")] = None,
    next_step: Annotated[list[HasOrMissing], Query()] = [],
    activity: Annotated[list[Activity], Query(description="No touch for 7+, 14+ or 30+ days, none ever, or the card's tag (Engaged, Gone quiet, Chasing, Cooling). Any one chosen matches.")] = [],
    engagement: Annotated[list[State], Query(description="Open deals in these engagement states.")] = [],
    contacts: Annotated[list[HasOrMissing], Query()] = [],
    committed: bool = False,
    close_passed: Annotated[bool, Query(description="Open deals in stages that show a close date, whose close date is in the past.")] = False,
    needs_attention: Annotated[bool, Query(description="Open deals with a client waiting on us or an overdue next step.")] = False,
    stalled: bool = False,
    high_intent: Annotated[bool, Query(description="Only deals with a High intent alert open.")] = False,
    name_mismatch: Annotated[bool, Query(description="Only deals whose name shows no trace of their account.")] = False,
    meddpicc_pending: Annotated[bool, Query(description="Only deals whose MEDDPICC is behind what their stage asks.")] = False,
    waiting_on_head_of_sales: Annotated[bool, Query(description="Only deals with a move waiting on the Head of Sales.")] = False,
    account_id: uuid.UUID | None = None,
    partner_type: Annotated[list[str], Query(description="Partnerships only: deals whose partner has any of these partner types.")] = [],
    platform: Annotated[list[str], Query(description="Partnerships only: deals whose partner works with any of these platforms.")] = [],
    tier: Annotated[list[str], Query(description="Partnerships only: deals whose partner is in any of these tiers.")] = [],
    plan: Annotated[str | None, Query(description="The deals behind a Quota figure: won, won_no_amount, open_qualified or new_qualified.")] = None,
    plan_user: Annotated[uuid.UUID | None, Query(description="Whose figure; yours when empty. Someone else's needs the right to see every scorecard.")] = None,
    plan_period: Annotated[Literal["week", "month", "quarter"], Query()] = "quarter",
    plan_on: Annotated[date | None, Query(description="A day in the period the figure covers; today when empty.")] = None,
    drill: Annotated[str | None, Query(description="A figure on My numbers: the deals behind it (see analytics/drill.py).")] = None,
    drill_user: Annotated[uuid.UUID | None, Query(description="Whose figure; yours when empty. Someone else's needs the right to see every scorecard.")] = None,
    drill_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included, unless drill_from is set.")] = 7,
    drill_from: date | None = None,
    drill_to: date | None = None,
    drill_tz: Annotated[str | None, Query(max_length=64, description="The time zone the figure's days were counted in; the workspace's when empty. Only the Sales review sets it.")] = None,
) -> DealFilters:
    plan_ids = frozenset(await plan_links.deal_ids(session, actor, plan, plan_user, plan_period, plan_on)) if plan else None
    behind = await drill_links.optional_ids(session, actor, "deals", drill, drill_user, drill_days, drill_from, drill_to, drill_tz)
    if behind is not None:
        plan_ids = behind if plan_ids is None else plan_ids & behind
    return DealFilters(
        q=q, mine_for=actor.user_id if mine else None, stages=tuple(stage), owners=tuple(owner), sdrs=tuple(sdr),
        geographies=tuple(geography), tags=tuple(tag), sources=tuple(source), marketing=tuple(marketing),
        events=tuple(event), priorities=tuple(priority), healths=tuple(h.lower() for h in health), close=tuple(close),
        close_month=close_month, next_step=tuple(next_step), activity=tuple(activity), engagement=tuple(engagement), contacts=tuple(contacts),
        committed=committed, close_passed=close_passed, needs_attention=needs_attention, stalled=stalled, high_intent=high_intent, name_mismatch=name_mismatch,
        meddpicc_pending=meddpicc_pending, waiting_on_head_of_sales=waiting_on_head_of_sales, account_id=account_id,
        partner_types=tuple(partner_type), platforms=tuple(platform), tiers=tuple(tier), plan_ids=plan_ids,
    )  # fmt: skip


Filters = Annotated[DealFilters, Depends(deal_filters)]
TimeZone = Annotated[str, Query(max_length=64, description="Your time zone, for 'overdue' and 'this week'.")]


@router.get("", response_model=DealBoard)
async def list_deals(session: DbSession, filters: Filters, tz: TimeZone = "UTC") -> DealBoard:
    """Every live deal matching the filters, with the board's signals and the funnel summary.

    The whole team sees the whole pipeline; filtering happens here so the board,
    table, counts and exports always agree.
    """
    return await board.board(session, filters, tz)


@router.get("/options", response_model=DealOptions)
async def get_deal_options(session: DbSession, _actor: CurrentActor) -> DealOptions:
    return await options.get_options(session)


@router.get("/{deal_id}", response_model=DealDetail)
async def get_deal(deal_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> DealDetail:
    return await record.get_deal(session, deal_id)


@router.get("/{deal_id}/engagement", response_model=EngagementDetail)
async def get_deal_engagement(deal_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> EngagementDetail:
    """How the deal is being worked and answered: its state and why, both sides' latest touches, 12 weeks of
    touches on each side, the channels, the people answering, and the latest touches."""
    await record.require_deal(session, deal_id)
    now = utc_now_naive()
    return await engagement_service.detail(session, await engagement_store.deal(session, deal_id, now), now)


@router.get("/{deal_id}/meetings", response_model=RecordMeetings)
async def get_deal_meetings(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RecordMeetings:
    """The deal's meetings: what's coming up, and what happened at each call, with who was there, who spoke, tl;dv's
    notes, the next steps and the result. A recorded call shows once, as its calendar meeting."""
    await record.require_deal(session, deal_id)
    account = (await account_check.load(session, [deal_id]))[deal_id]
    return await meeting_records.for_record(session, meeting_records.deal_scope(deal_id), utc_now_naive(), account, viewer=actor.user_id)


@router.get("/{deal_id}/stage-notes", response_model=list[StageNoteView])
async def get_deal_stage_notes(deal_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[StageNoteView]:
    """Every note left on the way into a stage, newest first."""
    await record.require_deal(session, deal_id)
    return await record.stage_note_views(session, deal_id)


@router.get("/stage-notes/{note_id}/audio", response_class=Response, responses={200: {"content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}}}})
async def get_stage_note_audio(note_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> Response:
    """The recording behind a spoken note."""
    content_type, data = await stage_notes.audio_of(session, note_id)
    return Response(content=data, media_type=content_type)


@router.put("/{deal_id}/watching", response_model=DealDetail)
async def save_deal_watching(deal_id: uuid.UUID, body: WatchingChange, session: DbSession, _actor: CurrentActor) -> DealDetail:
    """Whether intent tracking watches this deal, changed without moving it."""
    await record.require_deal(session, deal_id)
    await stage_notes.set_watching(session, await session.get(DealRecord, deal_id), body.keep_watching, body.watch_until, utc_now_naive().date())
    return await record.get_deal(session, deal_id)


@router.put("/{deal_id}/name-is-right", response_model=DealDetail)
async def confirm_deal_name(deal_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> DealDetail:
    """Someone says this name is right for this account. Changing either asks again."""
    await record.require_deal(session, deal_id)
    deal = await session.get(DealRecord, deal_id)
    deal.name_confirmed = name_check.confirmation_of(deal.name, deal.company_id)
    await session.commit()
    return await record.get_deal(session, deal_id)


@router.get("/{deal_id}/history", response_model=list[HistoryEntry])
async def get_deal_history(deal_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[HistoryEntry]:
    """Who changed what: field edits from any writer, stage moves with their close reasons, MEDDPICC."""
    return await record.get_history(session, deal_id)


@router.get("/{deal_id}/emails", response_model=list[files.EmailThread])
async def list_deal_emails(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[files.EmailThread]:
    """Threads from reps' connected inboxes mapped to this deal (by CC alias or contact), newest first."""
    return await files.email_threads(session, deal_id, actor.user_id)


@router.get("/{deal_id}/documents", response_model=list[files.DealDocument])
async def list_deal_documents(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor, archived: bool = False) -> list[files.DealDocument]:
    """Every file from the deal's email and every upload, one row per file. ``archived`` lists the removed ones instead."""
    return await files.documents(session, deal_id, archived=archived, viewer=actor.user_id)


# Merging two deals at one account (Rakesh, 10 Nov): the Head of Sales and admins only, undoable for 7 days.


async def _view(session: DbSession, record_: merge.DealMergeRecord, actor: Actor, now) -> MergeView:
    from gtm.platform.identity import UserRecord

    by = await session.get(UserRecord, record_.merged_by_id) if record_.merged_by_id else None
    return MergeView(id=record_.id, survivor_id=record_.survivor_id, loser_id=record_.loser_id, survivor_name=record_.summary.get("survivor"), other_name=record_.summary.get("other"),
                     merged_by=by.name if by else None, merged_at=record_.merged_at, undo_until=record_.undo_until, undone_at=record_.undone_at,
                     can_undo=record_.undone_at is None and now <= record_.undo_until and merge.may_merge(actor), moved=record_.summary.get("moved", {}))  # fmt: skip


@router.get("/{deal_id}/merge-preview", response_model=MergePreview)
async def merge_preview(deal_id: uuid.UUID, other_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MergePreview:
    if not merge.may_merge(actor):
        raise Forbidden("Only the Head of Sales and admins can merge deals.")
    return MergePreview(**await merge.preview(session, deal_id, other_id))


@router.post("/{deal_id}/merge", response_model=MergeView)
async def merge_deals(deal_id: uuid.UUID, body: MergeIn, session: DbSession, actor: CurrentActor) -> MergeView:
    """Fold the other deal into this one (this deal survives)."""
    now = utc_now_naive()
    record_ = await merge.merge(session, actor, deal_id, body.other_id, now)
    await session.commit()
    return await _view(session, record_, actor, now)


@router.get("/{deal_id}/merges", response_model=list[MergeView])
async def deal_merges(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[MergeView]:
    now = utc_now_naive()
    return [await _view(session, found, actor, now) for found in await merge.merges_of(session, deal_id)]


@router.post("/merges/{merge_id}/undo", response_model=MergeView)
async def undo_merge(merge_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MergeView:
    now = utc_now_naive()
    record_ = await merge.undo(session, actor, merge_id, now)
    await session.commit()
    return await _view(session, record_, actor, now)
