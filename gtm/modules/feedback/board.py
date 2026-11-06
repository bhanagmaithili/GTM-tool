"""The board: each task's stage, who can move it where, comments and history.

Nothing reaches Ready for development without an approver's click, and an approver's own click on Fix on priority or Approve is that
click. The approved solution is kept as it was. Every move records who and when.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback import attachments, tell
from gtm.modules.feedback.access import Access
from gtm.modules.feedback.models import FeedbackActivityRecord, FeedbackRecord
from gtm.modules.feedback.schemas import FeedbackActivityItem, FeedbackCounts, FeedbackEdit, FeedbackItem, FeedbackList, FeedbackMove, FeedbackRef
from gtm.modules.feedback.vocabulary import (
    BUILDING, BUILT, DUPLICATE, EDITABLE, IGNORED, LIVE, ON_ROADMAP, OPEN, PRIORITY, PRIORITY_HOURS, READY, REVIEW, ROADMAP, TABS, WAITING, FeedbackTab,
)  # fmt: skip
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import PageParams

_f = FeedbackRecord
_a = FeedbackActivityRecord
_HEADING = 120
_READY_ORDER = case((_f.stage == WAITING, 0), (_f.stage == READY, 1), (_f.stage == BUILDING, 2), else_=3)


def heading_of(row: FeedbackRecord) -> str:
    said = (row.title or row.text or row.transcript or "").strip()
    return said.splitlines()[0][:_HEADING] if said else "A voice note"


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {found for found in ids if found}
    if not wanted:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).tuples().all())


async def _items(session: AsyncSession, rows: list[FeedbackRecord]) -> list[FeedbackItem]:
    if not rows:
        return []
    ids = [row.id for row in rows]
    folded = (await session.execute(select(_f.duplicate_of_id, _f.sender_id).where(_f.duplicate_of_id.in_(ids)))).all()
    mains = {main for row in rows for main in (row.duplicate_of_id, row.suggested_duplicate_of_id) if main}
    main_rows = {row.id: row for row in (await session.scalars(select(_f).where(_f.id.in_(mains)))).all()} if mains else {}
    comments = dict((await session.execute(select(_a.feedback_id, func.count()).where(_a.feedback_id.in_(ids), _a.kind == "comment").group_by(_a.feedback_id))).tuples().all())
    files = await attachments.listed(session, ids)
    names = await _names(session, {person for row in rows for person in (row.sender_id, row.viewing_as_id, row.approved_by_id)} | {sender for _, sender in folded})
    raised_too: dict[uuid.UUID, list[str]] = {}
    for main_id, sender in folded:
        name = names.get(sender) if sender else None
        if name and name not in raised_too.setdefault(main_id, []):
            raised_too[main_id].append(name)
    found = []
    for row in rows:
        main = main_rows.get(row.duplicate_of_id) if row.duplicate_of_id else None
        suggested = main_rows.get(row.suggested_duplicate_of_id) if row.suggested_duplicate_of_id and row.stage in EDITABLE else None
        suggested = suggested if suggested is not None and suggested.stage in OPEN and not suggested.duplicate_of_id else None
        found.append(FeedbackItem(
            id=row.id, heading=heading_of(row), sender=names.get(row.sender_id) if row.sender_id else None, viewing_as=names.get(row.viewing_as_id) if row.viewing_as_id else None, page=row.page, text=row.text, has_audio=row.audio_id is not None, attachments=files.get(row.id, []),
            transcript=row.transcript, transcript_status=row.transcript_status, transcript_error=row.transcript_error, stage=row.stage, track=row.track, category=row.category, title=row.title, proposed_solution=row.proposed_solution,
            approved_solution=row.approved_solution, approved_by=names.get(row.approved_by_id) if row.approved_by_id else None, approved_at=row.approved_at, due_at=row.due_at, duplicate_of=FeedbackRef(id=main.id, heading=heading_of(main)) if main else None,
            suggested_duplicate_of=FeedbackRef(id=suggested.id, heading=heading_of(suggested)) if suggested else None, suggested_duplicate_reason=row.suggested_duplicate_reason if suggested else None, ai_read_at=row.ai_read_at,
            also_raised_by=raised_too.get(row.id, []), branch=row.branch, commit_sha=row.commit_sha, what_changed=row.what_changed, where_to_check=row.where_to_check, blocked_question=row.blocked_question, live_at=row.live_at, comments=comments.get(row.id, 0), created_at=row.created_at,
        ))  # fmt: skip
    return found


async def listing(session: AsyncSession, tab: FeedbackTab, paging: PageParams) -> FeedbackList:
    """One tab. Ready for development puts what's waiting for approval on top, then priority work by when it's due."""
    query = select(_f).where(_f.stage.in_(TABS[tab]))
    if tab == "ready":
        query = query.order_by(_READY_ORDER, _f.due_at.is_(None), _f.due_at, _f.created_at.desc(), _f.id)
    elif tab == "live":
        query = query.order_by(_f.live_at.desc().nulls_last(), _f.id)
    else:
        query = query.order_by(_f.created_at.desc(), _f.id)
    rows = (await session.scalars(query.limit(paging.limit).offset(paging.offset))).all()
    by_stage = dict((await session.execute(select(_f.stage, func.count()).group_by(_f.stage))).tuples().all())
    counts = {name: sum(by_stage.get(stage, 0) for stage in stages) for name, stages in TABS.items()}
    return FeedbackList(items=await _items(session, list(rows)), total=counts[tab], limit=paging.limit, offset=paging.offset, counts=FeedbackCounts(**counts))


async def open_tasks(session: AsyncSession, leave_out: uuid.UUID | None) -> list[FeedbackRef]:
    """What another task can be folded into."""
    rows = (await session.scalars(select(_f).where(_f.stage.in_(OPEN), _f.id != leave_out if leave_out else True).order_by(_f.created_at.desc()).limit(200))).all()
    return [FeedbackRef(id=row.id, heading=heading_of(row)) for row in rows]


async def to_do(session: AsyncSession, access: Access) -> int:
    """What's waiting for this person: Review for reviewers, and approvals too for an approver."""
    stages = [*([REVIEW] if access.review else []), *([WAITING] if access.approve else [])]
    return (await session.scalar(select(func.count()).select_from(_f).where(_f.stage.in_(stages))) or 0) if stages else 0


