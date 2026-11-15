import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal, Optional
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, File, Query, Response, UploadFile
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, ValidationError as PydanticValidationError, field_validator
from sqlalchemy import or_, select

from app.core.dependencies import AdminUser, CurrentUser, DBSession, Pagination
from app.core.exceptions import DuplicateDealError, NotFoundError, ValidationError
from app.core.url_safety import UnsafeURLError, clean_web_url
from app.models.activity import Activity, ActivityRead
from app.models.deal_document import DealDocument, DealDocumentRead
from app.models.deal_stage_history import DealStageHistory, DealStageHistoryRead
from app.models.deal import (
    PROSPECT_STAGES, Deal, DealContactCreate, DealContactRead, DealCreate, DealRead, DealUpdate,
)
from app.models.user import User
from app.repositories.deal import DealRepository, can_see_deal, deal_visibility_filter
from app.schemas.common import PaginatedResponse
from app.services import deal_documents_gmail, open_deals
from app.services.close_reason_backfill import backfill_close_reasons
from app.services.company_stage_milestones import record_deal_stage_milestone
from app.services.contact_access import get_visible_contact
from app.services.deal_stage_history import CLOSE_REASONS, REASON_REQUIRED_STAGES, record_stage_transition
from gtm.modules.deals import documents as deal_documents, owners as deal_owners, stage_notes
from gtm.modules.deals.stage_notes import StageNoteIn
from gtm.modules.deals.origin import CHOSEN_BY_A_REP, source_of
from gtm.modules.deals.stages import load as load_pipeline
from gtm.modules.intent.vocabulary import ACTIVE_STAGES
from gtm.modules.meddpicc import readiness as meddpicc_readiness, requests as meddpicc_requests
from gtm.platform.errors import Problem, Unprocessable
from app.services.deal_stages import get_configured_deal_stage_ids, get_configured_default_deal_stage
from app.services.json_merge_patch import merge_patch
from app.services.meddpicc_assist import generate_meddpicc_assist
from app.services.permissions import can_view_all_deals
from app.services.realtime import broadcaster
from app.services.task_signals import ACTIVITIES
from app.services.timeline import build_deal_timeline, visible_activities
from gtm.modules.mailboxes import privacy

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["deals"])


async def _valid_stages(session, pipeline_type: str) -> frozenset[str]:
    return frozenset(await get_configured_deal_stage_ids(session)) if pipeline_type == "deal" else frozenset(PROSPECT_STAGES)


def _normalize_optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _default_next_step_due() -> datetime:
    """3 business days out at 09:00 (naive UTC). Reps weren't setting due dates,
    so the reminder path stayed dark; defaulting one when a next step is set
    gives deal_reminders a concrete target the AE can still edit."""
    d = datetime.utcnow()
    added = 0
    while added < 3:
        d += timedelta(days=1)
        if d.weekday() < 5:  # Mon–Fri
            added += 1
    return d.replace(hour=9, minute=0, second=0, microsecond=0)


async def _get_deal_for_update(session, deal_id: UUID) -> Deal:
    """Load a deal row-locked for a read-merge-write.

    PUT/PATCH merge ``qualification`` into what is stored, so two concurrent
    writes must not both merge into the same old copy. FOR NO KEY UPDATE (not
    FOR UPDATE) so it never waits on transactions that only insert rows
    referencing the deal — those hold KEY SHARE locks, which a long email sync
    can keep open for minutes. populate_existing re-reads a row the session
    may already hold.
    """
    deal = await session.get(
        Deal, deal_id, with_for_update={"key_share": True}, populate_existing=True
    )
    if deal is None:
        raise NotFoundError(f"Deal {deal_id} not found")
    return deal


# Free-text columns the update path trims (blank -> None) before comparing or
# storing, so "  x " and "x" are the same value.
_NORMALIZED_TEXT_FIELDS = ("description", "next_step", "qualification_reason")


def _is_unchanged(deal: Deal, key: str, value: object) -> bool:
    """True when writing ``value`` to ``deal.key`` would store what is already there."""
    current = getattr(deal, key, None)
    if key in _NORMALIZED_TEXT_FIELDS:
        current = _normalize_optional_text(current)
    try:
        return bool(current == value)
    except Exception:  # pragma: no cover — exotic types never compare equal
        return False


def _summarize_text_change(label: str, value: str | None) -> str:
    if not value:
        return f"{label} cleared"
    compact = " ".join(value.split())
    preview = compact if len(compact) <= 120 else f"{compact[:117]}..."
    return f"{label} updated: {preview}"


# ── Win/loss close reasons ───────────────────────────────────────────────────

# Stages whose transitions carry a close reason. Every other target stage
# ignores/nulls the reason so system moves and ordinary lane changes stay
# reason-less.
_CLOSE_REASON_STAGES = frozenset({"closed_won", "closed_lost", "not_a_fit", "cold", "on_hold"})
# Where a deal can be marked do-not-target: leaving the pipeline, for now or for good.
_DO_NOT_TARGET_STAGES = frozenset({"closed_lost", "not_a_fit", "cold", "on_hold"})


def _normalize_close_reason(
    target_stage: str, reason: str | None, reason_detail: str | None
) -> tuple[str | None, str | None]:
    """Validate and normalize the win/loss reason for a stage move.

    - closed_lost, not_a_fit and cold REQUIRE a reason (422 otherwise);
    - closed_won and on_hold: reason optional;
    - any other target stage: reason/detail are ignored (nulled).
    Reasons must come from the shared CLOSE_REASONS enum — the win/loss
    rollup matches on exactly those values.
    """
    reason = (reason or "").strip() or None
    detail = (reason_detail or "").strip() or None
    if target_stage not in _CLOSE_REASON_STAGES:
        return None, None
    if reason is not None and reason not in CLOSE_REASONS:
        raise ValidationError(f"Invalid close reason. Must be one of: {sorted(CLOSE_REASONS)}")
    if target_stage in REASON_REQUIRED_STAGES and reason is None:
        raise ValidationError(f"A close reason is required when moving a deal to {target_stage}.")
    return reason, detail


def _validate_stage_hold(target_stage: str, do_not_target: bool, do_not_target_reason: str | None, revisit_date: date | None, today: date) -> None:
    """Refuse a move's do-not-target or revisit date before anything is staged."""
    if do_not_target and target_stage not in _DO_NOT_TARGET_STAGES:
        raise ValidationError("A deal can only be marked do not target when it leaves the pipeline.")
    if do_not_target and not (do_not_target_reason or "").strip():
        raise ValidationError("Say why this account shouldn't be targeted.")
    if revisit_date is not None and target_stage in ("on_hold", "nurture") and revisit_date <= today:
        raise ValidationError("The revisit date has to be in the future.")


async def _stage_hold_updates(
    session, deal: Deal, to_stage: str, do_not_target: bool, do_not_target_reason: str | None, revisit_date: date | None, today: date
) -> dict:
    """What a move sets besides the stage: whether to target it again, and when to revisit it."""
    _validate_stage_hold(to_stage, do_not_target, do_not_target_reason, revisit_date, today)
    updates: dict = {}
    if do_not_target:
        updates.update(do_not_target=True, do_not_target_reason=do_not_target_reason.strip())
    elif deal.do_not_target and to_stage not in _DO_NOT_TARGET_STAGES and to_stage not in ("churned", "nurture"):
        # Moved back into work (or won): someone is targeting it after all.
        updates.update(do_not_target=False, do_not_target_reason=None)
    if to_stage == "on_hold":
        from gtm.modules.sourcing.known import add_months
        from gtm.modules.sourcing.settings import load, windows_of

        updates["revisit_date"] = revisit_date or add_months(today, windows_of(await load(session))["on_hold"])
    elif to_stage == "nurture":
        updates["revisit_date"] = revisit_date
    elif deal.revisit_date is not None:
        updates["revisit_date"] = None
    return updates


def _close_qualification(
    base_qualification: object, target_stage: str, reason: str, reason_detail: str | None, at: datetime
) -> dict:
    """``base_qualification`` with the close reason merged in.

    Returns a NEW dict — in-place mutation of the JSONB attribute is a silent
    no-op (no change event, nothing persisted). ``close_reason`` holds the
    enum value; ``close_reason_detail`` the optional free text. The
    ``close_outcome`` / ``closed_reason_at`` keys mirror what the drawer's
    old free-text flow wrote, so existing readers keep working.
    """
    qualification = dict(base_qualification) if isinstance(base_qualification, dict) else {}
    qualification["close_reason"] = reason
    qualification["close_reason_detail"] = reason_detail
    qualification["close_outcome"] = "won" if target_stage == "closed_won" else "on_hold" if target_stage == "on_hold" else "lost"
    qualification["closed_reason_at"] = at.isoformat()
    return qualification


# ── Stage transitions ────────────────────────────────────────────────────────
# Every write path that changes Deal.stage (PUT, PATCH, PATCH /stage, bulk)
# goes through _begin_stage_transition + _finish_stage_transition, and alerts
# after commit. The paths used to each carry their own copy, and they had
# drifted: PUT skipped the closed_lost reason requirement, the alert email and
# the demo backfill; bulk skipped the backfill and the alert.


@dataclass
class _StageMove:
    """One committed stage move, as the alert email reports it."""

    deal_name: str
    from_stage: str
    to_stage: str
    at: datetime


