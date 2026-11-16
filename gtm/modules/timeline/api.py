"""Account timeline: activities on the account's prospects and deals, plus its meetings, newest first.

A call tl;dv recorded shows once: as its meeting (the calendar's, when the calendar has it too), not also as tl;dv's
"meeting" and "transcript" activities or its own second meeting row.
"""
from __future__ import annotations

import base64
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import Boolean, Select, String, Text, column, false, func, or_, select, table, tuple_
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import aliased

from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import recordings
from gtm.modules.meetings import repo as meetings_repo
from gtm.modules.meetings.records import prospect_scope
from gtm.modules.outreach.vocabulary import REPLY_CATEGORIES
from gtm.platform import account_check
from gtm.platform.account_check import Account
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import BadRequest
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime
from gtm.platform import workspace

router = APIRouter(prefix="/timeline", tags=["timeline"])

BODY_PREVIEW = 600
# An email reads in full on the timeline (the page folds a long one), up to this much.

Kind = Literal["email", "call", "linkedin", "meeting", "comment", "change"]
KindFilter = Annotated[list[Kind], Query(description="Only these kinds of event; all when none is given.")]
# Which activity types each kind covers; meetings are their own rows.
_KIND_TYPES: dict[str, tuple[str, ...]] = {
    "email": ("email",),
    "call": ("call",),
    "comment": ("comment", "note"),
    "change": ("stage_change", "field_change", "deal_created", "demo_rescheduled", "contact_linked", "sequence_override"),
    "meeting": ("meeting",),
}

_activities = table(
    "activities",
    column("id", UUID), column("type", String), column("source", String), column("medium", String),
    column("content", Text), column("ai_summary", Text), column("created_at"), column("created_by_id", UUID),
    column("contact_id", UUID), column("deal_id", UUID), column("call_duration"), column("call_outcome", String),
    column("recording_url", Text), column("email_subject", String), column("email_from", String),
    column("email_to", Text), column("email_cc", Text), column("email_bcc", Text),
    column("metadata", JSONB), column("external_source_id", String), column("aircall_user_name", String),
)  # fmt: skip
_meetings = table(
    "meetings", column("id", UUID), column("title", String), column("company_id", UUID),
    column("scheduled_at"), column("created_at"), column("status", String), column("meeting_type", String),
    column("ai_summary", Text), column("owner_user_id", UUID), column("synced_by_user_id", UUID), column("deal_id", UUID), column("attendees", JSONB),
    column("external_source", String), column("is_internal"), column("manually_linked", Boolean), column("workspace", String), column("event_id", UUID),
)  # fmt: skip
_events = table("events", column("id", UUID), column("name", String))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("first_name"), column("last_name"), column("email"))
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID), column("name", String), column("deleted_at"))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_companies = table("companies", column("id", UUID), column("enrichment_cache", JSONB))
_signals = table("intent_signal", column("id", UUID), column("company_id", UUID), column("source", String), column("type", String), column("detail", Text), column("strength", String), column("source_url", Text), column("captured_at"), column("extra", JSONB))
_SIGNAL_TITLES = {
    "ad_engagement": "Engaged with an ad", "high_intent_page_visit": "Visited the site", "lead_form_filled": "Filled in a form", "event_attended": "Attended an event",
    "newsletter_reply": "Replied to a newsletter", "post_reply": "Replied to a post",
}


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
    account: RecordRef | None = None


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


def _preview(text_value: str | None, limit: int = BODY_PREVIEW) -> str | None:
    if not text_value:
        return None
    text_value = text_value.strip()
    return text_value if len(text_value) <= limit else text_value[:limit].rstrip() + "…"


def _only(acts: Select, kinds: list[Kind]) -> Select:
    """The activities of the kinds asked for."""
    if not kinds:
        return acts
    clauses = [_activities.c.type.in_(_KIND_TYPES[kind]) for kind in kinds if kind in _KIND_TYPES]
    if "linkedin" in kinds:
        clauses.append(_activities.c.type.like("linkedin%"))
    return acts.where(or_(*clauses) if clauses else false())


def _account_ref(row: Any) -> RecordRef | None:
    """The row's account, when its query named it (the rep feed does; a record's own timeline doesn't need to)."""
    account_id, name = getattr(row, "account_id", None), getattr(row, "account_name", None)
    return RecordRef(id=account_id, name=name) if account_id and name else None


def _activity_title(row: Any) -> str:
    kind = (row.type or "activity").replace("_", " ")
    if row.type == "email" and row.email_subject:
        return row.email_subject
    if row.type == "call" and row.call_outcome:
        return f"Call · {row.call_outcome.replace('_', ' ')}"
    if row.type == "sequence_override":
        return "Added to a sequence past a blocker"
    return kind.capitalize()


AUTOMATIC_MAIL = ("gmail_sync", "personal_email_sync")  # mail a sync filed, which can be filed on the wrong deal


