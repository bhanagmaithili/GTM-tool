"""Press targets: who may do what, the match on name + outlet, the list filters and the history lines. Nothing is sent, posted or created outside the CRM."""
from __future__ import annotations

import logging
import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.press_targets.models import PressTargetEventRecord as Event
from gtm.modules.press_targets.models import PressTargetRecord as Target
from gtm.modules.press_targets.schemas import PitchPieceRef, PressTarget, PressTargetEvent
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)

LABEL = {"to_pitch": "To pitch", "pitched": "Pitched", "replied": "Replied", "briefing_booked": "Briefing booked", "covered": "Covered", "not_now": "Not now",
         "analyst": "Analyst", "journalist": "Journalist", "podcast_host": "Podcast host", "other": "Other"}  # fmt: skip


def require_marketing(actor: Actor) -> None:
    """Every press-target endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("The press target list is for the Marketing team.")


def tidy(value: str | None) -> str | None:
    return " ".join((value or "").split()) or None


def tidy_notes(value: str | None) -> str | None:
    return (value or "").strip() or None


def check_date(day: date | None) -> None:
    if day and day > utc_now_naive().date():
        raise Unprocessable("The last contact can't be in the future.")


async def get(session: AsyncSession, target_id: uuid.UUID) -> Target:
    target = await session.get(Target, target_id)
    if target is None:
        raise NotFound("That target doesn't exist.")
    return target


async def need_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    if await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
        raise NotFound("That person isn't a user.")


async def need_pitch_piece(session: AsyncSession, piece_id: uuid.UUID) -> None:
    """The link is read-only and only to a piece of kind pitch. Nothing on the piece is ever changed from here."""
    kind = await session.scalar(select(ContentPieceRecord.kind).where(ContentPieceRecord.id == piece_id))
    if kind is None:
        raise NotFound("That content piece doesn't exist.")
    if kind != "pitch":
        raise Unprocessable("Only a content piece of kind Pitch can be linked.")


async def find_match(session: AsyncSession, name: str, outlet: str, *, except_id: uuid.UUID | None = None) -> Target | None:
    """The live row with the same name and outlet (case and spacing ignored)."""
    query = select(Target).where(func.lower(Target.name) == name.lower(), func.lower(Target.outlet) == outlet.lower(), Target.archived_at.is_(None))
    if except_id:
        query = query.where(Target.id != except_id)
    return (await session.scalars(query.limit(1))).first()


async def note(session: AsyncSession, target_id: uuid.UUID, kind: str, by_id: uuid.UUID | None, body: str | None) -> None:
    """One history line, in a savepoint: a failed history write never loses the record it describes."""
    try:
        async with session.begin_nested():
            session.add(Event(id=uuid.uuid4(), target_id=target_id, kind=kind, by_id=by_id, body=body, created_at=utc_now_naive()))
    except Exception:  # noqa: BLE001
        log.exception("press target history line not written (target %s, %s)", target_id, kind)


def filtered(query, *, status=None, kind=None, owner_id=None, outlet=None, q=None, mine_id=None, include_archived=False):
    if not include_archived:
        query = query.where(Target.archived_at.is_(None))
    for column, value in ((Target.status, status), (Target.kind, kind), (Target.owner_id, owner_id or mine_id)):
        if value:
            query = query.where(column == value)
    if tidy(outlet):
        query = query.where(Target.outlet.icontains(tidy(outlet), autoescape=True))
    if tidy(q):
        term = tidy(q)
        query = query.where(or_(Target.name.icontains(term, autoescape=True), Target.outlet.icontains(term, autoescape=True), Target.notes.icontains(term, autoescape=True)))
    return query.order_by(func.lower(Target.outlet), func.lower(Target.name)).limit(2000)


async def items(session: AsyncSession, targets: list[Target]) -> list[PressTarget]:
    ids = {u for t in targets for u in (t.owner_id, t.last_contact_set_by_id) if u}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    piece_ids = {t.content_piece_id for t in targets if t.content_piece_id}
    pieces = {r.id: r for r in (await session.execute(select(ContentPieceRecord.id, ContentPieceRecord.title, ContentPieceRecord.status).where(ContentPieceRecord.id.in_(piece_ids)))).all()} if piece_ids else {}
    person = lambda uid: PersonRef(id=uid, name=people[uid].name) if uid in people else None  # noqa: E731
    return [PressTarget(
        id=t.id, name=t.name, outlet=t.outlet, kind=t.kind, status=t.status, owner=person(t.owner_id), last_contact_on=t.last_contact_on, last_contact_set_by=person(t.last_contact_set_by_id),
        last_contact_set_at=t.last_contact_set_at, notes=t.notes,
        pitch_piece=PitchPieceRef(id=t.content_piece_id, title=pieces[t.content_piece_id].title, status=pieces[t.content_piece_id].status) if t.content_piece_id in pieces else None,
        archived=t.archived_at is not None, created_at=t.created_at, updated_at=t.updated_at) for t in targets]  # fmt: skip


async def history(session: AsyncSession, target_id: uuid.UUID) -> list[PressTargetEvent]:
    rows = (await session.scalars(select(Event).where(Event.target_id == target_id).order_by(Event.created_at.desc()))).all()
    ids = {r.by_id for r in rows if r.by_id}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return [PressTargetEvent(id=r.id, kind=r.kind, by=PersonRef(id=r.by_id, name=people[r.by_id].name) if r.by_id in people else None, body=r.body, created_at=r.created_at) for r in rows]


async def owner_name(session: AsyncSession, user_id: uuid.UUID | None) -> str:
    if not user_id:
        return "nobody"
    return await session.scalar(select(UserRecord.name).where(UserRecord.id == user_id)) or "someone"


async def describe_change(session: AsyncSession, target: Target, field: str, new) -> tuple[str, str] | None:
    """The history kind and line for one changed field, or None if nothing changed."""
    old = getattr(target, field)
    if old == new:
        return None
    if field == "status":
        return "status", f"Status: {LABEL[old]} → {LABEL[new]}"
    if field == "kind":
        return "changed", f"Kind: {LABEL[old]} → {LABEL[new]}"
    if field == "owner_id":
        return "changed", f"Owner: {await owner_name(session, old)} → {await owner_name(session, new)}"
    if field == "last_contact_on":
        return "contact", f"Last contact: {old.isoformat() if old else 'none'} → {new.isoformat() if new else 'none'}"
    if field == "notes":
        return "changed", "Notes changed" if new else "Notes cleared"
    if field == "content_piece_id":
        return "changed", "Pitch piece linked" if new else "Pitch piece link removed"
    return "changed", f"{field.capitalize()}: {old or 'none'} → {new or 'none'}"


def refuse_clash(existing: Target | None) -> None:
    if existing is not None:
        raise Conflict("That person is already on the list at that outlet.")
