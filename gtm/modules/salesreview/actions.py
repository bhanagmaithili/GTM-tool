"""The weekly review meeting's action items: taken from the notes of the call (Gemini's "Suggested next steps"), approved by a leader, then each is a task on its owner's My Day.

Nothing here calls an AI. The notes are the notetaker's own words, referenced and never copied; a pasted note is read and thrown away. An item is only a suggestion until
a leader approves it, and a suggestion is never shown to anyone else: reps see their own task only once it is approved.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.dealcycle import tell
from gtm.modules.meetings.notetaker import _words, notes_table, title_of
from gtm.modules.meetings.repo import meetings
from gtm.modules.outreach.system_tasks import tasks
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.preferences import get_preference, set_preference
from gtm.platform.types import utc_now_naive

LOOK_BACK_DAYS = 14
SAME_MEETING = timedelta(hours=6)
MOST_ITEMS = 40
LONGEST_ITEM = 400
SOURCE = "sales_review"
Status = Literal["suggested", "approved", "denied", "done"]
_SECTION = re.compile(r"suggested next steps?|next steps?|action items?", re.I)
_BULLET = re.compile(r"^\s*(?:[*\-•]|\d+[.)])\s+(.*\S)\s*$")
_REVIEW_TITLE = re.compile(r"sales review|weekly review|pipeline review|review meeting|weekly sales|pipeline", re.I)
USUAL = "sales_review.usual_meeting"
_NAMED = re.compile(r"^([A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){0,2})\s*:\s+(.+)$")
_BRACKETED = re.compile(r"^\[([^\]]+)\]\s*(.+)$")


class ReviewSession(Base):
    __tablename__ = "review_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    note_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # meeting_notes has no model; the migration holds the key
    title: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(12))
    taken_on: Mapped[date] = mapped_column(Date)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class ReviewItem(Base):
    __tablename__ = "review_action_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_sessions.id", ondelete="CASCADE"))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    owner_name: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="suggested")
    added_by_hand: Mapped[bool] = mapped_column(Boolean, default=False)
    due_on: Mapped[date | None] = mapped_column(Date)
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class NoteChoice(BaseModel):
    id: uuid.UUID
    title: str
    received_at: datetime
    provider: str
    unmatched: bool
    client: bool
    reviewed: bool
    group: Literal["usual", "likely", "other", "unsure"]


class ItemView(BaseModel):
    id: uuid.UUID
    owner_user_id: uuid.UUID | None
    owner_name: str | None
    text: str
    status: Status
    added_by_hand: bool = False
    due_on: date | None = None


class PersonChoice(BaseModel):
    id: uuid.UUID
    name: str


class SessionView(BaseModel):
    id: uuid.UUID
    title: str
    taken_on: date
    items: list[ItemView]
    people: list[PersonChoice]
    source: str = "note"
    note_id: uuid.UUID | None = None


class PastReview(BaseModel):
    id: uuid.UUID
    title: str
    taken_on: date
    items: int
    approved: int
    done: int


def extract(text: str | None) -> list[tuple[str | None, str]]:
    """(owner as the note names them, the action) for each bullet under the notes' next-steps section. The notetaker's words, cut to length, never rewritten."""
    found: list[tuple[str | None, str]] = []
    inside = False
    for line in (text or "").splitlines():
        stripped = line.strip().strip("#*:").strip()
        if _SECTION.fullmatch(stripped) or (len(stripped) < 40 and _SECTION.search(stripped) and not _BULLET.match(line)):
            inside = True
            continue
        bullet = _BULLET.match(line)
        if not inside:
            continue
        if not bullet:
            if stripped and not found:
                continue
            if stripped and found and len(stripped) < 60 and not stripped.endswith("."):
                break  # the next heading
            continue
        body = bullet.group(1).strip().replace("**", "")
        match = _BRACKETED.match(body) or _NAMED.match(body)
        owner, action = (match.group(1).strip(), match.group(2).strip()) if match else (None, body)
        if action:
            found.append((owner, action[:LONGEST_ITEM]))
        if len(found) >= MOST_ITEMS:
            break
    return found


async def _owner(session: AsyncSession, name: str | None) -> uuid.UUID | None:
    """The teammate a note names: the full name, else a first name only one teammate has. Nobody when it is unclear."""
    if not name:
        return None
    wanted = " ".join(name.lower().split())
    people = (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.is_active.is_(True)))).all()
    exact = [p.id for p in people if " ".join((p.name or "").lower().split()) == wanted]
    if len(exact) == 1:
        return exact[0]
    first = [p.id for p in people if (p.name or "").lower().split()[:1] == wanted.split()[:1]]
    return first[0] if len(first) == 1 and len(wanted.split()) == 1 else None


def _key(title: str) -> str:
    return " ".join(sorted(_words(title)))


async def usual(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """The title this person said their weekly review goes by, if they did."""
    saved = await get_preference(session, user_id, USUAL)
    return saved.get("key") if isinstance(saved, dict) and saved.get("key") else None


async def remember_usual(session: AsyncSession, actor: Actor, note_id: uuid.UUID | None) -> bool:
    """"Use meetings like this every week": remember the picked note's title, or forget it (no note). Nothing runs by itself; it only puts the likely note on top."""
    if note_id is None:
        await set_preference(session, actor.user_id, USUAL, {})
        return False
    subject = await session.scalar(select(notes_table.c.subject).where(notes_table.c.id == note_id))
    if subject is None:
        raise NotFound("That note isn't there any more.")
    await set_preference(session, actor.user_id, USUAL, {"key": _key(title_of(subject) or ""), "title": title_of(subject)})
    return True


