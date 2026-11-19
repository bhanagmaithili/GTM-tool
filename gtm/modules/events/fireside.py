"""Fireside events (D43): who to invite from the customers who gave a permission and the Tier 1 accounts, and who signed up through the event's Framer form.

Read only apart from the sign-up rows. Nothing is sent: an invite is a person's decision, made from the list.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.events.fireside_models import EventSignupRecord as Signup
from gtm.modules.events.fireside_schemas import FiresideAccount, FiresideChampion, FiresideChampions
from gtm.modules.intake.models import WebsiteFormRecord
from gtm.platform.errors import NotFound, Unprocessable

_accounts = table("companies", column("id", UUID), column("name", String), column("abm_tier", String), column("deleted_at"))
_people = table("contacts", column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String), column("title", String), column("email", String), column("buying_role", String))

TAB = "fireside"
FORMAT = "fireside chat"


def has_tab(event: Any, actor: Any) -> bool:
    """The Fireside tab shows on a roundtable whose format label is Fireside chat, to the Marketing and Events teams only (the same gate as the reads behind it)."""
    if getattr(event, "type", None) != "roundtable" or (getattr(event, "format", None) or "").strip().lower() != FORMAT:
        return False
    return bool(actor.can("marketing_workspace") or actor.can("manage_events"))


NOTE = "Customers who gave a granted, unexpired permission, and Tier 1 accounts. Champions are the people marked as champion on the account. Nothing is sent from here."


async def champions(session: AsyncSession, event_id: uuid.UUID, today: date | None = None) -> FiresideChampions:
    day = today or permissions.today()
    why: dict[uuid.UUID, list[str]] = {}
    expires: dict[uuid.UUID, date | None] = {}
    for perm in (await session.scalars(select(Permission).where(Permission.status == "granted"))).all():
        if permissions.effective(perm, day) != "granted":
            continue
        why.setdefault(perm.account_id, []).append(f"{perm.kind.replace('_', ' ').capitalize()} permission granted")
        if perm.expires_on and (expires.get(perm.account_id) is None or perm.expires_on < expires[perm.account_id]):
            expires[perm.account_id] = perm.expires_on
    tier1 = set(await session.scalars(select(_accounts.c.id).where(_accounts.c.abm_tier == "tier_1", _accounts.c.deleted_at.is_(None))))
    for account_id in tier1:
        why.setdefault(account_id, []).append("Tier 1")
    if not why:
        return FiresideChampions(event_id=event_id, accounts=[], note=NOTE)
    names = {i: n for i, n in (await session.execute(select(_accounts.c.id, _accounts.c.name).where(_accounts.c.id.in_(why), _accounts.c.deleted_at.is_(None)))).all()}
    people: dict[uuid.UUID, list[FiresideChampion]] = {}
    for pid, cid, first, last, title, email in (await session.execute(select(_people.c.id, _people.c.company_id, _people.c.first_name, _people.c.last_name, _people.c.title, _people.c.email).where(_people.c.company_id.in_(why), _people.c.buying_role == "champion").order_by(_people.c.last_name))).all():
        people.setdefault(cid, []).append(FiresideChampion(contact_id=pid, name=f"{first or ''} {last or ''}".strip(), title=title, email=email))
    rows = [FiresideAccount(account_id=i, account=names[i], why=why[i], permission_expires_on=expires.get(i), champions=people.get(i, [])) for i in why if i in names]
    rows.sort(key=lambda r: (not r.champions, r.account.lower()))  # accounts with a named champion first
    return FiresideChampions(event_id=event_id, accounts=rows, note=NOTE)


async def set_form(session: AsyncSession, event_id: uuid.UUID, form_key: str | None) -> str | None:
    """Make one website form the event's sign-up form (a form belongs to one event; the form's own lead type is untouched)."""
    key = (form_key or "").strip() or None
    for old in (await session.scalars(select(WebsiteFormRecord).where(WebsiteFormRecord.event_id == event_id))).all():
        old.event_id = None
    if key:
        form = await session.scalar(select(WebsiteFormRecord).where(WebsiteFormRecord.form_key == key))
        if form is None:
            raise NotFound("That form isn't in Settings, Website forms.")
        if form.event_id not in (None, event_id):
            raise Unprocessable("That form already registers people on another event.")
        form.event_id = event_id
    await session.flush()
    return key


async def form_of(session: AsyncSession, event_id: uuid.UUID) -> str | None:
    return await session.scalar(select(WebsiteFormRecord.form_key).where(WebsiteFormRecord.event_id == event_id))


def _clean(value: Any, limit: int) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text[:limit] or None


async def register(session: AsyncSession, event_id: uuid.UUID, lead: Any, form_key: str) -> Signup | None:
    """One sign-up per person per event (the same email again changes nothing). The lead stays a lead; this only records that they registered."""
    email = _clean(getattr(lead, "email", None), 320)
    if email and await session.scalar(select(Signup.id).where(Signup.event_id == event_id, func.lower(Signup.email) == email.lower())):
        return None
    name = " ".join(p for p in (getattr(lead, "first_name", None), getattr(lead, "last_name", None)) if p) or None
    row = Signup(event_id=event_id, lead_id=lead.id, form_key=form_key, name=_clean(name, 200), email=email, company=_clean(getattr(lead, "company_name", None), 200), title=_clean(getattr(lead, "job_title", None) or getattr(lead, "title", None), 200))
    session.add(row)
    await session.flush()
    return row


async def signups(session: AsyncSession, event_id: uuid.UUID) -> list[Signup]:
    return list((await session.scalars(select(Signup).where(Signup.event_id == event_id).order_by(Signup.created_at.desc()))).all())
