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
from sqlalchemy import Date, DateTime, ForeignKey, String, Text, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.dealcycle import tell
from gtm.modules.meetings.notetaker import _words, notes_table, title_of
from gtm.modules.outreach.system_tasks import tasks
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

LOOK_BACK_DAYS = 14
SAME_MEETING = timedelta(hours=6)
MOST_ITEMS = 40
LONGEST_ITEM = 400
SOURCE = "sales_review"
Status = Literal["suggested", "approved", "denied", "done"]
_SECTION = re.compile(r"suggested next steps?|next steps?|action items?", re.I)
_BULLET = re.compile(r"^\s*(?:[*\-•]|\d+[.)])\s+(.*\S)\s*$")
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


class ItemView(BaseModel):
    id: uuid.UUID
    owner_user_id: uuid.UUID | None
    owner_name: str | None
    text: str
    status: Status


class PersonChoice(BaseModel):
    id: uuid.UUID
    name: str


class SessionView(BaseModel):
    id: uuid.UUID
    title: str
    taken_on: date
    items: list[ItemView]
    people: list[PersonChoice]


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


async def candidates(session: AsyncSession, now: datetime | None = None) -> list[NoteChoice]:
    """The notes of the last two weeks to pick the review from. One call, filed twice or by two notetakers, shows once. Unmatched ones first, ones a client joined dimmer (and last)."""
    now = now or utc_now_naive()
    n = notes_table
    rows = (await session.execute(select(n.c.id, n.c.subject, n.c.received_at, n.c.provider, n.c.meeting_id, n.c.client_joined).where(n.c.received_at >= now - timedelta(days=LOOK_BACK_DAYS)).order_by(n.c.received_at.desc()))).all()
    reviewed = set((await session.scalars(select(ReviewSession.note_id).where(ReviewSession.note_id.is_not(None)))).all())
    kept: list[NoteChoice] = []
    seen: list[tuple[set[str], datetime]] = []
    for row in rows:
        title = title_of(row.subject) or f"Untitled, {row.received_at:%d %b}"
        key = _words(title)
        if any(key == other and abs(row.received_at - at) <= SAME_MEETING for other, at in seen):
            continue
        seen.append((key, row.received_at))
        kept.append(NoteChoice(id=row.id, title=title, received_at=row.received_at, provider=row.provider, unmatched=row.meeting_id is None, client=row.client_joined == "yes", reviewed=row.id in reviewed))
    return sorted(kept, key=lambda c: (c.client, not c.unmatched, -c.received_at.timestamp()))


async def start(session: AsyncSession, actor: Actor, *, note_id: uuid.UUID | None, pasted: str | None, title: str | None) -> SessionView:
    """Reads the action items out of a note or pasted words and files them as suggestions. A note already taken gives the same session back."""
    n = notes_table
    now = utc_now_naive()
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
        id=made.id, title=made.title, taken_on=made.taken_on, people=[PersonChoice(id=p.id, name=p.name or "Unnamed") for p in team],
        items=[ItemView(id=i.id, owner_user_id=i.owner_user_id, owner_name=i.owner_name, text=i.text, status="done" if i.task_id in finished else i.status) for i in items],  # type: ignore[arg-type]
    )  # fmt: skip


async def get(session: AsyncSession, session_id: uuid.UUID) -> SessionView:
    made = await session.get(ReviewSession, session_id)
    if made is None:
        raise NotFound("That review isn't there.")
    return await view(session, made)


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
        made = await session.get(ReviewSession, item.session_id)
        item.task_id = uuid.uuid4()
        await session.execute(tasks.insert().values(
            id=item.task_id, entity_type="user", entity_id=item.owner_user_id, task_type="todo", title=item.text[:500], description=f"From the weekly review, {made.taken_on:%d %b}: {made.title}." if made else None, status="open",
            priority="medium", source=SOURCE, system_key=f"{SOURCE}:{item.id}", due_at=now + timedelta(days=3), assigned_to_id=item.owner_user_id, created_by_id=actor.user_id, created_at=now, updated_at=now, workspace="sales",
        ))  # fmt: skip
        await tell.bell(session, item.owner_user_id, "review_action", "An action from the weekly review", item.text[:300], None, now, dedupe=f"{SOURCE}:{item.id}")
    await session.flush()
    return ItemView(id=item.id, owner_user_id=item.owner_user_id, owner_name=item.owner_name, text=item.text, status=item.status)  # type: ignore[arg-type]