async def _check_stage_note(session, user, to_stage: str, given: object, today: date) -> StageNoteIn | None:
    """The stage note a person's move has to carry, refused in the legacy error shape when it isn't there."""
    try:
        parsed = StageNoteIn.model_validate(given) if given is not None else None
        return await stage_notes.check(session, user.id, to_stage, parsed, today)
    except PydanticValidationError as error:
        raise ValidationError(f"The stage note isn't right: {error.errors()[0]['msg']}") from None
    except Unprocessable as problem:
        raise ValidationError(str(problem.detail)) from None


async def _check_meddpicc(
    session,
    user,
    deal: Deal,
    to_stage: str,
    at: datetime,
    *,
    qualification: object = None,
    request_id: UUID | None = None,
    note: str | None = None,
    move_anyway_reason: str | None = None,
) -> None:
    """What the stage asks of MEDDPICC (Settings → Pipeline → Stage rules), refused in the legacy error shape.

    Moving backward or into a closed stage asks nothing. The Head of Sales' approval of a request, or their own Move
    anyway with a reason, lets a short move through; either is kept with the move. ``qualification`` is the one this
    same write saves, when it edits it."""
    gates = await meddpicc_readiness.load(session)
    short = meddpicc_readiness.shortfalls(deal.qualification if qualification is None else qualification, gates, deal.stage, to_stage)
    try:
        if request_id is not None:
            await meddpicc_requests.approve_for_move(session, user_id=user.id, role=user.role, deal_id=deal.id, to_stage=to_stage, request_id=request_id, note=note, now=at)
            return
        if short and move_anyway_reason is not None:
            await meddpicc_requests.move_anyway(session, user_id=user.id, role=user.role, deal_id=deal.id, from_stage=deal.stage, to_stage=to_stage, short=short, reason=move_anyway_reason, now=at)
            return
    except Problem as problem:
        raise ValidationError(str(problem.detail or problem)) from None
    if short:
        raise ValidationError(f"{gates.label(to_stage)} needs more MEDDPICC first: {'; '.join(item.problem() for item in short)}. Update it, or ask the Head of Sales.")


async def _check_meddpicc_bulk(session, deals: list[Deal], to_stage: str) -> None:
    """A bulk move goes all at once or not at all, so one deal short of the stage's MEDDPICC stops it, and says which."""
    gates = await meddpicc_readiness.load(session)
    short = [deal.name for deal in deals if meddpicc_readiness.shortfalls(deal.qualification, gates, deal.stage, to_stage)]
    if short:
        names = ", ".join(short[:5]) + (f" and {len(short) - 5} more" if len(short) > 5 else "")
        raise ValidationError(f"{gates.label(to_stage)} needs more MEDDPICC than {len(short)} of these have: {names}. Move those one at a time, to update them or ask the Head of Sales.")


def _queue_stage_note_transcript(given: StageNoteIn | None) -> None:
    """Have a spoken note written out. If the queue is down, the tick marks it failed later and the recording stays."""
    if given is None or given.audio_id is None:
        return
    try:
        from app.tasks.sourcing import transcribe_sourcing_voice

        transcribe_sourcing_voice.delay(str(given.audio_id))
    except Exception:
        logger.exception("stage note: couldn't queue transcription for %s", given.audio_id)


async def _begin_stage_transition(
    session,
    deal: Deal,
    to_stage: str,
    *,
    user,
    source: str,
    at: datetime,
    reason: str | None = None,
    reason_detail: str | None = None,
    base_qualification: object = None,
    note: str = "",
    do_not_target: bool = False,
    do_not_target_reason: str | None = None,
    revisit_date: date | None = None,
    stage_note: StageNoteIn | None = None,
) -> dict:
    """Validate a stage move and stage its audit rows; return the column updates.

    Raises ValidationError before touching the session when the close reason
    is missing or invalid (closed_lost requires one). Otherwise adds the
    stage_change activity and the history row, and returns ``stage`` /
    ``stage_entered_at`` / ``days_in_stage`` (plus ``qualification`` when the
    move closes the deal) for the caller to apply with its other changes, so
    the row and its audit trail commit together. ``base_qualification`` is the
    qualification the close reason merges into when the same write also edits
    it; it defaults to the stored one.
    """
    if stage_note is not None:
        reason, reason_detail = stage_notes.close_reason_of(stage_note)
    close_reason, close_reason_detail = _normalize_close_reason(to_stage, reason, reason_detail)
    hold = await _stage_hold_updates(session, deal, to_stage, do_not_target, do_not_target_reason, revisit_date, at.date())
    if stage_note is not None:
        stage_notes.add(session, deal.id, deal.stage, to_stage, user.id, stage_note, at)
        hold.update(keep_watching=stage_note.keep_watching, watch_until=stage_note.watch_until)
    elif deal.keep_watching != "yes" and to_stage in ACTIVE_STAGES:
        # Back in active work, and no note to ask: someone's on it, so it's watched again.
        hold.update(keep_watching="yes", watch_until=None)
    session.add(
        Activity(
            deal_id=deal.id,
            type="stage_change",
            source="system",
            content=f"Stage moved from {deal.stage} to {to_stage}{note}",
            created_by_id=user.id,
        )
    )
    await record_stage_transition(
        session,
        deal_id=deal.id,
        from_stage=deal.stage,
        to_stage=to_stage,
        changed_by_id=user.id,
        source=source,
        changed_at=at,
        reason=close_reason,
    )
    updates: dict = {"stage": to_stage, "stage_entered_at": at, "days_in_stage": 0, **hold}
    # Committed means committed to closing it: once it's closed, there's nothing left to commit to.
    if deal.commit_to_deal and to_stage in (await load_pipeline(session)).closed_ids:
        updates["commit_to_deal"] = False
    if close_reason:
        base = deal.qualification if base_qualification is None else base_qualification
        updates["qualification"] = _close_qualification(
            base, to_stage, close_reason, close_reason_detail, at
        )
    return updates


async def _not_an_sdr(session, user_id) -> None:
    """An AE can also be an SDR, but an SDR can only be an SDR (spec 45.5)."""
    person = await session.get(User, user_id) if user_id else None
    if person is not None and (person.role or "").lower() == deal_owners.SDR_ROLE:
        raise ValidationError(deal_owners.NOT_AN_AE)


async def _owners_to_account(session, deal: Deal, changed: dict) -> None:
    """A new AE or SDR on a live deal goes on its account, and so on the account's other live deals (spec 45.5)."""
    from app.services.sdr_reassignment import deal_owner_to_account
    from gtm.modules.dealcycle import repoint
    from gtm.platform.types import utc_now_naive

    if "assigned_to_id" in changed or "sdr_id" in changed:
        # Its waiting deal cycle drafts go from the new AE or SDR, never the old one's mailbox.
        await repoint.for_deals(session, [deal.id], utc_now_naive())
    if deal.pipeline_type != "deal" or not deal_owners.live(deal.stage):
        return
    for key, is_sdr in (("assigned_to_id", False), ("sdr_id", True)):
        if changed.get(key):
            await deal_owner_to_account(session, deal, is_sdr=is_sdr)


async def _finish_stage_transition(session, deal: Deal, *, source: str, at: datetime) -> None:
    """Side effects of a move, once the deal row carries its new stage."""
    if deal_owners.live(deal.stage):
        # Someone's working it now, so it has an owner: the account's AE, unless one was chosen (spec 45).
        await deal_owners.fill(session, deal, at)
    await record_deal_stage_milestone(
        session,
        deal=deal,
        stage=deal.stage,
        reached_at=deal.stage_entered_at or at,
        source=source,
    )
    # Paths into demo_scheduled besides creating the deal (create_deal) and
    # accepting the bell notification (notifications.py): a rep moving an
    # EXISTING deal here. No activity_id travels with a stage change, so the
    # same orphan-call sweep as create_deal applies — see
    # disposition_effects.backfill_orphaned_meeting_booked_calls. Tungsten
    # Automation 2026-09-10: Mahesh's call logged demo_scheduled_booked, then
    # he moved the deal's stage directly instead of accepting the notification,
    # leaving the call deal_id=NULL and the report showing "Pending".
    if deal.stage in ("discovery_scheduled", "demo_scheduled") and deal.company_id:
        try:
            from app.services.disposition_effects import backfill_orphaned_meeting_booked_calls

            # Savepoint: a failed best-effort backfill must not abort the move.
            async with session.begin_nested():
                await backfill_orphaned_meeting_booked_calls(
                    session, company_id=deal.company_id, deal_id=deal.id,
                    deal_created_at=at,
                )
        except Exception:
            logger.exception("stage move: meeting-booked call backfill failed for %s", deal.id)


def _schedule_stage_alert(background_tasks, moves: list[_StageMove], user) -> None:
    if background_tasks is None or not moves:
        return
    background_tasks.add_task(
        _send_stage_change_alert_background,
        moves,
        user.name or user.email,
    )


# ── Board ────────────────────────────────────────────────────────────────────

@router.get("/board", response_model=dict[str, list[DealRead]])
async def deal_board(
    session: DBSession,
    _user: CurrentUser,
    pipeline_type: str = Query(default="deal"),
):
    """Return deals grouped by stage for kanban board display."""
    view_all = _user.is_admin or await can_view_all_deals(session, _user)
    return await DealRepository(session).board(
        pipeline_type,
        user_id=_user.id,
        is_admin=view_all,
    )