def _keeps(account: Account):
    """Whether a row on a deal's timeline is the deal's account's: its contact is one of its people, and mail nobody linked to a
    person has an address that is. Rows that aren't a sync's to get wrong (a rep's call, a note) pass."""

    def keep(row: Any) -> bool:
        if row.contact_id is not None:
            return account.person_belongs(row.contact_email, row.contact_company, row.contact_id)
        if row.type == "email" and (row.source or "").lower() in AUTOMATIC_MAIL:
            return account.mail_belongs(None, row.email_from, row.email_to, row.email_cc)
        return True

    return keep


def _activities_query(scope) -> Select:
    a, user = _activities, aliased(UserRecord)
    return (
        select(
            a,
            user.id.label("actor_id"),
            user.name.label("actor_name"),
            _contacts.c.first_name,
            _contacts.c.last_name,
            _contacts.c.email.label("contact_email"),
            _contacts.c.company_id.label("contact_company"),
            _deals.c.name.label("deal_name"),
        )
        .outerjoin(user, user.id == a.c.created_by_id)
        .outerjoin(_contacts, _contacts.c.id == a.c.contact_id)
        .outerjoin(_deals, _deals.c.id == a.c.deal_id)
        # tl;dv's own activities repeat the call its meeting row shows.
        .where(scope, or_(a.c.external_source_id.is_(None), ~a.c.external_source_id.like("tldv:%")))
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


async def _marketing_signals(session: Any, account_id: uuid.UUID) -> list[tuple[datetime, str, TimelineEvent]]:
    """Marketing signals tied to the account (an ad engagement, a site visit, a form fill...), newest 50. They exist only while the marketing-signals switch has been on."""
    rows = (await session.execute(select(_signals).where(_signals.c.company_id == account_id, _signals.c.source == "marketing").order_by(_signals.c.captured_at.desc()).limit(50))).all()
    events = []
    for row in rows:
        at = row.captured_at.replace(tzinfo=None) if row.captured_at else None
        if at is None:
            continue
        info = (row.extra or {}).get("marketing") or {}
        events.append((at, f"sig-{row.id}", TimelineEvent(
            id=f"signal:{row.id}", kind="marketing_signal", occurred_at=at, title=_SIGNAL_TITLES.get(row.type, "Marketing signal"), body=_preview(row.detail), actor=None, prospect=None, deal=None,
            details={key: value for key, value in {"source": info.get("source"), "campaign": info.get("campaign"), "asset": info.get("asset"), "strength": row.strength, "url": row.source_url}.items() if value},
        )))  # fmt: skip
    return events


async def _page(session, acts: Select | list[Select], meets: Select | None, cursor: str | None, limit: int, extra=(), kinds: list[Kind] | None = None,
                account: Account | None = None, *, viewer: uuid.UUID | None = None) -> TimelinePage:  # fmt: skip
    """Merge activities (and meetings, and any extra events) newest first, cursor-paged on (time, id). Only the emails and
    meetings the ``viewer`` is on are in it (gtm.modules.mailboxes.privacy). Several activity queries are each read a page at
    a time and merged, so none of them sorts more than a page."""
    seen_by = await privacy.viewer(session, viewer)
    branches = [branch.where(privacy.emails_seen(_activities, seen_by)) for branch in (acts if isinstance(acts, list) else [acts])]
    meets = meets.where(privacy.meetings_seen(_meetings, seen_by)) if meets is not None else None
    before = _decode(cursor) if cursor else None
    if kinds:
        branches = [_only(branch, kinds) for branch in branches]
        meets = meets if "meeting" in kinds else None
        wanted = {"note": "comment", "account_log": "change"}
        extra = [item for item in extra if wanted.get(item[2].kind) in kinds]
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    if before:
        at, key = before
        branches = [branch.where(tuple_(_activities.c.created_at, func.cast(_activities.c.id, String)) < (at, key)) for branch in branches]
        if meets is not None:
            meets = meets.where(tuple_(meetings_at, func.cast(_meetings.c.id, String)) < (at, key))
    branches = [branch.order_by(_activities.c.created_at.desc(), _activities.c.id.desc()) for branch in branches]
    if account is not None:
        activity_rows = await account_check.first_kept(session, branches[0], limit + 1, _keeps(account))
    else:
        activity_rows = [row for branch in branches for row in (await session.execute(branch.limit(limit + 1))).all()]
        activity_rows = sorted({row.id: row for row in activity_rows}.values(), key=lambda row: (row.created_at, str(row.id)), reverse=True)[: limit + 1]

    events: list[tuple[datetime, str, TimelineEvent]] = []
    for row in activity_rows:
        prospect_name = " ".join(p for p in (row.first_name, row.last_name) if p)
        events.append((row.created_at, str(row.id), TimelineEvent(
            id=f"activity:{row.id}",
            kind=row.type or "activity",
            occurred_at=row.created_at,
            title=_activity_title(row),
            body=row.content.strip() if row.type == "email" and row.content else _preview(row.ai_summary or row.content),
            actor=PersonRef(id=row.actor_id, name=row.actor_name) if row.actor_id else None,
            prospect=RecordRef(id=row.contact_id, name=prospect_name) if row.contact_id and prospect_name else None,
            deal=RecordRef(id=row.deal_id, name=row.deal_name) if row.deal_id and row.deal_name else None,
            details={k: v for k, v in {
                "source": row.source, "medium": row.medium, "call_duration": row.call_duration,
                "call_outcome": row.call_outcome, "recording_url": row.recording_url, "email_from": row.email_from,
                "email_to": row.email_to or None, "email_cc": row.email_cc or None,
                "reply_category": REPLY_CATEGORIES.get((row.metadata or {}).get("reply_category")) if isinstance(row.metadata, dict) else None,
            }.items() if v is not None},
            account=_account_ref(row),
        )))  # fmt: skip
    if meets is not None:
        meets = meets.where(_meetings.c.is_internal.is_not(True)).order_by(meetings_at.desc(), _meetings.c.id.desc()).limit(limit + 1)
        internal = await meetings_repo.internal_domains(session)
        # Board meetings and events (three or more outside companies) stay off records, as on the Meetings tab.
        rows = [row for row in (await session.execute(meets)).all() if recordings.outside_companies(row, internal) < 3
                and (account is None or account.meeting_belongs(row.attendees, row.manually_linked))]  # fmt: skip
        twins = recordings.pair(rows, internal)
        # A meeting made at an event says which one (the booth schedule's meetings), so the account's timeline shows where it came from.
        event_ids = {row.event_id for row in rows if row.event_id}
        event_names = dict((await session.execute(select(_events.c.id, _events.c.name).where(_events.c.id.in_(event_ids)))).tuples().all()) if event_ids else {}
        by_id = {row.id: row for row in rows}
        for row in rows:
            if recordings.is_recording(row) and row.id in twins:
                continue  # shown as the calendar meeting it recorded
            recorded = by_id[twins[row.id]] if row.id in twins else None
            summary = recorded.ai_summary if recorded is not None and (recorded.ai_summary or "").strip() != (recorded.title or "").strip() else None
            events.append((row.at, str(row.id), TimelineEvent(
                id=f"meeting:{row.id}",
                kind="meeting",
                occurred_at=row.at,
                title=row.title or "Meeting",
                body=_preview(summary or row.ai_summary),
                actor=None,
                prospect=None,
                deal=None,
                details={k: v for k, v in {"status": row.status, "meeting_type": row.meeting_type,
                                            "recorded": recorded is not None or recordings.is_recording(row) or None,
                                            "event_id": str(row.event_id) if row.event_id else None, "event_name": event_names.get(row.event_id)}.items() if v},
                account=_account_ref(row),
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
    kind: KindFilter = [],
) -> TimelinePage:
    """Everything on the account: its prospects' and deals' activities, its meetings, and its own notes and log."""
    contact_ids = select(_contacts.c.id).where(_contacts.c.company_id == account_id)
    deal_ids = select(_deals.c.id).where(_deals.c.company_id == account_id, _deals.c.deleted_at.is_(None))
    acts = _activities_query(or_(_activities.c.contact_id.in_(contact_ids), _activities.c.deal_id.in_(deal_ids)))
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    meets = select(_meetings, meetings_at.label("at")).where(_meetings.c.company_id == account_id)
    cache = await session.scalar(select(_companies.c.enrichment_cache).where(_companies.c.id == account_id))
    return await _page(session, acts, meets, cursor, limit, _account_log(cache) + await _marketing_signals(session, account_id), kinds=kind, viewer=actor.user_id)


@router.get("/prospects/{prospect_id}", response_model=TimelinePage)
async def get_prospect_timeline(
    prospect_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    cursor: str | None = None,
    limit: int = Query(30, ge=1, le=100),
    kind: KindFilter = [],
) -> TimelinePage:
    """The prospect's calls, emails, LinkedIn touches, notes and status changes, and the meetings they were invited to."""
    email = await session.scalar(select(_contacts.c.email).where(_contacts.c.id == prospect_id))
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    meets = select(_meetings, meetings_at.label("at")).where(prospect_scope(prospect_id, email, _meetings))
    return await _page(session, _activities_query(_activities.c.contact_id == prospect_id), meets, cursor, limit, kinds=kind, viewer=actor.user_id)


@router.get("/deals/{deal_id}", response_model=TimelinePage)
async def get_deal_timeline(
    deal_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    cursor: str | None = None,
    limit: int = Query(30, ge=1, le=100),
    kind: KindFilter = [],
) -> TimelinePage:
    """The deal's emails, notes and stage moves, its stakeholders' calls and touches, and its meetings."""
    stakeholders = select(_deal_contacts.c.contact_id).where(_deal_contacts.c.deal_id == deal_id)
    acts = _activities_query(or_(_activities.c.deal_id == deal_id, _activities.c.contact_id.in_(stakeholders)))
    meetings_at = func.coalesce(_meetings.c.scheduled_at, _meetings.c.created_at)
    meets = select(_meetings, meetings_at.label("at")).where(_meetings.c.deal_id == deal_id)
    account = (await account_check.load(session, [deal_id]))[deal_id]
    return await _page(session, acts, meets, cursor, limit, kinds=kind, account=account, viewer=actor.user_id)