async def candidates(session: AsyncSession, actor: Actor, now: datetime | None = None) -> list[NoteChoice]:
    """Notes of the last two weeks from meetings this person was in (a copy in their own mailbox, or their calendar event), the review's own title first.
    Notes whose attendees aren't known come last, as "unsure", so none is lost. One call, filed twice or by two notetakers, shows once."""
    now = now or utc_now_naive()
    n, m = notes_table, meetings
    me = actor.user_id
    email = ((await session.scalar(select(UserRecord.email).where(UserRecord.id == me))) or "").lower()
    rows = (await session.execute(
        select(n.c.id, n.c.subject, n.c.received_at, n.c.provider, n.c.meeting_id, n.c.client_joined, n.c.user_id, m.c.owner_user_id, m.c.attendees)
        .select_from(n.outerjoin(m, m.c.id == n.c.meeting_id)).where(n.c.received_at >= now - timedelta(days=LOOK_BACK_DAYS)).order_by(n.c.received_at.desc())
    )).all()  # fmt: skip
    reviewed = set((await session.scalars(select(ReviewSession.note_id).where(ReviewSession.note_id.is_not(None)))).all())
    wanted = await usual(session, me)
    kept: list[NoteChoice] = []
    seen: list[tuple[set[str], datetime]] = []
    placed = []
    for row in rows:
        listed = row.attendees if isinstance(row.attendees, list) and row.attendees else None
        was_in = row.user_id == me or row.owner_user_id == me or bool(email and listed and email in str(listed).lower())
        if was_in or row.meeting_id is None or listed is None:  # a meeting with its guests known, and this person isn't one, is left out
            placed.append((row, was_in))
    for row, was_in in sorted(placed, key=lambda pair: not pair[1]):  # the copy in their own mailbox stands for the call
        title = title_of(row.subject) or f"Untitled, {row.received_at:%d %b}"
        key = _words(title)
        if any(key == other and abs(row.received_at - at) <= SAME_MEETING for other, at in seen):
            continue
        seen.append((key, row.received_at))
        group = "unsure" if not was_in else "usual" if wanted and _key(title) == wanted else "likely" if _REVIEW_TITLE.search(title) else "other"
        kept.append(NoteChoice(id=row.id, title=title, received_at=row.received_at, provider=row.provider, unmatched=row.meeting_id is None, client=row.client_joined == "yes", reviewed=row.id in reviewed, group=group))  # type: ignore[arg-type]
    order = {"usual": 0, "likely": 1, "other": 2, "unsure": 3}
    return sorted(kept, key=lambda c: (order[c.group], c.client, -c.received_at.timestamp()))