@router.get("/board/stream")
async def deal_board_stream(_user: CurrentUser, session: DBSession):
    """Server-Sent Events stream of deal-board changes.

    Pushes a lightweight event (kind + deal_id + stage) whenever a deal is
    created, updated, moved, or deleted anywhere in the workspace. The client
    treats each event as a "refetch the board" signal — the stream carries no
    payload, so the broker never lags behind the canonical store. A 25s
    heartbeat keeps corporate proxies from culling idle connections.
    """
    # Authentication uses this request's shared session. FastAPI keeps yield
    # dependencies alive until a streaming response ends, but this stream only
    # uses the broadcaster. Return the connection before opening the stream so
    # long-lived Pipeline tabs cannot exhaust the API's database pool.
    await session.close()

    async def event_generator():
        q = await broadcaster.subscribe()
        try:
            async for chunk in broadcaster.stream(q):
                yield chunk
        finally:
            await broadcaster.unsubscribe(q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # disable nginx proxy buffering
        },
    )


# ── List (paginated, backward-compatible) ────────────────────────────────────

@router.get("/", response_model=PaginatedResponse[DealRead])
async def list_deals(
    session: DBSession,
    _user: CurrentUser,
    pagination: Pagination,
    company_id: Optional[UUID] = Query(default=None),
    stage: Optional[str] = Query(default=None),
    pipeline_type: Optional[str] = Query(default=None),
):
    repo = DealRepository(session)
    # Scope to deals the caller may see (admins + view-all grantees see all).
    # Keep first so it ANDs with every other filter.
    view_all = _user.is_admin or await can_view_all_deals(session, _user)
    filters = [deal_visibility_filter(_user.id, view_all)]
    if company_id:
        filters.append(Deal.company_id == company_id)
    if stage:
        filters.append(Deal.stage == stage)
    if pipeline_type:
        filters.append(Deal.pipeline_type == pipeline_type)
    items, total = await repo.list_paginated(
        *filters,
        skip=pagination.skip,
        limit=pagination.limit,
        # id tiebreaker: created_at alone is non-unique, and OFFSET pagination
        # over a non-unique sort repeats/drops rows across pages.
        order_by=(Deal.created_at.desc(), Deal.id.desc()),
    )
    return PaginatedResponse.build(items, total, pagination.skip, pagination.limit)


# ── Trash ────────────────────────────────────────────────────────────────────
# ROUTE ORDER: "/trash" MUST stay above "/{deal_id}" — FastAPI matches in
# declaration order, so a literal segment declared after the UUID param route
# never gets reached (the request 422s on uuid parsing instead).


class DealTrashRow(BaseModel):
    id: UUID
    name: str
    stage: Optional[str] = None
    amount: Optional[float] = None  # Deal.value, surfaced under the API's name
    company_name: Optional[str] = None
    deleted_at: Optional[datetime] = None


class DealRestoreResponse(BaseModel):
    id: UUID
    name: str
    tasks_reopened: int


@router.post("/backfill-close-reasons", response_model=dict)
async def backfill_deal_close_reasons(
    session: DBSession,
    _admin: AdminUser,
    dry_run: bool = Query(True, description="Preview only. Defaults to TRUE — nothing is written unless you pass dry_run=false."),
    limit: int | None = Query(None, ge=1, le=1000),
):
    """Structure historical free-text close reasons onto the enum (admin).

    The close-reason dropdown shipped on 2026-08-17; every reason written before
    that is prose sitting in the enum's field. This moves the prose to
    ``close_reason_detail`` and puts the matching enum value in
    ``close_reason`` — nothing is overwritten, and rows the rules cannot place
    confidently are returned under ``unmatched`` for a human rather than being
    filed as "other".

    Dry-run by default. Run it once to read the proposals, then again with
    ``dry_run=false`` if they look right.
    """
    return await backfill_close_reasons(session, dry_run=dry_run, limit=limit)


class SimilarDeal(BaseModel):
    id: UUID
    name: str
    stage: str
    created_at: Optional[datetime] = None
    separate_label: Optional[str] = None
    why: list[str] = []


@router.get("/similar", response_model=list[SimilarDeal])
async def similar_deals(session: DBSession, _user: CurrentUser, company_id: UUID, name: Optional[str] = None, separate_label: Optional[str] = None, include_labelled: bool = False):
    """The open deals a new deal at this account would duplicate (one deal per account), for the warning shown as soon as the account is picked.
    With a label, only a deal with that same label counts."""
    found = await open_deals.open_deals_for_account(session, _user, company_id=company_id, name=name)
    shown = found if include_labelled else open_deals.blockers(found, open_deals.clean_label(separate_label))  # include_labelled: every open deal here, for choosing one to merge
    return [SimilarDeal(id=d.id, name=d.name, stage=d.stage, created_at=d.created_at, separate_label=d.label, why=d.why) for d in shown]


@router.get("/trash", response_model=list[DealTrashRow])
async def list_deal_trash(
    session: DBSession,
    _admin: AdminUser,
    limit: int = Query(default=50, ge=1, le=500),
):
    """Soft-deleted deals, newest deletion first (admin).

    Includes deals that went down with a soft-deleted company — restoring the
    ACCOUNT brings those back in one step (POST /companies/{id}/restore), which
    is usually what you want; restoring one from here revives a single deal
    under a still-deleted account, where it stays invisible on the board.
    """
    from app.models.company import Company

    rows = (
        await session.execute(
            select(
                Deal.id,
                Deal.name,
                Deal.stage,
                Deal.value,
                Deal.deleted_at,
                Company.name.label("company_name"),
            )
            .outerjoin(Company, Company.id == Deal.company_id)
            .where(Deal.deleted_at.is_not(None))
            .order_by(Deal.deleted_at.desc(), Deal.id)
            .limit(limit)
        )
    ).all()
    return [
        DealTrashRow(
            id=row.id,
            name=row.name,
            stage=row.stage,
            amount=float(row.value) if row.value is not None else None,
            company_name=row.company_name,
            deleted_at=row.deleted_at,
        )
        for row in rows
    ]


# ── Create ───────────────────────────────────────────────────────────────────

