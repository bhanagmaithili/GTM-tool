"""Reads over logged calls (``activities`` of type call) and browser recordings (``call_recordings``)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Float, Integer, String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.calls.schemas import CallEntry, CallLog, CallRef, CallStats, Recording
from gtm.modules.reports.calls import CONNECTED_OUTCOMES
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform import workspace

_activities = table(
    "activities",
    column("id", UUID), column("type", String), column("source", String), column("content", Text),
    column("ai_summary", Text), column("created_at"), column("created_by_id", UUID), column("contact_id", UUID),
    column("deal_id", UUID), column("call_duration", Integer), column("call_outcome", String),
    column("recording_url", Text), column("aircall_user_name", String), column("metadata", JSONB),
)  # fmt: skip
_recordings = table(
    "call_recordings",
    column("id", UUID), column("contact_id", UUID), column("deal_id", UUID), column("created_by_id", UUID),
    column("status", String), column("audio_duration_seconds", Integer), column("transcript", Text),
    column("ai_disposition", String), column("ai_confidence", Float), column("ai_summary", Text),
    column("failure_reason", Text), column("created_at"), column("deleted_at"),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String))
_deals = workspace.table("deals", column("id", UUID), column("name", String))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))

CALL_LIMIT = 100


def _scope(prospect_id: uuid.UUID | None, deal_id: uuid.UUID | None):
    """A prospect's calls; or a deal's calls, including those logged on its stakeholders."""
    if prospect_id is not None:
        return _activities.c.contact_id == prospect_id, _recordings.c.contact_id == prospect_id
    stakeholders = select(_deal_contacts.c.contact_id).where(_deal_contacts.c.deal_id == deal_id)
    return (
        or_(_activities.c.deal_id == deal_id, _activities.c.contact_id.in_(stakeholders)),
        _recordings.c.deal_id == deal_id,
    )


def _recording_from(row: Any, me: uuid.UUID, is_admin: bool) -> Recording:
    return Recording(
        id=row.id, status=row.status or "uploaded", created_at=row.created_at,
        created_by=PersonRef(id=row.creator_id, name=row.creator_name) if row.creator_id else None,
        prospect_id=row.contact_id, deal_id=row.deal_id, duration_seconds=row.audio_duration_seconds,
        transcript=row.transcript, ai_disposition=row.ai_disposition, ai_confidence=row.ai_confidence,
        ai_summary=row.ai_summary, failure_reason=row.failure_reason, mine=is_admin or row.created_by_id == me,
    )  # fmt: skip


def _recordings_query():
    creator = aliased(UserRecord)
    return (
        select(_recordings, creator.id.label("creator_id"), creator.name.label("creator_name"))
        .outerjoin(creator, creator.id == _recordings.c.created_by_id)
        .where(_recordings.c.deleted_at.is_(None))
    )


async def get_recording(session: AsyncSession, recording_id: uuid.UUID, me: uuid.UUID, is_admin: bool) -> Recording:
    row = (await session.execute(_recordings_query().where(_recordings.c.id == recording_id))).first()
    if row is None:
        raise NotFound("That recording doesn't exist, or it was deleted.")
    return _recording_from(row, me, is_admin)


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _recording_id(metadata: Any) -> uuid.UUID | None:
    raw = metadata.get("recording_id") if isinstance(metadata, dict) else None
    try:
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


async def call_log(
    session: AsyncSession,
    *,
    prospect_id: uuid.UUID | None,
    deal_id: uuid.UUID | None,
    me: uuid.UUID,
    is_admin: bool,
    limit: int,
) -> CallLog:
    calls_scope, recordings_scope = _scope(prospect_id, deal_id)
    actor = aliased(UserRecord)
    is_call = _activities.c.type == "call"
    rows = (
        await session.execute(
            select(_activities, actor.id.label("actor_id"), actor.name.label("actor_name"),
                   _contacts.c.first_name, _contacts.c.last_name, _deals.c.name.label("deal_name"))
            .outerjoin(actor, actor.id == _activities.c.created_by_id)
            .outerjoin(_contacts, _contacts.c.id == _activities.c.contact_id)
            .outerjoin(_deals, _deals.c.id == _activities.c.deal_id)
            .where(is_call, calls_scope)
            .order_by(_activities.c.created_at.desc(), _activities.c.id.desc())
            .limit(min(limit, CALL_LIMIT))
        )  # fmt: skip
    ).all()
    stats = (
        await session.execute(
            # Connected as the call reports count it: a callback means they picked up and asked for one.
            select(func.count(), func.count().filter(func.lower(_activities.c.call_outcome).in_(CONNECTED_OUTCOMES)), func.max(_activities.c.created_at))
            .where(is_call, calls_scope)
        )
    ).one()

    recordings = {
        row.id: _recording_from(row, me, is_admin)
        for row in (
            await session.execute(_recordings_query().where(recordings_scope).order_by(_recordings.c.created_at.desc()).limit(50))
        ).all()
    }
    linked_ids = {rid for row in rows if (rid := _recording_id(row.metadata))}
    missing = linked_ids - recordings.keys()
    if missing:
        # A deal's call can point at a recording filed under the prospect.
        for row in (await session.execute(_recordings_query().where(_recordings.c.id.in_(missing)))).all():
            recordings[row.id] = _recording_from(row, me, is_admin)

    items = []
    for row in rows:
        meta = row.metadata if isinstance(row.metadata, dict) else {}
        prospect_name = " ".join(part for part in (row.first_name, row.last_name) if part)
        rid = _recording_id(meta)
        items.append(CallEntry(
            id=row.id, at=row.created_at,
            actor=PersonRef(id=row.actor_id, name=row.actor_name) if row.actor_id else None,
            actor_name=row.aircall_user_name or None,
            prospect=CallRef(id=row.contact_id, name=prospect_name or "Unnamed prospect") if row.contact_id else None,
            deal=CallRef(id=row.deal_id, name=row.deal_name) if row.deal_id and row.deal_name else None,
            outcome=row.call_outcome or meta.get("call_status"), disposition=meta.get("call_disposition"),
            notes=row.content, summary=row.ai_summary, follow_up_at=_parse_time(meta.get("followup_at")),
            duration_seconds=row.call_duration, source=row.source, recording_url=row.recording_url,
            recording=recordings.get(rid) if rid else None,
        ))  # fmt: skip
    unlinked = [recording for rid, recording in recordings.items() if rid not in linked_ids][:10]
    return CallLog(items=items, unlinked_recordings=unlinked, stats=CallStats(total=stats[0], connected=stats[1], last_at=stats[2]))