async def _locked(session: AsyncSession, feedback_id: uuid.UUID) -> FeedbackRecord:
    row = await session.scalar(select(_f).where(_f.id == feedback_id).with_for_update())
    if row is None:
        raise NotFound("That feedback isn't here any more.")
    return row


def log_activity(session: AsyncSession, feedback_id: uuid.UUID, kind: str, now: datetime, *, actor_id: uuid.UUID | None = None, label: str | None = None, from_stage: str | None = None, to_stage: str | None = None, body: str | None = None, steers: bool = False) -> None:
    session.add(_a(id=uuid.uuid4(), feedback_id=feedback_id, kind=kind, actor_id=actor_id, actor_label=label, from_stage=from_stage, to_stage=to_stage, body=body, steers=steers, created_at=now))


def move_to(session: AsyncSession, row: FeedbackRecord, stage: str, now: datetime, *, actor_id: uuid.UUID | None = None, label: str | None = None) -> None:
    log_activity(session, row.id, "stage", now, actor_id=actor_id, label=label, from_stage=row.stage, to_stage=stage)
    row.stage = stage


def _clear_approval(row: FeedbackRecord) -> None:
    row.approved_solution, row.approved_by_id, row.approved_at, row.due_at = None, None, None, None


async def _approve(session: AsyncSession, actor: Actor, row: FeedbackRecord, now: datetime) -> None:
    """The approver's click. It needs something for the build to follow: a solution, or a comment that steers it."""
    solution = (row.proposed_solution or "").strip()
    steered = await session.scalar(select(_a.id).where(_a.feedback_id == row.id, _a.kind == "comment", _a.steers.is_(True)).limit(1))
    if not solution and not steered:
        raise Unprocessable("Write the solution first, or comment how to do it, so the build has something to follow.")
    row.approved_solution, row.approved_by_id, row.approved_at = solution or None, actor.user_id, now
    row.due_at = now + timedelta(hours=PRIORITY_HOURS) if row.track == PRIORITY else None
    move_to(session, row, READY, now, actor_id=actor.user_id)
    await tell.settled(session, row.id, now)


def _need(allowed: bool, what: str) -> None:
    if not allowed:
        raise Forbidden(what)


def _from(row: FeedbackRecord, *stages: str) -> None:
    if row.stage not in stages:
        raise Conflict("Someone's already moved this. Refresh to see where it is now.")


def _running_build() -> str | None:
    """The commit this server was built from, if its image was told. Without that it reads "unknown"."""
    running = (os.getenv("BEACON_GIT_SHA") or "").strip()
    return running if running and running != "unknown" else None