@router.post("/", response_model=DealRead, status_code=201)
async def create_deal(payload: DealCreate, session: DBSession, _user: CurrentUser):
    data = payload.model_dump()
    data.pop("confirm_duplicate", None)  # no longer a way round it: a separate deal needs its label

    # Company is mandatory — every deal must be linked to an account so pipeline,
    # analytics and stakeholder linking have an anchor (Annie 2026-06-17).
    if not data.get("company_id"):
        raise ValidationError("A company is required to create a deal.")
    await _not_an_sdr(session, data.get("assigned_to_id"))

    # One deal per account (Rakesh, 10 Nov): an open deal at this account (or an account with its domain, or with the same people on it)
    # means this is not a new deal. A separate deal is for a legitimate separate thread, and says what is separate in a short label.
    label = open_deals.clean_label(data.pop("separate_label", None))
    existing = await open_deals.open_deals_for_account(session, _user, company_id=data["company_id"], name=data.get("name"))
    if blocking := open_deals.blockers(existing, label):
        first = blocking[0]
        raise DuplicateDealError(
            f"{first.name} is already open at this account. Add to it, or say what makes this a separate deal." if not label else f"A deal labelled '{first.label}' is already open at this account.",
            existing_deal=first.as_dict(), existing_deals=[d.as_dict() for d in blocking],
        )
    data["separate_label"] = label

    # Default stage based on pipeline type
    if not data.get("stage"):
        data["stage"] = await get_configured_default_deal_stage(session) if data.get("pipeline_type", "deal") == "deal" else "cold_account"

    valid = await _valid_stages(session, data.get("pipeline_type", "deal"))
    if data["stage"] not in valid:
        raise ValidationError(f"Invalid stage for {data['pipeline_type']}. Must be one of: {sorted(valid)}")

    # A deal created for a Marketing Inbound account is a marketing lead: flag
    # it (and derive its marketing source from the account's channel) so the
    # funnel and MQL reporting pick it up without the rep ticking the box.
    from app.models.company import Company as _Company
    from app.services.marketing_origin import current_channel_labels, deal_marketing_source

    # company_id is optional; session.get(..., None) only warns and returns None.
    _company = await session.get(_Company, data["company_id"]) if data.get("company_id") else None
    # An empty slot takes the account's: the SDR who worked it stays on it when someone else opens the deal, and so does its AE (spec 45).
    from_account = await deal_owners.missing(session, data.get("company_id"), data.get("assigned_to_id"), data.get("sdr_id"), new=True)
    data.update(from_account)
    if _company is not None and _company.lead_origin == "marketing":
        data["is_marketing_lead"] = True
        if not (data.get("marketing_source") or "").strip():
            data["marketing_source"] = deal_marketing_source(
                _company.marketing_channel, _company.events, await current_channel_labels(session)
            )
    # First touch: a deal takes its account's attribution unless the payload carries one, and it is never rewritten later.
    from app.services.marketing_share import clean_attribution as _clean_attribution

    data["marketing_attribution"] = _clean_attribution(data.get("marketing_attribution")) or (
        _clean_attribution(_company.marketing_attribution) if _company is not None and data.get("marketing_source") else None
    )

    data["source"] = source_of(chosen=data.get("source"), marketing=bool(data.get("is_marketing_lead")), channel=data.get("marketing_source"), booked_from=data.get("meeting_booked_from"))
    data["stage_entered_at"] = datetime.utcnow()
    # Seed next_step_updated_at iff the create payload actually carries a
    # next_step note (so the card shows a real date on first render).
    if (data.get("next_step") or "").strip():
        data["next_step_updated_at"] = datetime.utcnow()
    # Flush only: the creation activity, first milestone and initial history
    # row commit WITH the deal. Committing the deal first meant any failure
    # after it left a deal with no creation activity and no history row.
    deal = await DealRepository(session).create(data, commit=False)
    await deal_owners.record(session, deal.id, from_account, data["stage_entered_at"], _user.id)

    # Auto-log activity
    activity = Activity(
        deal_id=deal.id,
        type="deal_created",
        source="system",
        content=f"Deal created in {deal.pipeline_type} pipeline",
        created_by_id=_user.id,
    )
    session.add(activity)
    await record_deal_stage_milestone(
        session,
        deal=deal,
        stage=deal.stage,
        reached_at=deal.stage_entered_at or deal.created_at,
        source="deal_created",
    )
    await record_stage_transition(
        session,
        deal_id=deal.id,
        from_stage=None,
        to_stage=deal.stage,
        changed_by_id=_user.id,
        source="deal_created",
        changed_at=deal.stage_entered_at,
    )
    # Attach the account's existing contacts so a new deal opens with its people
    # already linked (link-only; meeting/email signals don't exist yet on a
    # brand-new deal, and the daily reconcile fills those in).
    # Each best-effort helper runs in its own savepoint: a DB error inside one
    # rolls back only that helper instead of aborting the deal's transaction.
    if deal.company_id:
        try:
            from app.services.deal_linker import reconcile_deal_stakeholders

            async with session.begin_nested():
                await reconcile_deal_stakeholders(session, deal, create_from_signals=False)
        except Exception:
            logger.exception("deal create: stakeholder link failed for %s", deal.id)
            # Rolling back the savepoint expired the deal (the linker touched
            # stakeholder_count); re-read it now, while awaiting is allowed.
            await session.refresh(deal)
        # A contact whose status pill was set to "Meeting Booked" before this
        # account had any deal never got promoted to Meeting Contact —
        # link_contact_as_meeting_booked only links deals that exist at save
        # time. Catch those up now that a deal finally exists. See
        # disposition_effects.backfill_meeting_booked_contacts_for_new_deal.
        try:
            from app.services.disposition_effects import backfill_meeting_booked_contacts_for_new_deal

            async with session.begin_nested():
                await backfill_meeting_booked_contacts_for_new_deal(
                    session, deal_id=deal.id, company_id=deal.company_id,
                )
        except Exception:
            logger.exception("deal create: meeting-booked contact backfill failed for %s", deal.id)
        # A rep who logs a meeting-booked call and then manually creates the
        # deal (rather than accepting the bell notification) leaves that call
        # Activity's deal_id NULL forever — see
        # disposition_effects.backfill_orphaned_meeting_booked_calls.
        try:
            from app.services.disposition_effects import backfill_orphaned_meeting_booked_calls

            async with session.begin_nested():
                await backfill_orphaned_meeting_booked_calls(
                    session, company_id=deal.company_id, deal_id=deal.id,
                    deal_created_at=deal.created_at or datetime.utcnow(),
                )
        except Exception:
            logger.exception("deal create: meeting-booked call backfill failed for %s", deal.id)
        # A live deal on the account means the account is in the pipeline —
        # reflect that on the account status (forward-only; no-op if the account
        # is already past this stage or manually parked).
        try:
            from app.services.account_status import bump_company_account_status

            async with session.begin_nested():
                await bump_company_account_status(
                    session, deal.company_id, "in_pipeline"
                )
        except Exception:
            logger.exception("deal create: account_status bump failed for %s", deal.company_id)
    await session.commit()

    broadcaster.publish_deal_change("deal.created", str(deal.id), deal.stage)

    return await DealRepository(session).get_with_joins(deal.id) or deal


# ── Bulk actions ─────────────────────────────────────────────────────────────

class BulkDealUpdate(BaseModel):
    deal_ids: list[UUID]
    # stage: move all selected deals to this stage (validated per pipeline_type)
    stage: Optional[str] = None
    # Win/loss close reason (shared CLOSE_REASONS enum) + optional free text.
    # Required when stage=closed_lost, optional for closed_won, ignored for
    # every other stage. Applies to ALL selected deals.
    reason: Optional[str] = None
    reason_detail: Optional[str] = None
    # Marking them do not target needs a reason. A revisit date applies to on_hold and nurture.
    do_not_target: bool = False
    do_not_target_reason: Optional[str] = None
    revisit_date: Optional[date] = None
    # The stage note a move into a stage that needs one has to carry. Applies to ALL selected deals.
    stage_note: Optional[StageNoteIn] = None
    # add_tags: union these tags into each deal's existing tags (no removals)
    add_tags: Optional[list[str]] = None
    # reassign=True applies assigned_to_id (which may be None to unassign);
    # the flag distinguishes "set to unassigned" from "leave owner alone".
    reassign: bool = False
    assigned_to_id: Optional[UUID] = None


@router.post("/bulk-update", response_model=dict)
async def bulk_update_deals(
    payload: BulkDealUpdate,
    session: DBSession,
    _user: CurrentUser,
    background_tasks: BackgroundTasks = None,
):
    """Apply the same change (stage / owner / tags) to many deals at once.

    Stage moves go through the same transition path as a single move (close
    reason rule, activity, milestone, stage history, demo backfill) and the
    whole batch commits once. One alert email lists every deal moved. Missing
    deal ids are skipped.
    """
    if not payload.deal_ids:
        raise ValidationError("deal_ids is required")
    if len(payload.deal_ids) > 200:
        raise ValidationError("Too many deals in one bulk update (max 200)")
    if payload.reassign:
        await _not_an_sdr(session, payload.assigned_to_id)

    repo = DealRepository(session)
    now = datetime.utcnow()
    valid_cache: dict[str, frozenset[str]] = {}
    updated_ids: list = []
    moves: list[_StageMove] = []
    # One IN() fetch instead of up-to-200 session.get round trips. Scope the
    # fetch to deals the caller may see so a non-admin can't mutate deals they
    # don't own; ids they can't see are simply absent from the map and the loop
    # skips them (no error — same as a missing id, so a mixed batch still
    # applies to the visible deals).
    # Row-locked (FOR NO KEY UPDATE, in id order so two overlapping bulk
    # updates can't deadlock): a closing move merges into each deal's stored
    # qualification, so a concurrent drawer edit must not be overwritten.
    deals_by_id = {
        deal.id: deal
        for deal in (
            await session.execute(
                DealRepository.visible_to(_user)
                .where(Deal.id.in_(payload.deal_ids))
                .order_by(Deal.id)
                .with_for_update(key_share=True)
            )
        ).scalars()
    }

    # Validate every stage transition BEFORE staging anything, so one prospect
    # mixed into a deal selection — or a closed_lost move without a reason —
    # 422s with nothing changed.
    stage_note: StageNoteIn | None = None
    if payload.stage:
        for deal in deals_by_id.values():
            if payload.stage == deal.stage:
                continue
            if deal.pipeline_type not in valid_cache:
                valid_cache[deal.pipeline_type] = await _valid_stages(session, deal.pipeline_type)
            if payload.stage not in valid_cache[deal.pipeline_type]:
                raise ValidationError(f"Invalid stage. Must be one of: {sorted(valid_cache[deal.pipeline_type])}")
        await _check_meddpicc_bulk(session, [deal for deal in deals_by_id.values() if deal.stage != payload.stage], payload.stage)
        stage_note = await _check_stage_note(session, _user, payload.stage, payload.stage_note, now.date())
        if stage_note is None:
            _normalize_close_reason(payload.stage, payload.reason, payload.reason_detail)
        else:
            _normalize_close_reason(payload.stage, *stage_notes.close_reason_of(stage_note))
        _validate_stage_hold(payload.stage, payload.do_not_target, payload.do_not_target_reason, payload.revisit_date, now.date())

    for deal_id in payload.deal_ids:
        deal = deals_by_id.get(deal_id)
        if deal is None:
            continue

        update_data: dict = {}
        previous_stage = deal.stage
        stage_changed = bool(payload.stage) and payload.stage != deal.stage

        if payload.reassign and payload.assigned_to_id != deal.assigned_to_id:
            update_data["assigned_to_id"] = payload.assigned_to_id

        if payload.add_tags:
            existing = list(deal.tags or [])
            new_tags = [t for t in dict.fromkeys(payload.add_tags) if t and t not in existing]
            if new_tags:
                update_data["tags"] = existing + new_tags

        # Nothing actually changes for this deal: no write, no count, no
        # broadcast (each broadcast makes every open Pipeline tab refetch).
        if not update_data and not stage_changed:
            continue

        if stage_changed:
            update_data.update(
                await _begin_stage_transition(
                    session,
                    deal,
                    payload.stage,
                    user=_user,
                    source="bulk_update",
                    at=now,
                    reason=payload.reason,
                    reason_detail=payload.reason_detail,
                    note=" (bulk)",
                    do_not_target=payload.do_not_target,
                    do_not_target_reason=payload.do_not_target_reason,
                    revisit_date=payload.revisit_date,
                    stage_note=stage_note,
                )
            )

        update_data["updated_at"] = now
        upd = await repo.update(deal, update_data, commit=False)
        updated_ids.append((deal_id, upd.stage if stage_changed else None))

        if stage_changed:
            await _finish_stage_transition(session, upd, source="bulk_update", at=now)
            moves.append(_StageMove(upd.name, previous_stage, upd.stage, now))
        await _owners_to_account(session, upd, update_data)

    await session.commit()
    for deal_id, new_stage in updated_ids:
        if new_stage:
            broadcaster.publish_deal_change("deal.stage_changed", str(deal_id), new_stage)
        else:
            broadcaster.publish_deal_change("deal.updated", str(deal_id))
    _schedule_stage_alert(background_tasks, moves, _user)
    _queue_stage_note_transcript(stage_note)
    return {"updated": len(updated_ids)}


