"""The channel of each campaign touch, and the facts beside a touch that are kept somewhere else (Rakesh, 15 Nov 2026).

A run only says "linkedin": whether it was a connection request or a message is on its step (and on its draft when the step was deleted).
A LinkedIn step a rep does by hand stays a skipped run beside the campaign; it counts as sent once its task is ticked done.
Whether a call connected is on the call record, and whether a request was accepted is on the rep's link with the person.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.reports.calls import CONNECTED_OUTCOMES
from gtm.modules.sequences.vocabulary import KINDS, MANUAL_TASK

CONNECT, MESSAGE, LINKEDIN, CALL = "linkedin_connect", "linkedin_message", "linkedin", "call"
LABELS = {CONNECT: "LinkedIn connect", MESSAGE: "LinkedIn message", LINKEDIN: "LinkedIn, type not recorded"}
# The order the lines read in; anything new comes after, by name, and what has no channel comes last.
ORDER = ("email", CALL, CONNECT, MESSAGE, LINKEDIN, "whatsapp", "imessage", "video_pitch")
ACCEPTED = ("connected", "messaged", "replied")
# A call logged from a campaign's call step ends the step in the same save, so the two are minutes apart at most.
CALL_NEAR = dt.timedelta(hours=1)

_steps = table("sequence_steps", column("id", UUID), column("linkedin_category", String))
_drafts = table("outreach_draft", column("run_id", UUID), column("channel", String))
_tasks = table("tasks", column("id", UUID), column("status", String), column("completed_at"))
_activities = table("activities", column("contact_id", UUID), column("type", String), column("call_outcome", String), column("created_at"))
_links = table("contact_linkedin_link", column("contact_id", UUID), column("user_id", UUID), column("status", String))


def label(channel: str | None) -> str:
    if channel is None:
        return "Not recorded"
    return LABELS.get(channel) or KINDS.get(channel) or channel.replace("_", " ").capitalize()


def order(channel: str | None) -> tuple[int, int, str]:
    return (channel is None, ORDER.index(channel) if channel in ORDER else len(ORDER), label(channel))


async def of_runs(session: AsyncSession, runs: list[Any]) -> dict[uuid.UUID, str]:
    """Each run's channel. A new kind of step is its own channel with no change here."""
    linkedin = [run for run in runs if run.kind == LINKEDIN]
    step_ids = list({run.step_id for run in linkedin if run.step_id})
    steps = dict((await session.execute(select(_steps.c.id, _steps.c.linkedin_category).where(_steps.c.id.in_(step_ids)))).all()) if step_ids else {}
    orphans = [run.id for run in linkedin if run.step_id not in steps]
    drafts = dict((await session.execute(select(_drafts.c.run_id, _drafts.c.channel).where(_drafts.c.run_id.in_(orphans)))).all()) if orphans else {}
    found = {}
    for run in runs:
        if run.kind != LINKEDIN:
            found[run.id] = run.kind
        elif run.step_id in steps:
            found[run.id] = CONNECT if steps[run.step_id] == "connection" else MESSAGE
        else:
            found[run.id] = drafts[run.id] if drafts.get(run.id) in (CONNECT, MESSAGE) else LINKEDIN
    return found


async def done_by_hand(session: AsyncSession, runs: list[Any]) -> dict[uuid.UUID, dt.datetime]:
    """When each by-hand LinkedIn step was ticked done, by run. The ones still open aren't here."""
    tasks = {run.task_id: run.id for run in runs if run.outcome == MANUAL_TASK and run.task_id}
    if not tasks:
        return {}
    rows = (await session.execute(select(_tasks.c.id, _tasks.c.completed_at).where(_tasks.c.id.in_(list(tasks)), _tasks.c.status == "completed", _tasks.c.completed_at.is_not(None)))).all()
    return {tasks[task_id]: at for task_id, at in rows}


async def mark(session: AsyncSession, sends: list[Any]) -> None:
    """Sets ``connected`` on the calls whose person has a connected call record at that time, and ``accepted`` on the requests the rep's link says were accepted."""
    calls = [send for send in sends if send.dial and send.at and not send.connected]
    if calls:
        a = _activities
        rows = (await session.execute(
            select(a.c.contact_id, a.c.created_at).where(
                a.c.type == "call", func.lower(a.c.call_outcome).in_(CONNECTED_OUTCOMES), a.c.contact_id.in_(list({send.contact_id for send in calls})),
                a.c.created_at >= min(send.at for send in calls) - CALL_NEAR, a.c.created_at <= max(send.at for send in calls) + CALL_NEAR,
            )
        )).all()  # fmt: skip
        spoke: dict[uuid.UUID, list[dt.datetime]] = {}
        for contact_id, at in rows:
            spoke.setdefault(contact_id, []).append(at)
        for send in calls:
            send.connected = any(abs(at - send.at) <= CALL_NEAR for at in spoke.get(send.contact_id, []))
    asked = [send for send in sends if send.channel == CONNECT and send.rep_id]
    if asked:
        k = _links
        rows = (await session.execute(select(k.c.contact_id, k.c.user_id).where(k.c.contact_id.in_(list({send.contact_id for send in asked})), k.c.status.in_(ACCEPTED)))).all()
        accepted = {(contact_id, user_id) for contact_id, user_id in rows}
        for send in asked:
            send.accepted = (send.contact_id, send.rep_id) in accepted


def note(channel: str | None, sends: list[Any]) -> str | None:
    """The small line under a channel: how many calls connected, and of the requests how many were accepted and how many still wait."""
    if channel == CALL and sends:
        return f"{sum(send.connected for send in sends)} connected"
    if channel == CONNECT and sends:
        accepted = sum(send.accepted for send in sends)
        return f"{accepted} accepted · {len(sends) - accepted} pending"
    return None
