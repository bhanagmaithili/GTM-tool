"""Account timeline: activities on the account's prospects and deals, plus its meetings, newest first."""
from __future__ import annotations

import base64
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import Select, String, Text, column, false, func, or_, select, table, tuple_
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import aliased

from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import BadRequest
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.scope import in_team
from gtm.platform.types import UtcDatetime

router = APIRouter(prefix="/timeline", tags=["timeline"])

BODY_PREVIEW = 600

_activities = table(
    "activities",
    column("id", UUID), column("type", String), column("source", String), column("medium", String),
    column("content", Text), column("ai_summary", Text), column("created_at"), column("created_by_id", UUID),
    column("contact_id", UUID), column("deal_id", UUID), column("call_duration"), column("call_outcome", String),
    column("recording_url", Text), column("email_subject", String), column("email_from", String),
    column("metadata", JSONB),
)  # fmt: skip
_meetings = table(
    "meetings", column("id", UUID), column("title", String), column("company_id", UUID),
    column("scheduled_at"), column("created_at"), column("status", String), column("meeting_type", String),
    column("ai_summary", Text), column("owner_user_id", UUID), column("deal_id", UUID),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("first_name"), column("last_name"))
_deals = table("deals", column("id", UUID), column("company_id", UUID), column("name", String), column("deleted_at"))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_companies = table("companies", column("id", UUID), column("enrichment_cache", JSONB))


class RecordRef(BaseModel):
    id: uuid.UUID
    name: str


class TimelineEvent(BaseModel):
    id: str
    kind: str
    occurred_at: UtcDatetime
    title: str
    body: str | None
    actor: PersonRef | None
    prospect: RecordRef | None
    deal: RecordRef | None
    details: dict[str, Any]


class TimelinePage(BaseModel):
    items: list[TimelineEvent]
    next_cursor: str | None


def _encode(at: datetime, key: str) -> str:
    return base64.urlsafe_b64encode(f"{at.isoformat()}|{key}".encode()).decode()


def _decode(cursor: str) -> tuple[datetime, str]:
    try:
        at, key = base64.urlsafe_b64decode(cursor.encode()).decode().split("|", 1)
        return datetime.fromisoformat(at), key
    except (ValueError, UnicodeDecodeError):
        raise BadRequest("That timeline cursor isn't valid.") from None


def _preview(text_value: str | None) -> str | None:
    if not text_value:
        return None
    text_value = text_value.strip()
    return text_value if len(text_value) <= BODY_PREVIEW else text_value[:BODY_PREVIEW].rstrip() + "…"


def _activity_title(row: Any) -> str:
    kind = (row.type or "activity").replace("_", " ")
    if row.type == "email" and row.email_subject:
        return row.email_subject
    if row.type == "call" and row.call_outcome:
        return f"Call · {row.call_outcome.replace('_', ' ')}"
    return kind.capitalize()


def _activities_query(scope) -> Select:
    a, user = _activities, aliased(UserRecord)
    return (
        select(
            a,
            user.id.label("actor_id"),
            user.name.label("actor_name"),
            _contacts.c.first_name,
            _contacts.c.last_name,
            _deals.c.name.label("deal_name"),
        )
        .outerjoin(user, user.id == a.c.created_by_id)
        .outerjoin(_contacts, _contacts.c.id == a.c.contact_id)
        .outerjoin(_deals, _deals.c.id == a.c.deal_id)
        .where(scope)
    )


def _account_log(cache: Any) -> list[tuple[datetime, str, TimelineEvent]]:
    """The account's own log (notes, imports, owner changes), kept on the account by the classic app."""
    entries = cache.get("activity_log") if isinstance(cache, dict) else None
    events = []
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        try:
            at = datetime.fromisoformat(str(entry["at"])).replace(tzinfo=None)
        except (KeyError, TypeError, ValueError):
            continue
        note = entry.get("action") == "note"
        actor = entry.get("actor_name")
        events.append((at, f"log-{index:03d}", TimelineEvent(
            id=f"log:{index}:{at.isoformat()}",
            kind="note" if note else "account_log",
            occurred_at=at,
            title=f"Note by {actor}" if note and actor else "Note" if note else _preview(entry.get("message")) or "Account updated",
            body=_preview(entry.get("message")) if note else None,
            actor=None,
            prospect=None,
            deal=None,
            details={"by": actor} if actor else {},
        )))  # fmt: skip
    return events