async def _mark_done(session: AsyncSession, actor: Actor, row: FeedbackRecord, body: FeedbackMove, now: datetime) -> None:
    """A reviewer closes it from the board. It's Live, everyone who raised it hears what changed, and nobody still needs to look."""
    what_changed = (body.what_changed or "").strip()
    if not what_changed:
        raise Unprocessable("Say what changed. The email to whoever raised this carries it.")
    row.what_changed, row.where_to_check = what_changed, (body.where_to_check or "").strip() or None
    row.live_at, row.live_sha, row.blocked_question = now, _running_build(), None
    move_to(session, row, LIVE, now, actor_id=actor.user_id)
    await tell.live(session, row, heading_of(row), now)
    await tell.settled(session, row.id, now)


async def move(session: AsyncSession, actor: Actor, access: Access, feedback_id: uuid.UUID, body: FeedbackMove, now: datetime) -> FeedbackItem:
    _need(access.review, "Only a reviewer can move feedback.")
    row = await _locked(session, feedback_id)
    who = {"actor_id": actor.user_id}
    action = body.action
    if action == "fix_on_priority":
        _from(row, REVIEW)
        row.track = PRIORITY
        if access.approve:
            await _approve(session, actor, row, now)
        else:
            move_to(session, row, WAITING, now, **who)
            await tell.needs_you(session, row, heading_of(row), f"{actor.name} marked this Fix on priority, and it needs your approval.", now)
    elif action == "add_to_roadmap":
        _from(row, REVIEW)
        row.track = ON_ROADMAP
        move_to(session, row, ROADMAP, now, **who)
    elif action == "ask_approval":
        _from(row, ROADMAP)
        if access.approve:
            await _approve(session, actor, row, now)
        else:
            move_to(session, row, WAITING, now, **who)
            await tell.needs_you(session, row, heading_of(row), f"{actor.name} asked for your approval to build this from the roadmap.", now)
    elif action == "approve":
        _need(access.approve, "Only an approver can approve.")
        _from(row, ROADMAP, WAITING)
        await _approve(session, actor, row, now)
    elif action == "send_back":
        _need(access.approve, "Only an approver can send this back.")
        _from(row, WAITING, READY, BUILDING)
        _clear_approval(row)
        row.blocked_question = None
        move_to(session, row, ROADMAP if row.track == ON_ROADMAP else REVIEW, now, **who)
        await tell.settled(session, row.id, now)
    elif action == "mark_done":
        _from(row, READY, BUILDING, BUILT)
        await _mark_done(session, actor, row, body, now)
    elif action == "ignore":
        _from(row, REVIEW, ROADMAP)
        move_to(session, row, IGNORED, now, **who)
    else:
        _from(row, LIVE, IGNORED, DUPLICATE)
        _clear_approval(row)
        row.track, row.duplicate_of_id, row.live_at, row.live_sha, row.built_at, row.branch, row.commit_sha, row.what_changed, row.where_to_check, row.blocked_question = None, None, None, None, None, None, None, None, None, None
        move_to(session, row, REVIEW, now, **who)
    await session.commit()
    return (await _items(session, [row]))[0]


async def mark_duplicate(session: AsyncSession, actor: Actor, access: Access, feedback_id: uuid.UUID, of: uuid.UUID, now: datetime) -> FeedbackItem:
    """A person's decision, never the AI's. Fold it under the main task, along with anything already folded under it."""
    _need(access.review, "Only a reviewer can mark a duplicate.")
    row = await _locked(session, feedback_id)
    _from(row, REVIEW, ROADMAP)
    main = await session.get(_f, of)
    while main is not None and main.duplicate_of_id:
        main = await session.get(_f, main.duplicate_of_id)
    if main is None or main.id == row.id:
        raise Unprocessable("Pick a different task for this to fold into.")
    if main.stage not in OPEN:
        raise Unprocessable("That one's closed or already live. Reopen it first, or leave this as its own task.")
    for child in (await session.scalars(select(_f).where(_f.duplicate_of_id == row.id))).all():
        child.duplicate_of_id = main.id
    row.duplicate_of_id, row.suggested_duplicate_of_id, row.suggested_duplicate_reason = main.id, None, None
    move_to(session, row, DUPLICATE, now, actor_id=actor.user_id)
    await session.commit()
    return (await _items(session, [row]))[0]


async def dismiss_suggestion(session: AsyncSession, actor: Actor, access: Access, feedback_id: uuid.UUID, now: datetime) -> FeedbackItem:
    """A reviewer says it isn't the same. The AI's suggestion goes, and the task stays where it is."""
    _need(access.review, "Only a reviewer can decide this.")
    row = await _locked(session, feedback_id)
    if row.suggested_duplicate_of_id:
        row.suggested_duplicate_of_id, row.suggested_duplicate_reason = None, None
        log_activity(session, row.id, "edit", now, actor_id=actor.user_id, body="Said it isn't a duplicate")
    await session.commit()
    return (await _items(session, [row]))[0]


