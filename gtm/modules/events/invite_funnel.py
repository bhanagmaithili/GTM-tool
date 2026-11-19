"""Event invites, read side: how far the people invited to an event have got, and the personal-invite tasks the deal owners were given.

Reads only. Nothing is sent, made or changed here. A stage with no source says so (``count`` is null with a note) instead of showing 0: a zero would say "nobody", and here
the truth is "not read here yet".
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo as accounts_repo
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.partner_only import in_this_workspace
from gtm.modules.events import accounts_invites as invites_of
from gtm.modules.events import fireside
from gtm.modules.events.accounts_match import user_names
from gtm.modules.events.during_models import EventGuestRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing.names import root_domain
from gtm.platform import workspace
from gtm.platform.domains import domain_of, is_personal_mail
from gtm.platform.schemas import PersonRef

NOT_READ = "Not read here yet."


class FunnelStage(BaseModel):
    key: str
    label: str
    count: int | None = Field(None, description="Null when nothing here reads this stage yet; never 0 for 'unknown'.")
    note: str | None = None


class InviteTaskRow(BaseModel):
    account_id: uuid.UUID | None
    account_name: str
    owner: PersonRef | None
    status: str


class RegisteredRow(BaseModel):
    """One sign-up through the event's form: no person's name and no full address, only the work-email DOMAIN, the date, and the account that domain belongs to (never guessed: a personal address is 'personal_email' and shows no domain)."""

    domain: str | None = None
    signed_up: date | None = None
    match: str = Field(
        description="account (an account has this domain), not_matched (a work domain no account has) or personal_email (a personal mailbox, not matched)."
    )
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    tier_1: bool = False


class InviteFunnel(BaseModel):
    event_id: uuid.UUID
    stages: list[FunnelStage]
    personal_invites: list[InviteTaskRow]
    registered: list[RegisteredRow] = []
    note: str = "Read only. Nothing is sent from this page."


async def _registered(session: AsyncSession, event_id: uuid.UUID) -> tuple[bool, list[RegisteredRow]]:
    """The event's sign-ups (its Framer form, kept in event_signups), each matched to an account by the email's domain. Reads only. (form set or anyone signed up, rows)."""
    signups = await fireside.signups(session, event_id)
    has_form = bool(await fireside.form_of(session, event_id))
    domains = {s.id: ("" if is_personal_mail(s.email) else root_domain(domain_of(s.email))) for s in signups}
    found = await accounts_repo.find_by_domains(session, [d for d in domains.values() if d])
    if found:  # only accounts this workspace works: a partner-only company never shows to Sales/Marketing, nor a Sales one in Partnerships
        mine = set((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(set(found.values())), in_this_workspace(AccountRecord.id)))).all())
        found = {domain: account_id for domain, account_id in found.items() if account_id in mine}
    info = (
        {
            a.id: (a.name, a.abm_tier == "tier_1")
            for a in (
                await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(set(found.values()))))
            ).all()
        }
        if found
        else {}
    )
    rows = []
    for s in signups:
        domain = domains[s.id]
        account = found.get(domain) if domain else None
        name, tier1 = info.get(account, (None, False)) if account else (None, False)
        match = "account" if account else "personal_email" if is_personal_mail(s.email) else "not_matched"
        rows.append(
            RegisteredRow(
                domain=domain or None,
                signed_up=s.created_at.date() if s.created_at else None,
                match=match,
                account_id=account,
                account_name=name,
                tier_1=tier1,
            )
        )
    return has_form or bool(signups), rows


async def _stages(
    session: AsyncSession, event_id: uuid.UUID, registered: tuple[bool, list[RegisteredRow]]
) -> list[FunnelStage]:
    mine = (EnrollmentRecord.event_id == event_id) & workspace.mine(EnrollmentRecord.workspace, session)
    invited = await session.scalar(select(func.count(func.distinct(EnrollmentRecord.contact_id))).where(mine)) or 0
    replied = (
        await session.scalar(
            select(func.count(func.distinct(EnrollmentRecord.contact_id))).where(
                mine, EnrollmentRecord.replied_at.is_not(None)
            )
        )
        or 0
    )
    guests = (
        await session.execute(
            select(func.count(), func.count().filter(EventGuestRecord.attended.is_(True))).where(
                EventGuestRecord.event_id == event_id, EventGuestRecord.workspace == workspace.current(session)
            )
        )
    ).one()
    return [
        FunnelStage(
            key="invited", label="Invited", count=invited, note="People put in a sequence from this event's page."
        ),
        FunnelStage(
            key="responded",
            label="Replied",
            count=replied,
            note="Of those, people whose reply the sequence has recorded.",
        ),
        _registered_stage(registered),
        FunnelStage(
            key="attended",
            label="Attended",
            count=guests[1] if guests[0] else None,
            note="Expected guests marked attended on the day." if guests[0] else NOT_READ + " No guests recorded.",
        ),
    ]


def _registered_stage(registered: tuple[bool, list[RegisteredRow]]) -> FunnelStage:
    connected, rows = registered
    if not connected:
        return FunnelStage(
            key="registered",
            label="Registered",
            note=NOT_READ + " This event has no sign-up form, and nobody has signed up.",
        )
    matched = sum(1 for r in rows if r.match == "account")
    personal = sum(1 for r in rows if r.match == "personal_email")
    not_matched = len(rows) - matched - personal
    return FunnelStage(
        key="registered",
        label="Registered",
        count=len(rows),
        note=f"People who signed up through the event's form: {matched} matched to an account by their work email domain, {not_matched} not matched, {personal} personal address (never matched).",
    )


async def _invite_tasks(session: AsyncSession, event_id: uuid.UUID) -> list[InviteTaskRow]:
    like = f"{invites_of.KEY_PREFIX}:{event_id}:%"
    rows: list[Any] = (
        await session.execute(
            select(task_table.c.action_payload, task_table.c.assigned_to_id, task_table.c.status)
            .where(task_table.c.system_key.like(like), workspace.mine(task_table.c.workspace, session))
            .order_by(task_table.c.created_at)
        )
    ).all()
    ids = {
        uuid.UUID(r.action_payload["account_id"])
        for r in rows
        if r.action_payload and r.action_payload.get("account_id")
    }
    names = (
        dict(
            (await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(ids))))
            .tuples()
            .all()
        )
        if ids
        else {}
    )
    people = await user_names(session, {r.assigned_to_id for r in rows})
    out = []
    for r in rows:
        account = (
            uuid.UUID(r.action_payload["account_id"])
            if r.action_payload and r.action_payload.get("account_id")
            else None
        )
        owner = (
            PersonRef(id=r.assigned_to_id, name=people.get(r.assigned_to_id, "Someone")) if r.assigned_to_id else None
        )
        out.append(
            InviteTaskRow(
                account_id=account, account_name=names.get(account, "An account"), owner=owner, status=r.status
            )
        )
    return out


async def read(session: AsyncSession, event_id: uuid.UUID) -> InviteFunnel:
    registered = await _registered(session, event_id)
    return InviteFunnel(
        event_id=event_id,
        stages=await _stages(session, event_id, registered),
        personal_invites=await _invite_tasks(session, event_id),
        registered=registered[1],
    )