async def _page(session, acts: Select, meets: Select | None, cursor: str | None, limit: int, extra=()) -> TimelinePage:
    """Merge activities (and meetings, and any extra events) newest first, cursor-paged on (time, id)."""
    before = _decode(cursor) if cursor else None
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    if before:
        at, key = before
        acts = acts.where(tuple_(_activities.c.created_at, func.cast(_activities.c.id, String)) < (at, key))
        if meets is not None:
            meets = meets.where(tuple_(meetings_at, func.cast(_meetings.c.id, String)) < (at, key))
    acts = acts.order_by(_activities.c.created_at.desc(), _activities.c.id.desc()).limit(limit + 1)

    events: list[tuple[datetime, str, TimelineEvent]] = []
    for row in (await session.execute(acts)).all():
        prospect_name = " ".join(p for p in (row.first_name, row.last_name) if p)
        events.append((row.created_at, str(row.id), TimelineEvent(
            id=f"activity:{row.id}",
            kind=row.type or "activity",
            occurred_at=row.created_at,
            title=_activity_title(row),
            body=_preview(row.ai_summary or row.content),
            actor=PersonRef(id=row.actor_id, name=row.actor_name) if row.actor_id else None,
            prospect=RecordRef(id=row.contact_id, name=prospect_name) if row.contact_id and prospect_name else None,
            deal=RecordRef(id=row.deal_id, name=row.deal_name) if row.deal_id and row.deal_name else None,
            details={k: v for k, v in {
                "source": row.source, "medium": row.medium, "call_duration": row.call_duration,
                "call_outcome": row.call_outcome, "recording_url": row.recording_url, "email_from": row.email_from,
            }.items() if v is not None},
        )))  # fmt: skip
    if meets is not None:
        meets = meets.order_by(meetings_at.desc(), _meetings.c.id.desc()).limit(limit + 1)
        for row in (await session.execute(meets)).all():
            events.append((row.at, str(row.id), TimelineEvent(
                id=f"meeting:{row.id}",
                kind="meeting",
                occurred_at=row.at,
                title=row.title or "Meeting",
                body=_preview(row.ai_summary),
                actor=None,
                prospect=None,
                deal=None,
                details={k: v for k, v in {"status": row.status, "meeting_type": row.meeting_type}.items() if v},
            )))  # fmt: skip

    events.extend(item for item in extra if not before or (item[0], item[1]) < before)
    events.sort(key=lambda item: (item[0], item[1]), reverse=True)
    page, more = events[:limit], len(events) > limit
    next_cursor = _encode(page[-1][0], page[-1][1]) if more and page else None
    return TimelinePage(items=[event for _, _, event in page], next_cursor=next_cursor)


@router.get("/accounts/{account_id}", response_model=TimelinePage)
async def get_account_timeline(
    account_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    cursor: str | None = None,
    limit: int = Query(30, ge=1, le=100),
) -> TimelinePage:
    """Everything on the account: its prospects' and deals' activities, its meetings, and its own notes and log.
    Outside the team (the agency), the deals' activities are left out."""
    contact_ids = select(_contacts.c.id).where(_contacts.c.company_id == account_id)
    deal_ids = select(_deals.c.id).where(_deals.c.company_id == account_id, _deals.c.deleted_at.is_(None))
    on_deals = _activities.c.deal_id.in_(deal_ids) if in_team(actor) else false()
    acts = _activities_query(or_(_activities.c.contact_id.in_(contact_ids), on_deals))
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    meets = select(_meetings, meetings_at.label("at")).where(_meetings.c.company_id == account_id)
    cache = await session.scalar(select(_companies.c.enrichment_cache).where(_companies.c.id == account_id))
    return await _page(session, acts, meets, cursor, limit, _account_log(cache))


@router.get("/prospects/{prospect_id}", response_model=TimelinePage)
async def get_prospect_timeline(
    prospect_id: uuid.UUID,
    session: DbSession,
    _actor: CurrentActor,
    cursor: str | None = None,
    limit: int = Query(30, ge=1, le=100),
) -> TimelinePage:
    """The prospect's calls, emails, LinkedIn touches, notes and status changes."""
    return await _page(session, _activities_query(_activities.c.contact_id == prospect_id), None, cursor, limit)


@router.get("/deals/{deal_id}", response_model=TimelinePage)
async def get_deal_timeline(
    deal_id: uuid.UUID,
    session: DbSession,
    _actor: CurrentActor,
    cursor: str | None = None,
    limit: int = Query(30, ge=1, le=100),
) -> TimelinePage:
    """The deal's emails, notes and stage moves, its stakeholders' calls and touches, and its meetings."""
    stakeholders = select(_deal_contacts.c.contact_id).where(_deal_contacts.c.deal_id == deal_id)
    acts = _activities_query(or_(_activities.c.deal_id == deal_id, _activities.c.contact_id.in_(stakeholders)))
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    meets = select(_meetings, meetings_at.label("at")).where(_meetings.c.deal_id == deal_id)
    return await _page(session, acts, meets, cursor, limit)