async def read_again(session: AsyncSession, actor: Actor, access: Access, feedback_id: uuid.UUID, ai_read_on: bool, now: datetime) -> FeedbackItem:
    """The next tick reads it once more, and fills in only what's still blank."""
    _need(access.review, "Only a reviewer can ask for this.")
    if not ai_read_on:
        raise Conflict("The AI read is switched off. An approver can turn it on in Settings → Feedback.")
    row = await _locked(session, feedback_id)
    if row.stage not in EDITABLE:
        raise Conflict("It's past the point of changing. An approver can send it back first.")
    row.ai_read_at = None
    log_activity(session, row.id, "edit", now, actor_id=actor.user_id, body="Asked the AI to read it again")
    await session.commit()
    return (await _items(session, [row]))[0]


async def edit(session: AsyncSession, actor: Actor, access: Access, feedback_id: uuid.UUID, body: FeedbackEdit, now: datetime) -> FeedbackItem:
    _need(access.review, "Only a reviewer can change this.")
    row = await _locked(session, feedback_id)
    if row.stage not in EDITABLE:
        raise Conflict("It's past the point of changing. An approver can send it back first.")
    changes: dict[str, Any] = {}
    fields = body.model_fields_set
    if "title" in fields:
        changes["title"] = (body.title or "").strip() or None
    if "category" in fields:
        changes["category"] = body.category
    if "proposed_solution" in fields:
        changes["proposed_solution"] = (body.proposed_solution or "").strip() or None
    labels = {"title": "the title", "category": "the category", "proposed_solution": "the solution"}
    for name, value in changes.items():
        if getattr(row, name) != value:
            setattr(row, name, value)
            log_activity(session, row.id, "edit", now, actor_id=actor.user_id, body=f"Changed {labels[name]}")
    await session.commit()
    return (await _items(session, [row]))[0]


async def comment(session: AsyncSession, actor: Actor, access: Access, feedback_id: uuid.UUID, body: str, now: datetime) -> FeedbackActivityItem:
    """Everyone on the board can comment. A reviewer's steers the work until it's approved, and after that only an approver's does, so a comment can't skip the approval."""
    _need(access.see, "This page is only for the people feedback goes to.")
    said = body.strip()
    if not said:
        raise Unprocessable("Write something first.")
    row = await session.get(_f, feedback_id)
    if row is None:
        raise NotFound("That feedback isn't here any more.")
    steers = access.approve or (access.review and row.approved_at is None)
    entry = _a(id=uuid.uuid4(), feedback_id=row.id, kind="comment", actor_id=actor.user_id, body=said, steers=steers, created_at=now)
    session.add(entry)
    if access.approve and row.blocked_question:
        await tell.settled(session, row.id, now)
    await session.commit()
    return FeedbackActivityItem(id=entry.id, kind="comment", actor=actor.name, from_stage=None, to_stage=None, body=said, steers=steers, created_at=now)


async def activity(session: AsyncSession, feedback_id: uuid.UUID) -> list[FeedbackActivityItem]:
    rows = (await session.scalars(select(_a).where(_a.feedback_id == feedback_id).order_by(_a.created_at, _a.id))).all()
    names = await _names(session, {row.actor_id for row in rows})
    return [FeedbackActivityItem(id=row.id, kind=row.kind, actor=(names.get(row.actor_id) if row.actor_id else None) or row.actor_label, from_stage=row.from_stage, to_stage=row.to_stage, body=row.body, steers=row.steers, created_at=row.created_at) for row in rows]


def _same_build(given: str, running: str | None) -> bool:
    short = min(len(given), len(running or ""))
    return short >= 7 and bool(running) and given[:short].lower() == running[:short].lower()


async def mark_live(session: AsyncSession, label: str, feedback_ids: list[uuid.UUID], deployed_sha: str, running_sha: str | None, now: datetime) -> int:
    """Built work is live, and everyone who raised it is told, once. Refused unless the build named is the one this server is running."""
    if not _same_build(deployed_sha.strip(), running_sha):
        raise Conflict(f"This server is running {running_sha or 'an unknown build'}, not {deployed_sha}.")
    rows = [await _locked(session, feedback_id) for feedback_id in feedback_ids]
    for row in rows:
        _from(row, BUILT)
    told = 0
    for row in rows:
        row.live_at, row.live_sha = now, deployed_sha.strip()
        move_to(session, row, LIVE, now, label=label)
        told += await tell.live(session, row, heading_of(row), now)
    await session.commit()
    return told
