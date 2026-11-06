"""Reading and working someone's inbox. Alerts are the legacy app's notification rows; done is ``dismissed_at``.

Needs action lists the kinds that ask something of the person, urgent first; Updates lists the rest. A snoozed item
stays out of both until its time, then comes back unread. Every item links to the record it's about.

A Needs action item expires two weeks after it came in (or after its snooze ended): a reminder nobody acted on in two
weeks is stale, and the record it points at shows what's current. Expired items are only counted. My day lists the open
ones too, apart from the kinds it already shows from the records themselves.

A "replied" alert about a thread someone wasn't on doesn't show to them, whenever it was raised (gtm.modules.mailboxes.privacy).
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, String, Text, and_, case, column, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import BELL_BRIEF
from gtm.modules.inbox.kinds import kind_of, kinds_in
from gtm.modules.inbox.schemas import InboxBox, InboxCounts, InboxItem, InboxPage, InboxRecord
from gtm.modules.mailboxes import privacy
from gtm.platform import workspace

NOTIFICATIONS = table(
    "notifications", column("id", UUID), column("user_id", UUID), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("read_at", DateTime), column("dismissed_at", DateTime), column("accepted_at", DateTime),
    column("snoozed_until", DateTime(timezone=True)), column("created_at", DateTime), column("updated_at", DateTime), column("workspace", String),
    column("dedup_key", String),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("name", String))
_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String))
_companies = table("companies", column("id", UUID), column("name", String))
_meetings = table("meetings", column("id", UUID), column("title", String))
SUGGEST_DEAL = "meeting_booked_suggest_deal"
RECORD_KEYS = (("deal_id", "deal", "/deals/"), ("contact_id", "prospect", "/prospects/"), ("company_id", "account", "/accounts/"),
               ("meeting_id", "meeting", "/meetings/"))  # fmt: skip
LIMIT = 100
EXPIRE_AFTER = timedelta(days=14)


def naive_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _awake(n):
    return or_(n.c.snoozed_until.is_(None), n.c.snoozed_until <= datetime.now(UTC))


def _open(n):
    return and_(n.c.dismissed_at.is_(None), n.c.accepted_at.is_(None))


def _fresh(n):
    """Not yet expired: in the last two weeks, or woken from a snooze in them."""
    # Spelled out with IS NOT NULL so the negation (expired) is true, not NULL, for an item never snoozed.
    return or_(n.c.created_at >= naive_now() - EXPIRE_AFTER, and_(n.c.snoozed_until.is_not(None), n.c.snoozed_until >= datetime.now(UTC) - EXPIRE_AFTER))


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def _record_of(payload: Any) -> tuple[str, uuid.UUID, str] | None:
    data = payload if isinstance(payload, dict) else {}
    for key, kind, path in RECORD_KEYS:
        if record_id := _uuid(data.get(key)):
            return kind, record_id, path
    return None


async def _names(session: AsyncSession, refs: list[tuple[str, uuid.UUID, str]]) -> dict[uuid.UUID, str]:
    wanted: dict[str, set[uuid.UUID]] = {}
    for kind, record_id, _ in refs:
        wanted.setdefault(kind, set()).add(record_id)
    names: dict[uuid.UUID, str] = {}
    if ids := wanted.get("deal"):
        names.update({i: n for i, n in (await session.execute(select(_deals.c.id, _deals.c.name).where(_deals.c.id.in_(ids))))})
    if ids := wanted.get("prospect"):
        rows = await session.execute(select(_contacts.c.id, _contacts.c.first_name, _contacts.c.last_name).where(_contacts.c.id.in_(ids)))
        names.update({i: f"{f or ''} {lname or ''}".strip() for i, f, lname in rows})
    if ids := wanted.get("account"):
        names.update({i: n for i, n in (await session.execute(select(_companies.c.id, _companies.c.name).where(_companies.c.id.in_(ids))))})
    if ids := wanted.get("meeting"):
        names.update({i: n for i, n in (await session.execute(select(_meetings.c.id, _meetings.c.title).where(_meetings.c.id.in_(ids))))})
    return names


def _link(row: Any, ref: tuple[str, uuid.UUID, str] | None) -> str | None:
    if row.type == SUGGEST_DEAL:
        return None
    payload = row.action_payload if isinstance(row.action_payload, dict) else {}
    # A brief is filed under its deal, and opens on the meeting it's for.
    if row.type == BELL_BRIEF and (meeting := _uuid(payload.get("meeting_id"))):
        return f"/meetings/{meeting}"
    if row.type == "meddpicc_pending" and ref is not None:
        return f"{ref[2]}{ref[1]}?tab=meddpicc&pending=1"
    if row.type in ("meddpicc_behind", "meddpicc_request", "meddpicc_request_answered") and ref is not None:
        return f"{ref[2]}{ref[1]}?tab=meddpicc"
    if ref is not None:
        return f"{ref[2]}{ref[1]}"
    url = payload.get("url")
    return url if isinstance(url, str) and url.startswith("/") and not url.startswith("//") else None


async def counts(session: AsyncSession, user_id: uuid.UUID) -> InboxCounts:
    n = NOTIFICATIONS
    action = n.c.type.in_(kinds_in("action"))
    shown = await privacy.reply_alert_shown(session, n, user_id)
    # The bell and Inbox are the workspace's own (46.8): Partnerships alerts stay out of Sales' and the other way round.
    row = (await session.execute(
        select(func.count().filter(_open(n), _awake(n), action, _fresh(n)), func.count().filter(_open(n), _awake(n), ~action, n.c.read_at.is_(None)),
               func.count().filter(_open(n), ~_awake(n)), func.count().filter(_open(n), _awake(n), action, ~_fresh(n)))
        .where(n.c.user_id == user_id, shown, workspace.mine(n.c.workspace))
    )).one()  # fmt: skip
    # What waits in the other workspace, so someone on both isn't left without the alerts they can't see here.
    elsewhere = await session.scalar(
        select(func.count().filter(_open(n), _awake(n), or_(and_(action, _fresh(n)), and_(~action, n.c.read_at.is_(None)))))
        .where(n.c.user_id == user_id, shown, n.c.workspace != workspace.current(session))
    )  # fmt: skip
    return InboxCounts(action=row[0], updates=row[1], snoozed=row[2], expired=row[3], other_workspace=elsewhere or 0)


async def page(session: AsyncSession, user_id: uuid.UUID, box: InboxBox) -> InboxPage:
    n = NOTIFICATIONS
    action = n.c.type.in_(kinds_in("action"))
    query = select(n).where(n.c.user_id == user_id, await privacy.reply_alert_shown(session, n, user_id), workspace.mine(n.c.workspace))
    if box == "done":
        query = query.where(~_open(n)).order_by(func.coalesce(n.c.dismissed_at, n.c.accepted_at).desc())
    else:
        urgent = case((n.c.type.in_([k for k in kinds_in("action") if kind_of(k).priority == "urgent"]), 0), else_=1)
        query = query.where(_open(n), _awake(n), and_(action, _fresh(n)) if box == "action" else ~action).order_by(urgent, n.c.created_at.desc())
    rows = (await session.execute(query.limit(LIMIT))).all()
    return InboxPage(items=await _items(session, rows), counts=await counts(session, user_id))


async def to_do(session: AsyncSession, user_id: uuid.UUID, leave_out: Iterable[str] = ()) -> list[InboxItem]:
    """Needs action as it stands (open, awake, not expired), urgent first, without the kinds in ``leave_out``."""
    n = NOTIFICATIONS
    kinds = [k for k in kinds_in("action") if k not in set(leave_out)]
    urgent = case((n.c.type.in_([k for k in kinds if kind_of(k).priority == "urgent"]), 0), else_=1)
    # My day's Needs you is the workspace's own (46.8), as are the bell and Inbox.
    query = select(n).where(n.c.user_id == user_id, await privacy.reply_alert_shown(session, n, user_id), workspace.mine(n.c.workspace), _open(n), _awake(n), _fresh(n), n.c.type.in_(kinds)).order_by(urgent, n.c.created_at.desc())
    return await _items(session, (await session.execute(query.limit(LIMIT))).all())


async def _items(session: AsyncSession, rows: list[Any]) -> list[InboxItem]:
    refs = {row.id: _record_of(row.action_payload) for row in rows}
    names = await _names(session, [r for r in refs.values() if r])
    items = []
    for row in rows:
        kind, ref = kind_of(row.type), refs[row.id]
        items.append(InboxItem(
            id=row.id, kind=row.type, kind_label=kind.label, box=kind.box, priority=kind.priority, title=row.title, body=row.body, link=_link(row, ref),
            record=InboxRecord(type=ref[0], id=ref[1], name=names.get(ref[1])) if ref else None,  # type: ignore[arg-type]
            created_at=row.created_at, read=row.read_at is not None, done_at=row.dismissed_at or row.accepted_at, snoozed_until=row.snoozed_until,
            can_accept=row.type == SUGGEST_DEAL and row.accepted_at is None and row.dismissed_at is None,
        ))  # fmt: skip
    return items


async def change(session: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID, **values: Any) -> bool:
    n = NOTIFICATIONS
    result = await session.execute(update(n).where(n.c.id == item_id, n.c.user_id == user_id, await privacy.reply_alert_shown(session, n, user_id)).values(**values, updated_at=naive_now()))
    await session.commit()
    return bool(result.rowcount)


async def read_all(session: AsyncSession, user_id: uuid.UUID, box: InboxBox) -> int:
    n = NOTIFICATIONS
    action = n.c.type.in_(kinds_in("action"))
    where = [n.c.user_id == user_id, await privacy.reply_alert_shown(session, n, user_id), workspace.mine(n.c.workspace), n.c.read_at.is_(None), _open(n), _awake(n), and_(action, _fresh(n)) if box == "action" else ~action]
    result = await session.execute(update(n).where(*where).values(read_at=naive_now(), updated_at=naive_now()))
    await session.commit()
    return result.rowcount or 0
