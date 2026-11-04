"""One entry per call the CRM started through Aircall (spec 54.3, 54.4).

When Aircall dials for a rep, the CRM keeps a dial row. Aircall's reports of that call (started, ended, the recording, its AI
summary) then land on one activity rather than one each: the rep's own call log when they've saved it, else one row that
the rep's log later takes over. The recording link and Aircall's summary stay on it (Rakesh, 4 Nov).
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import JSON, Integer, String, Text, column, delete, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.calling.models import CallingDialRecord, CallingRepRecord
from gtm.modules.calling.vocabulary import AIRCALL, DIAL_MATCH_MINUTES
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord

_d = CallingDialRecord
_activities = table(
    "activities",
    column("id", UUID), column("source", String), column("created_by_id", UUID), column("metadata", JSON), column("call_id", String), column("call_duration", Integer),
    column("recording_url", Text), column("ai_summary", Text), column("aircall_user_name", String), column("external_source", String), column("external_source_id", String),
)  # fmt: skip
# What Aircall knows about a call, which the rep's own log takes over.
CARRIED = ("call_id", "call_duration", "recording_url", "aircall_user_name")


def digits_of(phone: str | None) -> str:
    """The last ten digits, so +1 (512) 555-0100 and 5125550100 are the same number."""
    return re.sub(r"\D", "", phone or "")[-10:]


async def start(session: AsyncSession, *, user_id: uuid.UUID, contact_id: uuid.UUID, phone: str, aircall_user_id: int | None, now: datetime) -> uuid.UUID:
    dial = CallingDialRecord(id=uuid.uuid4(), user_id=user_id, contact_id=contact_id, digits=digits_of(phone), aircall_user_id=aircall_user_id, started_at=now)
    session.add(dial)
    await session.flush()
    return dial.id


async def for_webhook(session: AsyncSession, *, call_id: str | None, agent_email: str | None, aircall_user_id: int | None, phone: str | None, now: datetime) -> CallingDialRecord | None:
    """The dial an Aircall report is about: by its call id once known, else the rep's latest dial to that number in the last half hour."""
    if call_id:
        found = await session.scalar(select(_d).where(_d.aircall_call_id == call_id).limit(1))
        if found is not None:
            return found
    digits = digits_of(phone)
    if not digits:
        return None
    reps = select(CallingRepRecord.user_id).where(or_(CallingRepRecord.aircall_user_id == aircall_user_id, func.lower(CallingRepRecord.aircall_user_email) == (agent_email or "").lower()))
    by_login = select(UserRecord.id).where(func.lower(UserRecord.email) == (agent_email or "").lower())
    found = await session.scalar(
        select(_d).where(_d.digits == digits, _d.aircall_call_id.is_(None), _d.started_at >= now - timedelta(minutes=DIAL_MATCH_MINUTES), or_(_d.user_id.in_(reps), _d.user_id.in_(by_login)))
        .order_by(_d.started_at.desc()).limit(1)
    )  # fmt: skip
    if found is not None and call_id:
        found.aircall_call_id = call_id
    return found


async def link_call(session: AsyncSession, user_id: uuid.UUID, dial_id: uuid.UUID, call_id: str) -> None:
    """The docked phone reports Aircall's id for the call it started. A dial already joined to a call keeps that one."""
    dial = await session.get(_d, dial_id)
    if dial is None or dial.user_id != user_id:
        raise NotFound("That call isn't one of yours.")
    if dial.aircall_call_id is None:
        dial.aircall_call_id = call_id
    await session.commit()


def rep_logged(activity: Any) -> bool:
    """The rep's own call log, whose words and outcome Aircall's reports never overwrite."""
    meta = activity.event_metadata if isinstance(getattr(activity, "event_metadata", None), dict) else {}
    return activity.source != "aircall" and meta.get("call_tool") == AIRCALL


async def logged(session: AsyncSession, user_id: uuid.UUID, dial_id: uuid.UUID, activity_id: uuid.UUID) -> None:
    """The rep saved the call's outcome. If Aircall's report came first, its row folds into the rep's log and goes."""
    dial = await session.get(_d, dial_id)
    if dial is None or dial.user_id != user_id:
        raise NotFound("That call isn't one of yours.")
    mine = (await session.execute(select(_activities).where(_activities.c.id == activity_id))).first()
    if mine is None or mine.created_by_id != user_id:
        raise NotFound("That call log isn't one of yours.")
    meta: dict[str, Any] = {**(mine.metadata or {}), "call_tool": AIRCALL, "dial_id": str(dial.id)}
    values: dict[str, Any] = {}
    if dial.activity_id and dial.activity_id != activity_id:
        theirs = (await session.execute(select(_activities).where(_activities.c.id == dial.activity_id))).first()
        if theirs is not None:
            values = {name: getattr(theirs, name) for name in CARRIED if getattr(theirs, name) is not None}
            if theirs.ai_summary and not mine.ai_summary:
                values["ai_summary"] = theirs.ai_summary
            meta["aircall"] = theirs.metadata
            values.update(external_source=theirs.external_source, external_source_id=theirs.external_source_id)
            await session.execute(delete(_activities).where(_activities.c.id == theirs.id))
    await session.execute(update(_activities).where(_activities.c.id == activity_id).values(metadata=meta, **values))
    dial.activity_id = activity_id
    await session.commit()
