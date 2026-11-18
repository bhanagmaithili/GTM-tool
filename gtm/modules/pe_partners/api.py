"""PE operating partners: /marketing/pe-partners. Marketing only. A partner list and a log of monthly touches that a person enters; nothing is sent and no reminder goes out."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.pe_partners.models import PePartnerRecord as Partner
from gtm.modules.pe_partners.models import PeTouchRecord as Touch
from gtm.modules.pe_partners.schemas import PePartner, PePartnerChange, PePartnerCreate, PeTouch, PeTouchCreate
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/marketing/pe-partners", tags=["pe-partners"])


def _require_marketing(actor: Actor) -> None:
    """Every endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("PE operating partners are for the Marketing team.")


def _tidy(value: str | None) -> str | None:
    return " ".join((value or "").split()) or None


def _months_between(earlier: date, later: date) -> int:
    return max(0, (later.year - earlier.year) * 12 + later.month - earlier.month - (1 if later.day < earlier.day else 0))


async def _get(session: AsyncSession, partner_id: uuid.UUID) -> Partner:
    row = await session.get(Partner, partner_id)
    if row is None:
        raise NotFound("That partner doesn't exist.")
    return row


async def _need_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    if await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
        raise NotFound("That person isn't a user.")


async def _need_account(session: AsyncSession, company_id: uuid.UUID) -> None:
    if await session.get(AccountRecord, company_id) is None:
        raise NotFound("That account doesn't exist.")


async def _items(session: AsyncSession, rows: list[Partner]) -> list[PePartner]:
    ids = [r.id for r in rows]
    stats = {pid: (n, last) for pid, n, last in (await session.execute(select(Touch.partner_id, func.count(Touch.id), func.max(Touch.touched_on)).where(Touch.partner_id.in_(ids)).group_by(Touch.partner_id))).all()} if ids else {}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({r.owner_id for r in rows if r.owner_id})))).all()} if any(r.owner_id for r in rows) else {}
    firms = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_({r.company_id for r in rows if r.company_id})))).all()} if any(r.company_id for r in rows) else {}
    today, out = utc_now_naive().date(), []
    for r in rows:
        count, last = stats.get(r.id, (0, None))
        months = _months_between(last, today) if last else None
        out.append(PePartner(
            id=r.id, firm=r.firm, name=r.name, account=PersonRef(id=r.company_id, name=firms[r.company_id].name) if r.company_id in firms else None, status=r.status,
            owner=PersonRef(id=r.owner_id, name=people[r.owner_id].name) if r.owner_id in people else None, notes=r.notes, archived=r.archived, touches=count, last_touched_on=last,
            months_since=months, due=r.status == "active" and not r.archived and (last is None or (months or 0) >= 1), created_at=r.created_at, updated_at=r.updated_at))  # fmt: skip
    return out


async def _one(session: AsyncSession, row: Partner) -> PePartner:
    return (await _items(session, [row]))[0]


@router.get("", response_model=list[PePartner])
async def list_pe_partners(session: DbSession, actor: CurrentActor, include_archived: bool = False, due_only: bool = False) -> list[PePartner]:
    """Every operating partner, by firm. 'due_only' keeps the active ones never touched or last touched a month or more ago."""
    _require_marketing(actor)
    query = select(Partner).order_by(Partner.firm, Partner.name, Partner.id).limit(1000)
    if not include_archived:
        query = query.where(Partner.archived.is_(False))
    shown = await _items(session, list((await session.scalars(query)).all()))
    return [p for p in shown if p.due] if due_only else shown


@router.post("", response_model=PePartner, status_code=201)
async def create_pe_partner(body: PePartnerCreate, session: DbSession, actor: CurrentActor) -> PePartner:
    """Add an operating partner. The owner stays empty unless a person is named."""
    _require_marketing(actor)
    firm, name = _tidy(body.firm), _tidy(body.name)
    if not firm or not name:
        raise Unprocessable("Give the firm and the partner's name.")
    if body.owner_id:
        await _need_user(session, body.owner_id)
    if body.company_id:
        await _need_account(session, body.company_id)
    now = utc_now_naive()
    row = Partner(id=uuid.uuid4(), firm=firm, name=name, company_id=body.company_id, status=body.status, owner_id=body.owner_id, notes=_tidy(body.notes), created_by_id=actor.user_id, created_at=now, updated_at=now)
    session.add(row)
    await session.commit()
    return await _one(session, row)


@router.patch("/{partner_id}", response_model=PePartner)
async def change_pe_partner(partner_id: uuid.UUID, body: PePartnerChange, session: DbSession, actor: CurrentActor) -> PePartner:
    """Change a partner. 'archived: true' removes it from the list without deleting it or its touches; 'archived: false' brings it back."""
    _require_marketing(actor)
    row = await _get(session, partner_id)
    sent = body.model_dump(exclude_unset=True)
    for field, label in (("firm", "the firm"), ("name", "the partner's name")):
        if field in sent:
            value = _tidy(sent[field])
            if not value:
                raise Unprocessable(f"Give {label}.")
            setattr(row, field, value)
    if "owner_id" in sent:
        if sent["owner_id"]:
            await _need_user(session, sent["owner_id"])
        row.owner_id = sent["owner_id"]
    if "company_id" in sent:
        if sent["company_id"]:
            await _need_account(session, sent["company_id"])
        row.company_id = sent["company_id"]
    if sent.get("status"):
        row.status = sent["status"]
    if "notes" in sent:
        row.notes = _tidy(sent["notes"])
    if sent.get("archived") is not None:
        row.archived = sent["archived"]
    row.updated_at = utc_now_naive()
    await session.commit()
    return await _one(session, row)


@router.get("/{partner_id}/touches", response_model=list[PeTouch])
async def list_pe_touches(partner_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[PeTouch]:
    """The partner's touch log, newest first."""
    _require_marketing(actor)
    await _get(session, partner_id)
    rows = (await session.scalars(select(Touch).where(Touch.partner_id == partner_id).order_by(Touch.touched_on.desc(), Touch.created_at.desc()).limit(500))).all()
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({r.by_id for r in rows if r.by_id})))).all()} if any(r.by_id for r in rows) else {}
    return [PeTouch(id=r.id, partner_id=r.partner_id, touched_on=r.touched_on, by=PersonRef(id=r.by_id, name=people[r.by_id].name) if r.by_id in people else None, note=r.note, created_at=r.created_at) for r in rows]


@router.post("/{partner_id}/touches", response_model=PeTouch, status_code=201)
async def log_pe_touch(partner_id: uuid.UUID, body: PeTouchCreate, session: DbSession, actor: CurrentActor) -> PeTouch:
    """Log a touch you made (a call, an email you sent yourself, a coffee). It is a record only: nothing is sent from here."""
    _require_marketing(actor)
    partner = await _get(session, partner_id)
    today = utc_now_naive().date()
    day = body.touched_on or today
    if day > today:
        raise Unprocessable("A touch can't be dated in the future.")
    now = utc_now_naive()
    row = Touch(id=uuid.uuid4(), partner_id=partner_id, touched_on=day, by_id=actor.user_id, note=_tidy(body.note), created_at=now)
    session.add(row)
    partner.updated_at = now
    await session.commit()
    who = await session.get(UserRecord, actor.user_id) if actor.user_id else None
    return PeTouch(id=row.id, partner_id=partner_id, touched_on=day, by=PersonRef(id=who.id, name=who.name) if who else None, note=row.note, created_at=row.created_at)
