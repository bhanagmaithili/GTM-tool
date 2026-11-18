"""Lead routing (owner decisions, 2026-10-27): who approves inbound leads and who gets each one.

A lead goes to whoever already works its account: the account's SDR, else its AE, else the owner
of its most recently touched prospect. A fresh lead (a new company, or an account nobody works)
goes round-robin by where the account is based, never where the contact is: reps marked
"US only" take US accounts and skip the rest. The sales head sets all of it in Settings. The
approvers named here work the lead inbox, and so does anyone given "Approve inbound leads"
(admins always have it). The waiting-lead alert (Settings → Alerts) tells the named approvers,
or with nobody named, whoever has that permission.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, func, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.intake.schemas import RoutingMember, RoutingPerson, RoutingSettings, RoutingSuggestion, RoutingView, WorkingHours
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, TEAM_ROLES, UserPermissionRecord, UserRecord, resolve_person, role_permissions
from gtm.platform.schemas import PersonRef

TERRITORIES = ("us", "outside_us")
TERRITORY_LABELS = {"us": "US", "outside_us": "outside the US"}
DEFAULT_HOURS = {"timezone": "Asia/Kolkata", "start": "09:00", "end": "18:00", "days": ["mon", "tue", "wed", "thu", "fri"]}
DEFAULT_US = ["United States", "United States of America", "USA", "US"]


class RoutingRecord(Base):
    __tablename__ = "lead_routing"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    approver_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    members: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    default_hours: Mapped[dict[str, Any]] = mapped_column(JSONB, default=lambda: dict(DEFAULT_HOURS))
    us_countries: Mapped[list[str]] = mapped_column(ARRAY(String), default=lambda: list(DEFAULT_US))
    pickup_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal(4))
    escalate_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal(1))
    pickup_rule_on: Mapped[bool] = mapped_column(Boolean, default=False)
    last_pick: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _settings(row: RoutingRecord | None) -> RoutingSettings:
    if row is None:
        return RoutingSettings(approver_ids=[], members=[], default_hours=WorkingHours(**DEFAULT_HOURS), us_countries=list(DEFAULT_US),
                               pickup_hours=4, escalate_hours=1, pickup_rule_on=False)  # fmt: skip
    members = []
    for raw in row.members or []:
        try:
            members.append(RoutingMember.model_validate(raw))
        except ValueError:
            continue
    return RoutingSettings(
        approver_ids=list(row.approver_ids or []), members=members, default_hours=WorkingHours(**{**DEFAULT_HOURS, **(row.default_hours or {})}),
        us_countries=list(row.us_countries or DEFAULT_US), pickup_hours=float(row.pickup_hours), escalate_hours=float(row.escalate_hours),
        pickup_rule_on=row.pickup_rule_on,
    )  # fmt: skip


async def load(session: AsyncSession) -> tuple[RoutingRecord | None, RoutingSettings]:
    row = await session.get(RoutingRecord, 1)
    return row, _settings(row)


def territory_of(country: str | None, us_countries: list[str]) -> str | None:
    """Where an account is based, as routing sees it; None when nobody knows."""
    value = " ".join((country or "").split()).lower()
    if not value:
        return None
    return "us" if value in {c.lower() for c in us_countries} else "outside_us"


def pool(settings: RoutingSettings, territory: str) -> list[RoutingMember]:
    return [m for m in settings.members if m.rotation and m.covers in ("all", territory)]


def next_member(settings: RoutingSettings, last_pick: dict[str, Any], territory: str,
                active: set[uuid.UUID] | None = None) -> RoutingMember | None:  # fmt: skip
    """The rep after the one who got the territory's last lead, in rotation order, passing over anyone not in ``active``
    (a rep who has left stays in the saved rotation until someone edits it)."""
    turn = pool(settings, territory)
    if not turn:
        return None
    last = str(last_pick.get(territory) or "")
    ids = [str(m.user_id) for m in turn]
    start = ids.index(last) + 1 if last in ids else 0
    for offset in range(len(turn)):
        member = turn[(start + offset) % len(turn)]
        if active is None or member.user_id in active:
            return member
    return None


async def _people(session: AsyncSession, ids: set[uuid.UUID] | None = None) -> dict[uuid.UUID, RoutingPerson]:
    statement = select(UserRecord)
    statement = statement.where(UserRecord.id.in_(ids)) if ids is not None else statement.where(UserRecord.is_active.is_(True))
    return {u.id: RoutingPerson(id=u.id, name=u.name or u.email, role=u.role, is_admin=u.role in ADMIN_ROLES, is_active=bool(u.is_active))
            for u in (await session.scalars(statement)).all()}  # fmt: skip


async def view(session: AsyncSession) -> RoutingView:
    row, settings = await load(session)
    named = set(settings.approver_ids) | {m.user_id for m in settings.members}
    people = {**await _people(session), **(await _people(session, named) if named else {})}
    last = row.last_pick if row else {}
    active = {person.id for person in people.values() if person.is_active}
    nexts = {t: (m.user_id if (m := next_member(settings, last, t, active)) else None) for t in TERRITORIES}
    editor = people.get(row.updated_by_id) if row and row.updated_by_id else None
    return RoutingView(**settings.model_dump(), people=sorted(people.values(), key=lambda p: p.name.lower()), next_up=nexts,
                       updated_by=PersonRef(id=editor.id, name=editor.name) if editor else None, updated_at=row.updated_at if row else None)  # fmt: skip


async def save(session: AsyncSession, actor: Actor, body: RoutingSettings) -> RoutingView:
    members: dict[uuid.UUID, RoutingMember] = {}
    for member in body.members:
        members.setdefault(member.user_id, member)
    seen = set(members)
    known = await _people(session, set(body.approver_ids) | seen)
    if missing := [str(i) for i in set(body.approver_ids) | seen if i not in known]:
        raise Unprocessable(f"Pick people from the team ({len(missing)} aren't on it).")
    row = await session.get(RoutingRecord, 1) or RoutingRecord(id=1, last_pick={})
    row.approver_ids = list(dict.fromkeys(body.approver_ids))
    row.members = [m.model_dump(mode="json") for m in members.values()]
    row.default_hours = body.default_hours.model_dump()
    row.us_countries = [c for c in dict.fromkeys(" ".join(c.split()) for c in body.us_countries) if c] or list(DEFAULT_US)
    row.pickup_hours, row.escalate_hours = Decimal(str(body.pickup_hours)), Decimal(str(body.escalate_hours))
    row.pickup_rule_on = body.pickup_rule_on
    row.updated_by_id, row.updated_at = actor.user_id, datetime.now(UTC)
    session.add(row)
    await session.commit()
    return await view(session)


async def is_approver(session: AsyncSession, actor: Actor) -> bool:
    """Whoever holds "Approve inbound leads" (admins always do), and the approvers named in lead routing."""
    if actor.can("approve_leads"):
        return True
    _, settings = await load(session)
    return actor.user_id in settings.approver_ids


async def is_approver_user(session: AsyncSession, user_id: uuid.UUID, role: str | None, is_admin: bool = False) -> bool:
    """is_approver for a caller known only by id and role (the classic endpoints): admins, the approvers named in lead routing, and anyone who holds
    "Approve inbound leads" by role or personal grant."""
    if is_admin or (role or "").lower() in ADMIN_ROLES:
        return True
    _, settings = await load(session)
    if user_id in settings.approver_ids:
        return True
    cap = "approve_leads"
    grant = await session.scalar(select(UserPermissionRecord.allowed).where(UserPermissionRecord.user_id == user_id, UserPermissionRecord.capability == cap))
    return cap in resolve_person((role or "").lower(), await role_permissions(session), {cap: grant} if grant is not None else {})


async def approvers_to_tell(session: AsyncSession) -> list[uuid.UUID]:
    """Who hears that a lead is waiting: the approvers named here. With nobody named, the teammates who have
    "Approve inbound leads" by role or personally; admins can always approve, but they're told only when named."""
    _, settings = await load(session)
    if settings.approver_ids:
        return list(settings.approver_ids)
    cap = "approve_leads"
    configured = await role_permissions(session)
    grants = dict((await session.execute(
        select(UserPermissionRecord.user_id, UserPermissionRecord.allowed).where(UserPermissionRecord.capability == cap)
    )).all())  # fmt: skip
    people = (await session.execute(select(UserRecord.id, UserRecord.role).where(UserRecord.is_active.is_(True), UserRecord.role.in_(TEAM_ROLES)))).all()
    return [p.id for p in people if cap in resolve_person(p.role, configured, {cap: grants[p.id]} if p.id in grants else {})]