async def start(session: AsyncSession, actor: Actor, *, note_id: uuid.UUID | None, pasted: str | None, title: str | None, blank: bool = False) -> SessionView:
    """Reads the action items out of a note or pasted words and files them as suggestions. A note already taken gives the same session back.
    ``blank`` opens (or reopens) this week's review with no note, to add action items by hand."""
    n = notes_table
    now = utc_now_naive()
    if blank and note_id is None and not (pasted and pasted.strip()):
        recent = await session.scalar(select(ReviewSession).where(ReviewSession.taken_on >= now.date() - timedelta(days=6)).order_by(ReviewSession.taken_on.desc(), ReviewSession.created_at.desc()).limit(1))
        if recent is not None:
            return await view(session, recent)
        made = ReviewSession(id=uuid.uuid4(), note_id=None, title=f"Weekly review, {now:%d %b}", source="hand", taken_on=now.date(), created_by_id=actor.user_id, created_at=now)
        session.add(made)
        await session.flush()
        return await view(session, made)
    if note_id is not None:
        if (existing := await session.scalar(select(ReviewSession).where(ReviewSession.note_id == note_id))) is not None:
            return await view(session, existing)
        row = (await session.execute(select(n.c.subject, n.c.text, n.c.received_at).where(n.c.id == note_id))).first()
        if row is None:
            raise NotFound("That note isn't there any more.")
        words, name, taken = row.text, title_of(row.subject) or "Review meeting", row.received_at.date()
    elif pasted and pasted.strip():
        words, name, taken = pasted, (title or "Review meeting").strip()[:200], now.date()
    else:
        raise Unprocessable("Pick a note or paste the notes.")
    made = ReviewSession(id=uuid.uuid4(), note_id=note_id, title=name, source="note" if note_id else "pasted", taken_on=taken, created_by_id=actor.user_id, created_at=now)
    session.add(made)
    await session.flush()
    for place, (owner, action) in enumerate(extract(words)):  # created_at keeps the notes' order
        session.add(ReviewItem(id=uuid.uuid4(), session_id=made.id, owner_user_id=await _owner(session, owner), owner_name=owner, text=action, status="suggested", created_at=now + timedelta(microseconds=place)))
    await session.flush()
    return await view(session, made)


async def view(session: AsyncSession, made: ReviewSession) -> SessionView:
    items = (await session.scalars(select(ReviewItem).where(ReviewItem.session_id == made.id).order_by(ReviewItem.created_at, ReviewItem.id))).all()
    finished = set((await session.scalars(select(tasks.c.id).where(tasks.c.id.in_([i.task_id for i in items if i.task_id]), tasks.c.status == "completed"))).all()) if any(i.task_id for i in items) else set()
    team = (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.is_active.is_(True), UserRecord.role != "agency").order_by(UserRecord.name))).all()
    return SessionView(
        id=made.id, title=made.title, taken_on=made.taken_on, source=made.source, note_id=made.note_id, people=[PersonChoice(id=p.id, name=p.name or "Unnamed") for p in team],
        items=[ItemView(id=i.id, owner_user_id=i.owner_user_id, owner_name=i.owner_name, text=i.text, status="done" if i.task_id in finished else i.status, added_by_hand=bool(i.added_by_hand), due_on=i.due_on) for i in items],  # type: ignore[arg-type]
    )  # fmt: skip


async def get(session: AsyncSession, session_id: uuid.UUID) -> SessionView:
    made = await session.get(ReviewSession, session_id)
    if made is None:
        raise NotFound("That review isn't there.")
    return await view(session, made)


