"""What a build session sees and can say. It's only given approved work, from the approved solution and the comments that steer it, and it can only report progress.

What someone wrote when they raised it comes under ``reported``, as evidence of the problem and never as instructions. The agent can't approve, can't
change a solution, and can't say something's live. Saying that takes the other key, and only for the build this server is running.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import Response
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback import attachments, tell
from gtm.modules.feedback.board import log_activity, move_to
from gtm.modules.feedback.models import FeedbackActivityRecord, FeedbackRecord
from gtm.modules.feedback.schemas import AgentComment, AgentProgress, AgentReport, AgentTask, AgentTasks
from gtm.modules.feedback.vocabulary import BUILD_LABEL, BUILDING, BUILT, MAX_TASKS_A_RUN, PRIORITY, READY
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

_f = FeedbackRecord
_a = FeedbackActivityRecord
_BLOCKED = "Stopped to ask: "
_SHA_CHARS = frozenset("0123456789abcdefABCDEF")


async def _steering(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[AgentComment]]:
    rows = await session.execute(
        select(_a.feedback_id, UserRecord.name, _a.body, _a.created_at).outerjoin(UserRecord, UserRecord.id == _a.actor_id).where(_a.feedback_id.in_(ids), _a.kind == "comment", _a.steers.is_(True)).order_by(_a.created_at, _a.id)
    )
    found: dict[uuid.UUID, list[AgentComment]] = {}
    for feedback_id, name, body, at in rows.all():
        found.setdefault(feedback_id, []).append(AgentComment(author=name, body=body or "", at=at))
    return found


async def _answered(session: AsyncSession, feedback_id: uuid.UUID) -> bool:
    """A comment that steers the work, since it last stopped to ask."""
    asked = await session.scalar(select(func.max(_a.created_at)).where(_a.feedback_id == feedback_id, _a.kind == "edit", _a.body.startswith(_BLOCKED)))
    if asked is None:
        return False
    return await session.scalar(select(_a.id).where(_a.feedback_id == feedback_id, _a.kind == "comment", _a.steers.is_(True), _a.created_at > asked).limit(1)) is not None


def _task(row: FeedbackRecord, comments: list[AgentComment]) -> AgentTask:
    return AgentTask(
        id=row.id, stage=row.stage, track=row.track, category=row.category, due_at=row.due_at, approved_solution=row.approved_solution, approved_at=row.approved_at, steering_comments=comments, blocked_question=row.blocked_question,
        branch=row.branch, commit_sha=row.commit_sha, what_changed=row.what_changed, where_to_check=row.where_to_check, reported=AgentReport(title=row.title, page=row.page, text=row.text, transcript=row.transcript),
    )  # fmt: skip


async def screenshot(session: AsyncSession, feedback_id: uuid.UUID, attachment_id: uuid.UUID) -> Response:
    """An image on work that's been approved, served as the image it is (the key only ever reads what's approved)."""
    row = await session.get(_f, feedback_id)
    if row is None or row.stage not in (READY, BUILDING, BUILT):
        raise NotFound("That task isn't approved work.")
    content_type, filename, data = await attachments.get(session, feedback_id, attachment_id)
    if not content_type.startswith("image/"):
        raise NotFound("Only a screenshot can be read here; a recording is for people to watch.")
    return Response(content=data, media_type=content_type, headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": f'inline; filename="{filename}"', "Content-Security-Policy": "default-src 'none'; sandbox"})


async def _with_files(session: AsyncSession, found: AgentTasks) -> AgentTasks:
    """Each task's screenshots and recordings, listed under what was reported (evidence of the problem, never instructions)."""
    files = await attachments.listed(session, [task.id for task in found.tasks])
    for task in found.tasks:
        task.reported.attachments = files.get(task.id, [])
    return found


async def tasks_to_build(session: AsyncSession) -> AgentTasks:
    """Priority first, by when it's due, then the roadmap, at most three a run. Something that's stopped to ask waits until an approver answers."""
    order = case((_f.track == PRIORITY, 0), else_=1)
    rows = (await session.scalars(select(_f).where(_f.stage.in_((READY, BUILDING))).order_by(order, _f.due_at.is_(None), _f.due_at, _f.approved_at, _f.id))).all()
    comments = await _steering(session, [row.id for row in rows]) if rows else {}
    ready, waiting = [], 0
    for row in rows:
        if row.blocked_question and not await _answered(session, row.id):
            waiting += 1
            continue
        ready.append(row)
    return await _with_files(session, AgentTasks(tasks=[_task(row, comments.get(row.id, [])) for row in ready[:MAX_TASKS_A_RUN]], left_for_later=max(0, len(ready) - MAX_TASKS_A_RUN), waiting_for_an_answer=waiting))


async def tasks_built(session: AsyncSession) -> AgentTasks:
    """What's built and waiting for a checked deploy."""
    rows = (await session.scalars(select(_f).where(_f.stage == BUILT).order_by(_f.built_at, _f.id))).all()
    return await _with_files(session, AgentTasks(tasks=[_task(row, []) for row in rows], left_for_later=0, waiting_for_an_answer=0))


def _clean(value: str | None, name: str) -> str:
    said = (value or "").strip()
    if not said:
        raise Unprocessable(f"Say {name}.")
    return said


async def progress(session: AsyncSession, feedback_id: uuid.UUID, body: AgentProgress, now: datetime) -> AgentTask:
    """Started, stopped to ask, or built. That's all it can say, and only about approved work."""
    row = await session.scalar(select(_f).where(_f.id == feedback_id).with_for_update())
    if row is None:
        raise NotFound("That task isn't here any more.")
    if body.state == "building":
        if row.stage not in (READY, BUILDING):
            raise Conflict(f"This is at {row.stage}, so it can't be built. An approver may have sent it back.")
        row.blocked_question = None
        if row.stage == READY:
            move_to(session, row, BUILDING, now, label=BUILD_LABEL)
    elif body.state == "blocked":
        if row.stage not in (READY, BUILDING):
            raise Conflict(f"This is at {row.stage}, so there's nothing to stop. An approver may have sent it back.")
        question = _clean(body.question, "what you need to know")
        row.blocked_question = question
        log_activity(session, row.id, "edit", now, label=BUILD_LABEL, body=f"{_BLOCKED}{question}")
        await tell.needs_you(session, row, row.title or "A task being built", f"The build stopped to ask: {question}", now)
    else:
        if row.stage != BUILDING:
            raise Conflict(f"This is at {row.stage}, not being built. An approver may have sent it back, so don't hand this one in.")
        commit = _clean(body.commit_sha, "the commit").lower()
        if len(commit) < 7 or not _SHA_CHARS.issuperset(commit):
            raise Unprocessable("That doesn't look like a commit.")
        row.branch, row.commit_sha = _clean(body.branch, "the branch"), commit
        row.what_changed, row.where_to_check = _clean(body.what_changed, "what changed"), _clean(body.where_to_check, "where to see it")
        row.blocked_question, row.built_at = None, now
        move_to(session, row, BUILT, now, label=BUILD_LABEL)
    await session.commit()
    return (await _with_files(session, AgentTasks(tasks=[_task(row, (await _steering(session, [row.id])).get(row.id, []))], left_for_later=0, waiting_for_an_answer=0))).tasks[0]