# ── Get single ───────────────────────────────────────────────────────────────

@router.get("/{deal_id}", response_model=DealRead)
async def get_deal(deal_id: UUID, session: DBSession, _user: CurrentUser):
    view_all = _user.is_admin or await can_view_all_deals(session, _user)
    result = await DealRepository(session).get_with_joins(
        deal_id, user_id=_user.id, is_admin=view_all
    )
    if not result:
        # 404 (not 403) so a non-admin can't probe which deal ids exist.
        raise NotFoundError(f"Deal {deal_id} not found")
    return result


# ── Update ───────────────────────────────────────────────────────────────────

@router.put("/{deal_id}", response_model=DealRead)
async def update_deal(
    deal_id: UUID,
    payload: DealUpdate,
    session: DBSession,
    _user: CurrentUser,
    background_tasks: BackgroundTasks = None,
):
    repo = DealRepository(session)
    deal = await _get_deal_for_update(session, deal_id)
    view_all = _user.is_admin or await can_view_all_deals(session, _user)
    if not can_see_deal(deal, _user, view_all):
        raise NotFoundError(f"Deal {deal_id} not found")
    update_data = payload.model_dump(exclude_unset=True)
    also_account = update_data.pop("also_account", True)
    await _not_an_sdr(session, update_data.get("assigned_to_id"))
    # Not columns: the win/loss reason travels beside a stage change, exactly
    # as on PATCH /deals/{id}/stage.
    close_reason = update_data.pop("reason", None)
    close_reason_detail = update_data.pop("reason_detail", None)
    stage_note_body = update_data.pop("stage_note", None)
    previous_stage = deal.stage
    previous_company_id = deal.company_id

    if "source" in update_data and update_data["source"] != deal.source:
        if update_data["source"] is None:
            update_data["source"] = source_of(marketing=bool(deal.is_marketing_lead), channel=deal.marketing_source, booked_from=deal.meeting_booked_from)
        elif update_data["source"] not in CHOSEN_BY_A_REP:
            raise ValidationError("The CRM sets a deal's source. Only Referral and Partner are picked by hand.")

    if "qualification" in update_data and update_data["qualification"] is not None:
        # Merge per key (RFC 7386) instead of replacing the column: a drawer
        # holding a stale copy must not erase close reasons, AI output or
        # another rep's MEDDPICC edit it never saw. An explicit null clears
        # one key; `qualification: null` still clears the whole column.
        update_data["qualification"] = merge_patch(deal.qualification, update_data["qualification"])

    for key in _NORMALIZED_TEXT_FIELDS:
        if key in update_data:
            update_data[key] = _normalize_optional_text(update_data.get(key))

    # Drop every field the request merely restates. The drawer PATCHes on each
    # blur, and every write used to bump updated_at and broadcast deal.updated,
    # which makes every open Pipeline tab refetch the whole board.
    update_data = {
        key: value for key, value in update_data.items() if not _is_unchanged(deal, key, value)
    }
    if not update_data:
        return await repo.get_with_joins(deal_id) or deal

    # Default a due date when a rep sets a next step without one, so Beacon
    # reminds them. Skip if the same request sets/clears the due explicitly,
    # or the deal already has one (don't override). Only for a next step that
    # actually changed — re-saving the same text is not "setting" one.
    if (
        update_data.get("next_step")
        and "next_step_due_at" not in update_data
        and deal.next_step_due_at is None
    ):
        update_data["next_step_due_at"] = _default_next_step_due()

    now = datetime.utcnow()
    stage_changed = "stage" in update_data
    if stage_changed:
        pt = update_data.get("pipeline_type", deal.pipeline_type)
        valid = await _valid_stages(session, pt)
        if update_data["stage"] not in valid:
            raise ValidationError(f"Invalid stage. Must be one of: {sorted(valid)}")

    # Detect demo reschedule: close_date_est changed to a new value on a
    # demo_scheduled deal that already had a date set. Logged as a separate
    # activity so analytics can count it independently from general field changes.
    close_date_rescheduled = (
        "close_date_est" in update_data
        and update_data["close_date_est"] is not None
        and deal.close_date_est is not None         # had a date before → reschedule
        and str(update_data["close_date_est"]) != str(deal.close_date_est)  # actually changed
        and deal.stage in ("discovery_scheduled", "demo_scheduled")
    )

    # Any close date edit (set, change, clear) is a visible event in the deal
    # timeline. The demo-scheduled reschedule branch above keeps its dedicated
    # `demo_rescheduled` activity for analytics; here we cover every other case
    # (initial set on a new deal, push/extend on later stages, clearing) so the
    # AE can see when their forecast date moved and why.
    close_date_changed = (
        "close_date_est" in update_data
        and str(update_data["close_date_est"]) != str(deal.close_date_est)
    )

    # Auto-log field changes
    changes: list[str] = []
    if "value" in update_data and update_data["value"] != deal.value:
        changes.append(f"Amount changed to ${update_data['value']}")
    if "priority" in update_data and update_data["priority"] != deal.priority:
        changes.append(f"Priority changed to {update_data['priority']}")
    if "priority_tag" in update_data and update_data["priority_tag"] != deal.priority_tag:
        changes.append(f"Priority changed to {update_data['priority_tag'] or 'none'}")
    if "assigned_to_id" in update_data and str(update_data.get("assigned_to_id")) != str(deal.assigned_to_id):
        changes.append("Assignee changed")
    if "commit_to_deal" in update_data and update_data["commit_to_deal"] != deal.commit_to_deal:
        label = "committed" if update_data["commit_to_deal"] else "uncommitted"
        changes.append(f"Deal {label}")
    if close_date_changed and not close_date_rescheduled:
        # Suppressed when the demo-rescheduled branch already logs a dedicated
        # activity for the same write — otherwise the timeline gets two entries
        # for one edit.
        old_close = deal.close_date_est.isoformat() if deal.close_date_est else None
        new_close = update_data["close_date_est"]
        new_iso = new_close.isoformat() if new_close else None
        if new_iso and old_close:
            changes.append(f"Close date changed from {old_close} to {new_iso}")
        elif new_iso:
            changes.append(f"Close date set to {new_iso}")
        else:
            changes.append(f"Close date cleared (was {old_close})")
    if "next_step" in update_data:
        changes.append(_summarize_text_change("Next step", update_data["next_step"]))
        # Only stamp next_step_updated_at when the text itself changed (no-op
        # restatements were dropped above).
        update_data["next_step_updated_at"] = now
    if "qualification_reason" in update_data:
        changes.append(_summarize_text_change("Qualification criteria", update_data["qualification_reason"]))
    if "description" in update_data:
        changes.append(_summarize_text_change("Description", update_data["description"]))

    update_data["updated_at"] = now

    # The stage audit rows are staged BEFORE the row is written and everything
    # commits once below, so a moved deal can never be left without its
    # history row (the drift stage-history analytics cannot detect).
    stage_note = None
    if stage_changed:
        await _check_meddpicc(session, _user, deal, update_data["stage"], now, qualification=update_data.get("qualification", deal.qualification))
        stage_note = await _check_stage_note(session, _user, update_data["stage"], stage_note_body, now.date())
        update_data.update(
            await _begin_stage_transition(
                session,
                deal,
                update_data["stage"],
                user=_user,
                source="deal_update",
                at=now,
                reason=close_reason,
                reason_detail=close_reason_detail,
                stage_note=stage_note,
                # A qualification edited in this same request is the base the
                # close reason merges into (an explicit null means "start empty").
                base_qualification=(update_data["qualification"] or {}) if "qualification" in update_data else None,
            )
        )

    updated = await repo.update(deal, update_data, commit=False)

    # Re-link the account's contacts when the deal is pointed at a (new) company.
    company_changed = updated.company_id is not None and updated.company_id != previous_company_id
    if company_changed:
        try:
            from app.services.deal_linker import reconcile_deal_stakeholders

            async with session.begin_nested():
                await reconcile_deal_stakeholders(session, updated, create_from_signals=False)
        except Exception:
            logger.exception("deal update: stakeholder link failed for %s", deal_id)
            # Rolling back the savepoint expired the deal (the linker touched
            # stakeholder_count); re-read it now, while awaiting is allowed.
            await session.refresh(updated)

    if stage_changed:
        await _finish_stage_transition(session, updated, source="deal_update", at=now)
    if also_account:
        await _owners_to_account(session, updated, update_data)

    if changes:
        activity = Activity(
            deal_id=deal_id,
            type="field_change",
            source="system",
            content="; ".join(changes),
            created_by_id=_user.id,
        )
        session.add(activity)

    if close_date_rescheduled:
        session.add(Activity(
            deal_id=deal_id,
            type="demo_rescheduled",
            source="system",
            content=f"Demo rescheduled to {update_data['close_date_est']}",
            created_by_id=_user.id,
        ))

    await session.commit()

    kind = "deal.stage_changed" if stage_changed else "deal.updated"
    broadcaster.publish_deal_change(kind, str(deal_id), updated.stage)
    if stage_changed:
        _schedule_stage_alert(
            background_tasks,
            [_StageMove(updated.name, previous_stage, updated.stage, now)],
            _user,
        )
    _queue_stage_note_transcript(stage_note)

    return await repo.get_with_joins(deal_id) or updated