async def past(session: AsyncSession, limit: int = 30) -> list[PastReview]:
    """The reviews taken so far, newest first: how many items each has, how many were approved and how many of those are done."""
    sessions = (await session.scalars(select(ReviewSession).order_by(ReviewSession.taken_on.desc(), ReviewSession.created_at.desc()).limit(limit))).all()
    if not sessions:
        return []
    items = (await session.scalars(select(ReviewItem).where(ReviewItem.session_id.in_([x.id for x in sessions])))).all()
    task_ids = [i.task_id for i in items if i.task_id]
    finished = set((await session.scalars(select(tasks.c.id).where(tasks.c.id.in_(task_ids), tasks.c.status == "completed"))).all()) if task_ids else set()
    out = []
    for made in sessions:
        mine = [i for i in items if i.session_id == made.id]
        out.append(PastReview(id=made.id, title=made.title, taken_on=made.taken_on, items=len(mine), approved=sum(i.status in ("approved", "done") for i in mine), done=sum(i.task_id in finished for i in mine)))
    return out


async def _task(session: AsyncSession, actor: Actor, item: ReviewItem, made: ReviewSession | None, now: datetime) -> None:
    """The task on the owner's My Day and their bell, once."""
    item.task_id = uuid.uuid4()
    due = datetime.combine(item.due_on, datetime.min.time()) if item.due_on else now + timedelta(days=3)
    await session.execute(tasks.insert().values(
        id=item.task_id, entity_type="user", entity_id=item.owner_user_id, task_type="todo", title=item.text[:500], description=f"From the weekly review, {made.taken_on:%d %b}: {made.title}." if made else None, status="open",
        priority="medium", source=SOURCE, system_key=f"{SOURCE}:{item.id}", due_at=due, assigned_to_id=item.owner_user_id, created_by_id=actor.user_id, created_at=now, updated_at=now, workspace="sales",
    ))  # fmt: skip
    await tell.bell(session, item.owner_user_id, "review_action", "An action from the weekly review", item.text[:300], None, now, dedupe=f"{SOURCE}:{item.id}", url="/my-day")  # the task is on the owner's My Day


def _view(item: ReviewItem) -> ItemView:
    return ItemView(id=item.id, owner_user_id=item.owner_user_id, owner_name=item.owner_name, text=item.text, status=item.status, added_by_hand=bool(item.added_by_hand), due_on=item.due_on)  # type: ignore[arg-type]


async def add(session: AsyncSession, actor: Actor, session_id: uuid.UUID, *, text: str, owner_user_id: uuid.UUID | None, due_on: date | None) -> ItemView:
    """A leader's own action item: approved on save when it has an owner (task and bell as for an approved suggestion); with none it waits as "no owner yet" and nothing is sent."""
    made = await session.get(ReviewSession, session_id)
    if made is None:
        raise NotFound("That review isn't there.")
    if not text.strip():
        raise Unprocessable("Write the action item.")
    now = utc_now_naive()
    owner_name = await session.scalar(select(UserRecord.name).where(UserRecord.id == owner_user_id)) if owner_user_id else None
    item = ReviewItem(id=uuid.uuid4(), session_id=made.id, owner_user_id=owner_user_id, owner_name=owner_name, text=text.strip()[:LONGEST_ITEM], status="suggested", added_by_hand=True, due_on=due_on, created_at=now)
    session.add(item)
    if owner_user_id:
        item.status, item.decided_by_id, item.decided_at = "approved", actor.user_id, now
        await session.flush()
        await _task(session, actor, item, made, now)
    await session.flush()
    return _view(item)


async def decide(session: AsyncSession, actor: Actor, item_id: uuid.UUID, *, status: Literal["approved", "denied"], owner_user_id: uuid.UUID | None = None, text: str | None = None) -> ItemView:
    """Approve (with who it is for, and the words if changed) or deny. Approving puts a task on that person's My Day and rings their bell, once."""
    item = await session.get(ReviewItem, item_id)
    if item is None:
        raise NotFound("That item isn't there.")
    if item.status != "suggested":
        raise Unprocessable("That item has been decided already.")
    now = utc_now_naive()
    owner = owner_user_id or item.owner_user_id
    if status == "approved" and owner is None:
        raise Unprocessable("Say who it is for before approving.")
    if text is not None and text.strip():
        item.text = text.strip()[:LONGEST_ITEM]
    item.owner_user_id = owner
    item.status, item.decided_by_id, item.decided_at = status, actor.user_id, now
    if status == "approved":
        await _task(session, actor, item, await session.get(ReviewSession, item.session_id), now)
    await session.flush()
    return _view(item)