async def _account(session: AsyncSession, lead: InboundLeadRecord) -> AccountRecord | None:
    a = AccountRecord
    match = a.id == lead.account_id if lead.account_id else (a.domain == lead.domain if lead.domain else None)
    if match is None:
        return None
    return await session.scalar(select(a).where(match, a.deleted_at.is_(None), a.merged_into_id.is_(None)).limit(1))


async def _active(session: AsyncSession, user_id: uuid.UUID | None) -> RoutingPerson | None:
    return (await _people(session, {user_id})).get(user_id) if user_id else None


async def suggest(session: AsyncSession, lead_id: uuid.UUID, country: str | None = None) -> RoutingSuggestion:
    """Who should get a lead, and why. ``country`` is where a new company is based, when the approver says so."""
    lead = await session.get(InboundLeadRecord, lead_id)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    row, settings = await load(session)
    account = await _account(session, lead)
    if account is not None:
        for user_id, role in ((account.sdr_id, "sdr"), (account.assigned_to_id, "ae")):
            if (person := await _active(session, user_id)) and person.is_active:
                return RoutingSuggestion(assignee=person, role=role, reason="works_account", territory=territory_of(account.region, settings.us_countries),
                                         detail=f"{person.name} already works {account.name}.")  # fmt: skip
        p = ProspectRecord
        owned = (await session.execute(
            select(p.sdr_id, p.assigned_to_id).where(p.company_id == account.id, or_(p.sdr_id.is_not(None), p.assigned_to_id.is_not(None)))
            .order_by(func.coalesce(p.updated_at, p.created_at).desc()).limit(10)
        )).all()  # fmt: skip
        for sdr_id, ae_id in owned:
            for user_id, role in ((sdr_id, "sdr"), (ae_id, "ae")):
                if (person := await _active(session, user_id)) and person.is_active:
                    return RoutingSuggestion(assignee=person, role=role, reason="works_prospects", territory=territory_of(account.region, settings.us_countries),
                                             detail=f"{person.name} owns other prospects at {account.name}.")  # fmt: skip
    territory = territory_of(account.region if account is not None and account.region else country, settings.us_countries)
    if territory is None:
        return RoutingSuggestion(assignee=None, role=None, reason="needs_location", territory=None,
                                 detail="Pick where the company is based: routing goes by the account's country, not the contact's.")  # fmt: skip
    turn = await _people(session, {m.user_id for m in pool(settings, territory)})
    member = next_member(settings, row.last_pick if row else {}, territory, {i for i, p in turn.items() if p.is_active})
    person = turn.get(member.user_id) if member else None
    if person is None:
        return RoutingSuggestion(assignee=None, role=None, reason="no_rotation", territory=territory,
                                 detail=f"Nobody is in the rotation for accounts {TERRITORY_LABELS[territory]}. Pick someone, or set the rotation in Settings → Lead routing.")  # fmt: skip
    return RoutingSuggestion(assignee=person, role="ae" if person.role == "ae" else "sdr", reason="rotation", territory=territory,
                             detail=f"Next in the rotation for accounts {TERRITORY_LABELS[territory]}.")  # fmt: skip


async def record_pick(session: AsyncSession, user_id: uuid.UUID, territory: str) -> None:
    """The rotation moves past whoever got the lead, when they're in that territory's turn (the caller commits)."""
    row, settings = await load(session)
    if territory not in TERRITORIES or user_id not in {m.user_id for m in pool(settings, territory)}:
        return
    row = row or RoutingRecord(id=1, last_pick={})
    row.last_pick = {**(row.last_pick or {}), territory: str(user_id)}
    session.add(row)