@router.patch("/{deal_id}", response_model=DealRead)
async def patch_deal(
    deal_id: UUID,
    payload: DealUpdate,
    session: DBSession,
    _user: CurrentUser,
    background_tasks: BackgroundTasks = None,
):
    """PATCH alias for update_deal — same logic."""
    return await update_deal(deal_id, payload, session, _user, background_tasks)


@router.post("/{deal_id}/meddpicc/auto-fill", response_model=DealRead)
async def auto_fill_meddpicc(deal_id: UUID, session: DBSession, _user: CurrentUser):
    repo = DealRepository(session)
    deal = await repo.get_or_raise(deal_id)

    assist_payload = await generate_meddpicc_assist(session, deal)
    # The assist call takes seconds; re-read (and lock) the row before writing
    # so edits saved meanwhile — notes, close reasons — survive. Only the two
    # keys the assist owns are replaced.
    deal = await _get_deal_for_update(session, deal_id)
    qualification = dict(deal.qualification) if isinstance(deal.qualification, dict) else {}
    qualification["meddpicc"] = assist_payload["meddpicc"]
    qualification["meddpicc_ai"] = assist_payload["meddpicc_ai"]

    updated = await repo.update(
        deal,
        {
            "qualification": qualification,
            "updated_at": datetime.utcnow(),
        },
    )
    session.add(
        Activity(
            deal_id=deal_id,
            type="qualification_update",
            source="beacon_ai",
            content="Beacon AI refreshed MEDDPICC from current deal evidence.",
        )
    )
    await session.commit()

    return await repo.get_with_joins(deal_id) or updated


# ── Stage move ───────────────────────────────────────────────────────────────

class DealStageMoveRequest(BaseModel):
    stage: Optional[str] = None
    # Marking it do not target needs a reason. A revisit date applies to on_hold (it defaults to
    # the workspace's window) and nurture.
    do_not_target: bool = False
    do_not_target_reason: Optional[str] = None
    revisit_date: Optional[date] = None
    # Win/loss close reason (shared CLOSE_REASONS enum) + optional free text.
    # Required when stage=closed_lost, optional for closed_won, ignored for
    # every other target stage.
    reason: Optional[str] = None
    reason_detail: Optional[str] = None
    # What a move into a stage that needs a note has to carry.
    stage_note: Optional[StageNoteIn] = None
    # Set by Zippy when a person applies its suggestion. Agents' moves are exempt from the note, and the history says who moved it.
    via: Optional[Literal["zippy"]] = None
    # The Head of Sales approving a request to move a deal that's short of the stage's MEDDPICC, with an optional note.
    meddpicc_request_id: Optional[UUID] = None
    meddpicc_note: Optional[str] = None
    # The Head of Sales or an admin moving a deal although it's short, and why.
    move_anyway_reason: Optional[str] = None


def _stage_alert_recipients(configured: object) -> list[str]:
    """The stage-alert list, filtered for this environment.

    Same non-production guard as the scheduled reports
    (``SALES_REPORT_NONPROD_RECIPIENTS``): outside production only allowlisted
    addresses get mail, because staging runs on copies of the production
    database and would otherwise email the real alert list on every test move.
    """
    from app.config import settings as app_settings
    from app.services.weekly_digest import is_production_environment

    recipients = [
        str(item).strip()
        for item in (configured if isinstance(configured, list) else [])
        if str(item or "").strip()
    ]
    if is_production_environment():
        return recipients
    allowed = {
        email.strip().lower()
        for email in app_settings.SALES_REPORT_NONPROD_RECIPIENTS.split(",")
        if email.strip()
    }
    return [email for email in recipients if email.lower() in allowed]


async def _send_stage_change_alert_background(
    moves: list[_StageMove],
    changed_by_name: str,
) -> None:
    """Live email alert for stage moves — every move, any deal, any stage,
    sent right away rather than batched into the weekly CRM Digest. A bulk
    move sends ONE email listing every deal it moved. Opens its own session
    (the request's is long gone by the time this runs) and never lets a send
    failure surface back to the rep — the move itself already committed and
    returned before this even starts.

    Sent via the workspace's connected Gmail "report sender" (same account
    the scheduled sales reports and weekly digest use — see weekly_digest.py),
    not Resend: Resend's account here is unverified for any domain, so it can
    only deliver to the account owner's own address and 403s on every other
    recipient.
    """
    import html

    from app.clients.gmail_sender import GMAIL_RECONNECT_REQUIRED_ERROR, send_gmail_email
    from app.database import AsyncSessionLocal
    from app.models.settings import WorkspaceSettings
    from app.services.analytics_settings import get_analytics_settings
    from app.services.deal_stages import get_configured_deal_stages

    if not moves:
        return
    label_for_log = moves[0].deal_name if len(moves) == 1 else f"{len(moves)} deals"
    async with AsyncSessionLocal() as session:
        try:
            settings = await get_analytics_settings(session)
            recipients = _stage_alert_recipients(settings.get("stage_change_alert_emails"))
            if not recipients:
                return

            settings_row = await session.get(WorkspaceSettings, 1)
            if (
                not settings_row
                or not settings_row.report_sender_email
                or not settings_row.report_sender_connected_email
                or not settings_row.report_sender_token_data
            ):
                logger.warning(
                    "stage-change alert: report sender Gmail account not connected — skipping %s",
                    label_for_log,
                )
                return
            if settings_row.report_sender_email.lower() != settings_row.report_sender_connected_email.lower():
                logger.warning(
                    "stage-change alert: configured sender %s does not match connected Gmail %s — skipping %s",
                    settings_row.report_sender_email, settings_row.report_sender_connected_email, label_for_log,
                )
                return

            stages = await get_configured_deal_stages(session)
            label_by_id = {s["id"]: s["label"] for s in stages}

            def _label(stage: str) -> str:
                return label_by_id.get(stage, stage.replace("_", " ").title())

            cell = "padding:8px 14px;border:1px solid #dde3ec;"
            safe_by = html.escape(changed_by_name)
            html_rows: list[str] = []
            plain_rows: list[str] = []
            for move in moves:
                from_label, to_label = _label(move.from_stage), _label(move.to_stage)
                when_str = move.at.strftime("%b %d, %Y, %I:%M %p") + " UTC"
                html_rows.append(
                    f"""
              <tr>
                <td style="{cell}font-weight:700;">{html.escape(move.deal_name)}</td>
                <td style="{cell}">{html.escape(f"{from_label} → {to_label}")}</td>
                <td style="{cell}">{safe_by}</td>
                <td style="{cell}">{html.escape(when_str)}</td>
              </tr>"""
                )
                plain_rows.append(
                    f"Deal: {move.deal_name}\nMove: {from_label} -> {to_label}\nChanged by: {changed_by_name}\nWhen: {when_str}"
                )
            html_body = f"""
            <table style="border-collapse:collapse;font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;">
              <tr style="background:#f4f6fa;">
                <th style="{cell}text-align:left;">Deal</th>
                <th style="{cell}text-align:left;">Move</th>
                <th style="{cell}text-align:left;">Changed by</th>
                <th style="{cell}text-align:left;">When</th>
              </tr>{"".join(html_rows)}
            </table>
            """
            plain_body = "\n\n".join(plain_rows)
            if len(moves) == 1:
                subject = f"Pipeline move: {moves[0].deal_name} → {_label(moves[0].to_stage)}"
            else:
                targets = {move.to_stage for move in moves}
                suffix = f" → {_label(targets.pop())}" if len(targets) == 1 else ""
                subject = f"Pipeline move: {len(moves)} deals{suffix}"

            token_data = settings_row.report_sender_token_data
            reconnect_failure: dict | None = None
            failures: list[str] = []
            for email in recipients:
                if reconnect_failure is not None:
                    continue
                try:
                    result, token_data = await send_gmail_email(
                        token_data=token_data,
                        from_email=settings_row.report_sender_email,
                        to=email,
                        subject=subject,
                        body=plain_body,
                        html_body=html_body,
                        from_name="Beacon Pipeline Alerts",
                    )
                except Exception as exc:
                    logger.exception("stage-change alert: send to %s failed for %s", email, label_for_log)
                    result = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
                if result.get("reconnect_required"):
                    reconnect_failure = dict(result)
                if result.get("status") != "sent":
                    failures.append(f"{email}: {result.get('error') or 'Gmail send failed'}")

            if token_data != settings_row.report_sender_token_data:
                settings_row.report_sender_token_data = token_data
            if reconnect_failure is not None:
                settings_row.report_sender_last_error = GMAIL_RECONNECT_REQUIRED_ERROR
            elif failures:
                settings_row.report_sender_last_error = " | ".join(failures)[:500]
            else:
                settings_row.report_sender_last_error = None
            session.add(settings_row)
            await session.commit()
        except Exception:
            logger.exception("stage-change alert background task failed for %s", label_for_log)


