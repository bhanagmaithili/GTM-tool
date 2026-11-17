"""Client permissions: who may do what, what makes a record valid, and the sign-off check. Nothing here sends anything; an account is only read."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import customers
from gtm.modules.advocacy import naming
from gtm.modules.advocacy.models import AdvocacySettingsRecord as Settings
from gtm.modules.advocacy.models import ClientPermissionEventRecord as Event
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.advocacy.schemas import AdvocacyCustomerRef, ClientPermission, ClientPermissionDetail, PendingChange, PermissionEvent, Signoff
from gtm.modules.marketing.tables import companies
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

FIELDS = ("status", "granted_by_name", "granted_by_title", "scope", "granted_on", "expires_on", "evidence_url", "notes")
LABELS = {"status": "status", "granted_by_name": "who agreed", "granted_by_title": "their title", "scope": "what they agreed to", "granted_on": "agreed on", "expires_on": "expires on", "evidence_url": "sign-off", "notes": "notes"}


def require_marketing(actor: Actor) -> None:
    """Every advocacy endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Advocacy records are for the Marketing team.")


def require_admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only an admin changes these rules.")


async def _as_sales(session: AsyncSession, work):
    """Customers are worked out from Sales deals, read-only: run that one read as the Sales workspace, then go back."""
    before = workspace.current(session)
    workspace.scope(session, workspace.SALES)
    try:
        return await work()
    finally:
        workspace.scope(session, before)


async def customers_of(session: AsyncSession, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    return await _as_sales(session, lambda: customers.customers_among(session, ids))


async def need_customer(session: AsyncSession, account_id: uuid.UUID) -> None:
    if account_id not in await customers_of(session, {account_id}):
        raise Unprocessable("That account isn't a customer yet: permissions are recorded for accounts with a Closed Won deal.")


def today() -> date:
    return utc_now_naive().date()


def effective(permission: Permission, now: date | None = None) -> str:
    """The status as of today: a granted permission past its end date has expired."""
    if permission.status == "granted" and permission.expires_on is not None and permission.expires_on < (now or today()):
        return "expired"
    return permission.status


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


def checked(values: dict) -> dict:
    """The record as it would stand: a granted one needs who agreed and the sign-off, and it can't end before it starts."""
    if values["status"] == "granted":
        if not values.get("granted_by_name"):
            raise Unprocessable("Say who at the customer agreed.")
        if not values.get("evidence_url"):
            raise Unprocessable("Add the sign-off: a link to the signed file or to the email.")
        values["granted_on"] = values.get("granted_on") or today()
    if values.get("granted_on") and values.get("expires_on") and values["expires_on"] < values["granted_on"]:
        raise Unprocessable("A permission can't end before it starts.")
    return values


def _ref(row: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=row.id, name=row.name) if row else None


async def _lookups(session: AsyncSession, permissions: list[Permission]) -> tuple[dict, dict]:
    accounts = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_({p.account_id for p in permissions})))).all()} if permissions else {}
    ids = {i for p in permissions for i in (p.created_by_id, p.approver_id, p.pending_by_id) if i}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return accounts, people


def _pending(p: Permission, people: dict) -> PendingChange | None:
    from gtm.modules.advocacy import change_chain  # here, not at the top: that module builds on this one

    if not p.pending:
        return None
    return PendingChange(summary=change_chain.waiting_summary(p) or "", proposed_by=_ref(people.get(p.pending_by_id)), proposed_at=p.pending_at, approver=_ref(people.get(p.approver_id)), step=change_chain.step_text(p))


async def items(session: AsyncSession, permissions: list[Permission]) -> list[ClientPermission]:
    accounts, people = await _lookups(session, permissions)
    named = await naming.read(session, {p.account_id for p in permissions}) if workspace.current(session) == workspace.MARKETING else {}
    return [ClientPermission(
        id=p.id, account=AdvocacyCustomerRef(id=p.account_id, name=accounts.get(p.account_id, "An account")), kind=p.kind, status=effective(p), recorded_status=p.status,
        granted_by_name=p.granted_by_name, granted_by_title=p.granted_by_title, scope=p.scope, granted_on=p.granted_on, expires_on=p.expires_on, evidence_url=p.evidence_url,
        notes=p.notes, created_by=_ref(people.get(p.created_by_id)), created_at=p.created_at, updated_at=p.updated_at, pending=_pending(p, people), naming=named.get(p.account_id, (None, None))[0], naming_name=named.get(p.account_id, (None, None))[1]) for p in permissions]  # fmt: skip


async def detail(session: AsyncSession, permission: Permission) -> ClientPermissionDetail:
    rows = (await session.scalars(select(Event).where(Event.permission_id == permission.id).order_by(Event.created_at, Event.id))).all()
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({e.by_id for e in rows if e.by_id})))).all()} if rows else {}
    events = [PermissionEvent(id=e.id, kind=e.kind, by=_ref(people.get(e.by_id)), body=e.body, created_at=e.created_at) for e in rows]
    return ClientPermissionDetail(**(await items(session, [permission]))[0].model_dump(), events=events)


async def get(session: AsyncSession, permission_id: uuid.UUID) -> Permission:
    permission = await session.get(Permission, permission_id)
    if permission is None:
        raise NotFound("That permission doesn't exist.")
    return permission


def log(session: AsyncSession, permission: Permission, actor: Actor, kind: str, body: str | None = None) -> None:
    session.add(Event(permission_id=permission.id, kind=kind, by_id=actor.user_id, body=body, created_at=utc_now_naive()))
    permission.updated_at = utc_now_naive()


def describe(old: dict, new: dict) -> str | None:
    """'status: requested -> granted; sign-off: (none) -> https://...' for what changed, None when nothing did."""
    shown = lambda v: str(v) if v not in (None, "") else "(none)"  # noqa: E731
    parts = [f"{LABELS[f]}: {shown(old[f])} -> {shown(new[f])}" for f in FIELDS if old[f] != new[f]]
    return "; ".join(parts) or None


async def settings(session: AsyncSession) -> Settings:
    row = await session.get(Settings, 1)
    if row is None:
        row = Settings(id=1, case_study_needs_signoff=True, ask_cooldown_days=90)
        session.add(row)
        await session.flush()
    return row


async def signoff(session: AsyncSession, account_id: uuid.UUID, kind: str = "case_study") -> Signoff:
    """Is this customer's sign-off for this use on record today? Content approval asks this before approving a case study."""
    if kind == "case_study" and not (await settings(session)).case_study_needs_signoff:
        return Signoff(ok=True, reason="Sign-off isn't required (an admin turned the rule off).")
    rows = (await session.scalars(select(Permission).where(Permission.account_id == account_id, Permission.kind == kind).order_by(Permission.updated_at.desc()))).all()
    for p in rows:
        if effective(p) == "granted" and p.evidence_url:
            return Signoff(ok=True, permission_id=p.id)
    latest = rows[0] if rows else None
    why = {None: "No sign-off is recorded for this customer.", "expired": "The recorded sign-off has expired.", "declined": "The customer declined.", "withdrawn": "The customer withdrew it.", "requested": "The sign-off was asked for but isn't in yet."}
    return Signoff(ok=False, reason=why.get(effective(latest) if latest else None, "No valid sign-off is recorded for this customer."))