@router.patch("/{deal_id}/stage", response_model=DealRead)
async def move_stage(
    deal_id: UUID,
    body: DealStageMoveRequest,
    session: DBSession,
    _user: CurrentUser,
    background_tasks: BackgroundTasks,
):
    new_stage = body.stage
    if not new_stage:
        raise ValidationError("stage is required")

    repo = DealRepository(session)
    deal = await _get_deal_for_update(session, deal_id)
    view_all = _user.is_admin or await can_view_all_deals(session, _user)
    if not can_see_deal(deal, _user, view_all):
        raise NotFoundError(f"Deal {deal_id} not found")

    valid = await _valid_stages(session, deal.pipeline_type)
    if new_stage not in valid:
        raise ValidationError(f"Invalid stage for {deal.pipeline_type}. Must be one of: {sorted(valid)}")

    old_stage = deal.stage
    if new_stage == old_stage:
        return await repo.get_with_joins(deal_id)

    transition_at = datetime.utcnow()
    source = "zippy" if body.via == "zippy" else "stage_move"
    await _check_meddpicc(session, _user, deal, new_stage, transition_at, request_id=body.meddpicc_request_id, note=body.meddpicc_note, move_anyway_reason=body.move_anyway_reason)
    stage_note = None if body.via == "zippy" else await _check_stage_note(session, _user, new_stage, body.stage_note, transition_at.date())
    update_data = await _begin_stage_transition(
        session,
        deal,
        new_stage,
        user=_user,
        source=source,
        at=transition_at,
        reason=body.reason,
        reason_detail=body.reason_detail,
        do_not_target=body.do_not_target,
        do_not_target_reason=body.do_not_target_reason,
        revisit_date=body.revisit_date,
        stage_note=stage_note,
    )
    update_data["updated_at"] = transition_at
    await repo.update(deal, update_data, commit=False)
    await _finish_stage_transition(session, deal, source=source, at=transition_at)
    await session.commit()
    _queue_stage_note_transcript(stage_note)

    broadcaster.publish_deal_change("deal.stage_changed", str(deal_id), new_stage)
    _schedule_stage_alert(
        background_tasks,
        [_StageMove(deal.name, old_stage, new_stage, transition_at)],
        _user,
    )

    return await repo.get_with_joins(deal_id)


# ── Documents ────────────────────────────────────────────────────────────────
# Files a rep attaches to a deal (proposals, contracts, decks) from the deal
# drawer's Documents tab. Stored as bytea directly on the row — no S3/GCS
# configured anywhere in this app — same pattern as zippy_generated_docs
# (migration 116). MAX_DEAL_DOCUMENT_BYTES guards against someone dumping
# something huge into the database; comfortably above any real proposal/deck.
MAX_DEAL_DOCUMENT_BYTES = deal_documents.MAX_BYTES  # 25 MB (Rakesh, 4 Nov)


async def _get_visible_deal_or_404(session, deal_id: UUID, _user) -> Deal:
    repo = DealRepository(session)
    deal = await repo.get_or_raise(deal_id)
    view_all = _user.is_admin or await can_view_all_deals(session, _user)
    if not can_see_deal(deal, _user, view_all):
        raise NotFoundError(f"Deal {deal_id} not found")
    return deal


@router.get("/{deal_id}/documents", response_model=list[DealDocumentRead])
async def list_deal_documents(deal_id: UUID, session: DBSession, _user: CurrentUser):
    await _get_visible_deal_or_404(session, deal_id, _user)
    rows = (await session.execute(
        select(DealDocument)
        .where(DealDocument.deal_id == deal_id)
        .order_by(DealDocument.created_at.desc())
    )).scalars().all()
    return [DealDocumentRead(**row.model_dump(exclude={"data"})) for row in rows]


@router.post("/{deal_id}/documents", response_model=DealDocumentRead, status_code=201)
async def upload_deal_document(
    deal_id: UUID,
    session: DBSession,
    _user: CurrentUser,
    file: UploadFile = File(...),
):
    await _get_visible_deal_or_404(session, deal_id, _user)

    file_bytes = await file.read()
    if not file_bytes:
        raise ValidationError("File is empty.")
    if len(file_bytes) > MAX_DEAL_DOCUMENT_BYTES:
        raise ValidationError(f"File too large — max {MAX_DEAL_DOCUMENT_BYTES // (1024 * 1024)} MB.")

    # The same file already on the deal (from an email, or uploaded before) is one row: this upload is added to its sources.
    by_name = _user.name or _user.email
    document_id, new = await deal_documents.add_file(
        session, deal_id, file_bytes, filename=file.filename or "unnamed", content_type=file.content_type, kind="upload",
        at=datetime.utcnow(), user_id=_user.id, by_name=by_name,
    )
    if new:
        session.add(Activity(
            deal_id=deal_id,
            type="document_uploaded",
            source="user",
            content=f"{by_name} uploaded {file.filename or 'unnamed'}",
            created_by_id=_user.id,
        ))
    await session.commit()
    doc = await session.get(DealDocument, document_id, populate_existing=True)
    return DealDocumentRead(**doc.model_dump(exclude={"data"}))


# Hosts a Google Drive "webViewLink" lives on. The link is rendered as a
# clickable link and /download redirects to it, so anything else — a
# javascript: URL above all — must never be stored.
_GOOGLE_DRIVE_HOSTS = frozenset({"drive.google.com", "docs.google.com"})


def _google_drive_link_or_none(value: Optional[str]) -> Optional[str]:
    """``value`` if it is an https Google Drive/Docs URL, else None."""
    try:
        cleaned = clean_web_url(value)
    except UnsafeURLError:
        return None
    if not cleaned:
        return None
    parts = urlsplit(cleaned)
    if parts.scheme.lower() != "https" or (parts.hostname or "").lower() not in _GOOGLE_DRIVE_HOSTS:
        return None
    return cleaned


class LinkDriveDocumentRequest(BaseModel):
    drive_file_id: str
    filename: str
    web_view_link: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes: Optional[int] = None

    @field_validator("web_view_link")
    @classmethod
    def _drive_link_only(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        link = _google_drive_link_or_none(value)
        if link is None:
            raise ValueError("web_view_link must be an https Google Drive or Docs link")
        return link


@router.post("/{deal_id}/documents/drive", response_model=DealDocumentRead, status_code=201)
async def link_drive_document(
    deal_id: UUID,
    payload: LinkDriveDocumentRequest,
    session: DBSession,
    _user: CurrentUser,
):
    """Attach an EXISTING Google Drive file to a deal — a reference only, no
    bytes ever land in Postgres for this path. The rep picked the file from
    their own Drive (GET /drive/folders + GET /drive/folders/{id}/files), so
    it already lives in their Drive; this just records that it's relevant to
    this deal.
    """
    await _get_visible_deal_or_404(session, deal_id, _user)

    doc = DealDocument(
        deal_id=deal_id,
        filename=payload.filename,
        content_type=payload.mime_type,
        size_bytes=payload.size_bytes,
        source="drive",
        drive_file_id=payload.drive_file_id,
        drive_web_view_link=payload.web_view_link,
        uploaded_by_id=_user.id,
        uploaded_by_name=_user.name or _user.email,
    )
    session.add(doc)
    await session.flush()
    await deal_documents.linked(session, doc.id, payload.filename, _user.id, doc.uploaded_by_name, doc.created_at)
    session.add(Activity(
        deal_id=deal_id,
        type="document_uploaded",
        source="user",
        content=f"{doc.uploaded_by_name} linked {doc.filename} from Google Drive",
        created_by_id=_user.id,
    ))
    await session.commit()
    await session.refresh(doc)
    return DealDocumentRead(**doc.model_dump(exclude={"data"}))


@router.get("/{deal_id}/documents/{document_id}/download")
async def download_deal_document(deal_id: UUID, document_id: UUID, session: DBSession, _user: CurrentUser):
    await _get_visible_deal_or_404(session, deal_id, _user)
    doc = await session.get(DealDocument, document_id)
    if not doc or doc.deal_id != deal_id:
        raise NotFoundError("Document not found")

    # Drive-linked documents carry no bytes — send the rep straight to their
    # own Drive instead. The frontend normally opens drive_web_view_link
    # directly without hitting this route at all; this is the defensive
    # fallback for a direct navigation.
    if doc.source == "drive":
        # Re-checked on the way out: rows saved before the link was validated
        # on write may hold anything, and this route redirects to it.
        link = _google_drive_link_or_none(doc.drive_web_view_link)
        if not link:
            raise NotFoundError("This Drive link is no longer available.")
        return RedirectResponse(link)

    data = doc.data
    if data is None and doc.offloaded_at is not None:
        # Its stored copy was taken out after 180 days: it opens from Gmail, through the mailbox it was synced from.
        data = await deal_documents_gmail.fetch_back(session, doc)
        if data is None:
            raise NotFoundError("This file is older than 180 days and opens from Gmail, but the mailbox it came to no longer has it or isn't connected.")
    if data is None:
        raise NotFoundError("Document has no file content.")

    # ASCII-only fallback plus RFC 5987 form (same as zippy.py's document
    # download), so a filename with an accent can't produce a header the
    # browser rejects.
    ascii_name = doc.filename.encode("ascii", "replace").decode("ascii").replace('"', "")
    quoted = quote(doc.filename)
    return Response(
        content=data,
        media_type=doc.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quoted}',
            "Content-Length": str(len(data)),
            # Files now come from outside senders' email too: never let the browser guess a type and run it.
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{deal_id}/documents/{document_id}", status_code=204)
async def delete_deal_document(deal_id: UUID, document_id: UUID, session: DBSession, _user: CurrentUser):
    """Archives it (spec 53.2): nothing is deleted from a deal, and an archived file can be restored."""
    await _get_visible_deal_or_404(session, deal_id, _user)
    doc = await session.get(DealDocument, document_id)
    if not doc or doc.deal_id != deal_id:
        raise NotFoundError("Document not found")
    await deal_documents.archive(session, deal_id, document_id, _user.id, _user.name or _user.email, datetime.utcnow())
    await session.commit()


@router.post("/{deal_id}/documents/{document_id}/restore", status_code=204)
async def restore_deal_document(deal_id: UUID, document_id: UUID, session: DBSession, _user: CurrentUser):
    await _get_visible_deal_or_404(session, deal_id, _user)
    doc = await session.get(DealDocument, document_id)
    if not doc or doc.deal_id != deal_id:
        raise NotFoundError("Document not found")
    await deal_documents.restore(session, deal_id, document_id)
    await session.commit()


# ── Delete ───────────────────────────────────────────────────────────────────

@router.delete("/{deal_id}", status_code=204)
async def delete_deal(deal_id: UUID, session: DBSession, _admin: AdminUser):
    """SOFT-delete a deal (admin).

    The old hard cascade removed the deal's activities and (via FK CASCADE) its
    stage-history rows, so deleting a test/dead deal retroactively changed
    every historical outcome metric built on that history. Now the deal just
    leaves current-state surfaces via deleted_at; open system tasks on it are
    dismissed so they don't nag about an invisible deal.

    Reversible: GET /deals/trash lists what is in here and
    POST /deals/{id}/restore brings a deal back (Settings -> Trash in the UI).
    The tasks dismissed above stay dismissed — see the restore docstring.
    """
    repo = DealRepository(session)
    deal = await repo.get_or_raise(deal_id)
    if deal.deleted_at is None:
        deal.deleted_at = datetime.utcnow()
        deal.updated_at = deal.deleted_at
        session.add(deal)
        from sqlalchemy import update as sa_update

        from app.models.task import Task

        await session.execute(
            sa_update(Task)
            .where(Task.entity_type == "deal", Task.entity_id == deal_id, Task.status == "open")
            .values(status="dismissed", updated_at=datetime.utcnow())
            .execution_options(synchronize_session=False)
        )
        await session.commit()

        broadcaster.publish_deal_change("deal.deleted", str(deal_id), deal.stage)


@router.post("/{deal_id}/restore", response_model=DealRestoreResponse)
async def restore_deal(deal_id: UUID, session: DBSession, _admin: AdminUser):
    """Bring a soft-deleted deal back onto the board (admin).

    Restores the DEAL ROW ONLY. Its activities, stage history, milestones and
    contact links were never removed by the soft delete, so they are already
    attached and come back with it — the board, pipeline value and stage
    history all read correctly again the moment deleted_at clears.

    What does NOT come back: the open tasks ``delete_deal`` dismissed. They stay
    dismissed on purpose — a task's due date does not pause while the deal sits
    in the trash, so re-opening them would hand the owner a pile of
    already-overdue nags instead of a working deal. The task rows and their
    comments are intact; re-open the ones that still matter from the task
    center.

    A deal whose COMPANY is still soft-deleted restores fine but stays hidden
    on company-scoped surfaces — restore the account instead
    (POST /companies/{id}/restore), which brings its deals with it.
    """
    repo = DealRepository(session)
    deal = await repo.get_or_raise(deal_id)
    if deal.deleted_at is None:
        raise NotFoundError(f"Deal {deal_id} is not in the trash")

    deal.deleted_at = None
    deal.updated_at = datetime.utcnow()
    session.add(deal)
    await session.commit()
    return DealRestoreResponse(id=deal.id, name=deal.name, tasks_reopened=0)


# ── Deal Contacts ────────────────────────────────────────────────────────────

@router.get("/{deal_id}/contacts", response_model=list[DealContactRead])
async def list_deal_contacts(deal_id: UUID, session: DBSession, _user: CurrentUser):
    repo = DealRepository(session)
    await repo.get_or_raise(deal_id)
    return await repo.list_contacts(deal_id)


@router.post("/{deal_id}/contacts", response_model=DealContactRead, status_code=201)
async def add_deal_contact(deal_id: UUID, body: DealContactCreate, session: DBSession, _user: CurrentUser):
    repo = DealRepository(session)
    deal = await repo.get_or_raise(deal_id)

    # Idempotent link behavior for repeated client retries.
    existing_contacts = await repo.list_contacts(deal_id)
    existing = next((c for c in existing_contacts if c.contact_id == body.contact_id), None)
    if existing:
        return existing

    # Verify contact exists
    contact = await get_visible_contact(session, _user, body.contact_id)

    dc = await repo.add_contact(deal_id, body.contact_id, body.role, _user.id)

    # Auto-log
    name = f"{contact.first_name} {contact.last_name}"
    role_str = f" as {body.role}" if body.role else ""
    activity = Activity(
        deal_id=deal_id,
        type="contact_linked",
        source="system",
        content=f"Contact {name} linked{role_str}",
        contact_id=body.contact_id,
    )
    session.add(activity)
    await session.commit()

    contacts = await repo.list_contacts(deal_id)
    return next((c for c in contacts if c.contact_id == body.contact_id), dc)


@router.post("/{deal_id}/contacts/{contact_id}", response_model=DealContactRead, status_code=201)
async def add_deal_contact_by_path(deal_id: UUID, contact_id: UUID, session: DBSession, _user: CurrentUser):
    """Backward-compatible route used by older clients/tests."""
    payload = DealContactCreate(contact_id=contact_id)
    return await add_deal_contact(deal_id, payload, session, _user)


@router.delete("/{deal_id}/contacts/{contact_id}", status_code=204)
async def remove_deal_contact(deal_id: UUID, contact_id: UUID, session: DBSession, _user: CurrentUser):
    repo = DealRepository(session)
    await repo.get_or_raise(deal_id)
    removed = await repo.remove_contact(deal_id, contact_id)
    if not removed:
        raise NotFoundError("Contact not linked to this deal")


# ── Deal Activities ──────────────────────────────────────────────────────────

@router.get("/{deal_id}/timeline")
async def list_deal_timeline(
    deal_id: UUID,
    session: DBSession,
    _user: CurrentUser,
    limit: int = Query(default=150, ge=1, le=500),
):
    """Unified chronological timeline: activities + meetings, newest first."""
    await DealRepository(session).get_or_raise(deal_id)
    return {"items": await build_deal_timeline(session, deal_id, limit=limit, viewer_id=_user.id)}


@router.get("/{deal_id}/stage-history", response_model=list[DealStageHistoryRead])
async def list_deal_stage_history(deal_id: UUID, session: DBSession, _user: CurrentUser):
    """Ordered stage transitions for a deal (oldest first), so the UI can show
    the stage journey and time spent in each stage."""
    rows = (
        await session.execute(
            select(DealStageHistory)
            .where(DealStageHistory.deal_id == deal_id)
            .order_by(DealStageHistory.changed_at.asc())
        )
    ).scalars().all()
    return rows


@router.get("/{deal_id}/activities", response_model=list[ActivityRead])
async def list_deal_activities(deal_id: UUID, session: DBSession, _user: CurrentUser):
    from app.models.meeting import Meeting

    repo = DealRepository(session)
    deal = await repo.get_or_raise(deal_id)

    # Include activities directly on the deal, plus TLDV meeting activities
    # linked via the deal's company (where deal_id wasn't set on the activity)
    filters = [Activity.deal_id == deal_id]
    if deal.company_id:
        tldv_ext_ids = (
            select(("tldv:meeting:" + Meeting.external_source_id))
            .where(
                Meeting.company_id == deal.company_id,
                Meeting.external_source_id.isnot(None),
            )
        )
        tldv_transcript_ids = (
            select(("tldv:transcript:" + Meeting.external_source_id))
            .where(
                Meeting.company_id == deal.company_id,
                Meeting.external_source_id.isnot(None),
            )
        )
        filters.append(Activity.external_source_id.in_(tldv_ext_ids))
        filters.append(Activity.external_source_id.in_(tldv_transcript_ids))

    # Only the people on an email or in a meeting see it (gtm.modules.mailboxes.privacy).
    viewer = await privacy.viewer(session, _user.id)
    stmt = (
        select(Activity, User.name.label("user_name"))
        .outerjoin(User, Activity.created_by_id == User.id)
        .where(or_(*filters), privacy.emails_seen(ACTIVITIES, viewer))
        .order_by(Activity.created_at.desc())
    )
    rows = (await session.execute(stmt)).all()
    shown = {a.id for a in await visible_activities(session, [act for act, _ in rows], viewer)}

    # Deduplicate in case an activity has both deal_id and external_source_id match
    seen: set[UUID] = set()
    result = []
    for act, user_name in rows:
        if act.id in seen or act.id not in shown:
            continue
        seen.add(act.id)
        read = ActivityRead.model_validate(act)
        read.user_name = user_name
        result.append(read)
    return result


@router.post("/{deal_id}/activities", response_model=ActivityRead, status_code=201)
async def add_deal_comment(deal_id: UUID, body: dict, session: DBSession, user: CurrentUser):
    repo = DealRepository(session)
    await repo.get_or_raise(deal_id)

    content = body.get("body", "").strip()
    if not content:
        raise ValidationError("Comment body is required")

    activity = Activity(
        deal_id=deal_id,
        type="comment",
        source="manual",
        content=content,
        created_by_id=user.id,
    )
    session.add(activity)
    await session.commit()
    await session.refresh(activity)
    read = ActivityRead.model_validate(activity)
    read.user_name = user.name
    return read
