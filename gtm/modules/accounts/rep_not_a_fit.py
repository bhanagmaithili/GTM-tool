"""A rep marking a whole account Not a fit (P0, 4 Nov), and Annie deciding what happens to it.

The rep's call parks the account as any Not a fit does (not_a_fit.mark): its people are rejected and their steps held at
send time, and no campaign is ended (Rakesh's standing rule: a rep stops campaigns only through Pause, which Annie reviews). The account
then waits in Annie's "Marked not a fit by reps": Reassign undoes the Not a fit and gives it new owners, who are told; Drop
keeps it Not a fit and clears its owners. An account with a live deal isn't marked: someone is working it.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, String, Text, select, text
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts import handover, not_a_fit, nudge
from gtm.modules.accounts.lifecycle import has_open_deal
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.suggest import suggester
from gtm.modules.prospects.deciders import reviews_sales
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

REASSIGNED, DROPPED = "reassigned", "dropped"
_CLEAR_OWNERS = text("UPDATE companies SET assigned_to_id = NULL, assigned_rep = NULL, assigned_rep_name = NULL, assigned_rep_email = NULL, sdr_id = NULL, sdr_name = NULL, sdr_email = NULL, sdr_assigned_at = NULL, updated_at = :now WHERE id = :company")
_CLEAR_AE = text("UPDATE contacts SET assigned_to_id = NULL, assigned_rep_email = NULL, updated_at = :now WHERE company_id = :company AND assigned_to_id = :owner")
_CLEAR_SDR = text("UPDATE contacts SET sdr_id = NULL, sdr_name = NULL, updated_at = :now WHERE company_id = :company AND sdr_id = :owner")


class RepNotAFitRecord(Base):
    __tablename__ = "rep_not_a_fit"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    not_a_fit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account_not_a_fit.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(Text)
    by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    was_ae_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    was_sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    decision: Mapped[str | None] = mapped_column(String(16))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class RepNotAFitIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class Marked(BaseModel):
    prospects_rejected: int


class RepNotAFitPreview(BaseModel):
    """What marking the whole account would touch, for the rep's confirmation."""

    people: int = Field(description="Prospects it would reject (the ones not rejected already).")
    in_instantly: int = Field(description="Of its prospects, those pushed to Instantly, who come out of it too.")


class RepNotAFitItem(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company: str
    domain: str | None
    reason: str
    marked_by: str | None
    marked_at: datetime
    prospects_rejected: int
    was_ae: str | None = Field(description="The AE when it was marked; '(left)' after a name means they've left.")
    was_sdr: str | None
    suggested_ae: PersonRef | None
    suggested_sdr: PersonRef | None


class ReassignIn(BaseModel):
    ae_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None


class Reassigned(BaseModel):
    prospects_back: int
    prospects_moved: int
    told: list[str]


def may_mark(actor: Actor, account: AccountRecord) -> bool:
    """The account's own AE or SDR, Annie, or an admin."""
    return not actor.impersonated_by and (reviews_sales(actor) or actor.user_id in (account.assigned_to_id, account.sdr_id))


class RepNotAFitManyIn(RepNotAFitIn):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


async def mark_many(session, actor: Actor, body: RepNotAFitManyIn, now: datetime) -> not_a_fit.NotAFitResult:
    """The Accounts list's "Mark not fit": each account as if marked on its own. One that can't be is named, with why."""
    result = not_a_fit.NotAFitResult(changed=0, prospects_rejected=0)
    for company_id in dict.fromkeys(body.ids):
        name = await session.scalar(select(AccountRecord.name).where(AccountRecord.id == company_id)) or "An account"
        try:
            marked = await mark(session, actor, company_id, RepNotAFitIn(reason=body.reason), now)
        except (Conflict, Forbidden, NotFound, Unprocessable) as refused:
            await session.rollback()
            result.skipped.append(not_a_fit.Skipped(company=name, reason=refused.detail or str(refused)))
            continue
        result.changed += 1
        result.prospects_rejected += marked.prospects_rejected
    return result


async def mark(session, actor: Actor, company_id: uuid.UUID, body: RepNotAFitIn, now: datetime) -> Marked:
    account = await session.get(AccountRecord, company_id, with_for_update=True)
    if account is None or account.deleted_at is not None:
        raise NotFound("That account isn't in the CRM.")
    if not may_mark(actor, account):
        raise Forbidden("Only the account's AE or SDR, or a reviewer, marks it Not a fit.")
    if account.account_status == not_a_fit.STATUS:
        raise Conflict("It's already Not a fit.")
    if await session.scalar(select(has_open_deal(account.id))):
        raise Unprocessable("It has a live deal. Close the deal first if it really isn't a fit.")
    reason = body.reason.strip()
    rejected = await not_a_fit.mark(session, account, reason, actor.user_id, now)
    await session.flush()
    record = await not_a_fit.open_record(session, account.id)
    session.add(RepNotAFitRecord(id=uuid.uuid4(), company_id=account.id, not_a_fit_id=record.id if record else None, reason=reason, by_id=actor.user_id,
                                 was_ae_id=account.assigned_to_id, was_sdr_id=account.sdr_id, created_at=now))  # fmt: skip
    await session.commit()
    return Marked(prospects_rejected=rejected)


_PREVIEW = text(
    "SELECT count(*) FILTER (WHERE c.prospect_status IS DISTINCT FROM 'rejected'), "
    "count(*) FILTER (WHERE c.instantly_campaign_id IS NOT NULL OR EXISTS (SELECT 1 FROM outreach_sequences o WHERE o.contact_id = c.id AND o.instantly_campaign_id IS NOT NULL)) "
    "FROM contacts c WHERE c.company_id = :company"
)


async def preview(session, actor: Actor, company_id: uuid.UUID) -> RepNotAFitPreview:
    account = await session.get(AccountRecord, company_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("That account isn't in the CRM.")
    if not may_mark(actor, account):
        raise Forbidden("Only the account's AE or SDR, or a reviewer, marks it Not a fit.")
    people, in_instantly = (await session.execute(_PREVIEW, {"company": company_id})).one()
    return RepNotAFitPreview(people=people or 0, in_instantly=in_instantly or 0)


def _require(actor: Actor) -> None:
    if not reviews_sales(actor):
        raise Forbidden("Only someone who reviews sales accounts decides these.")


async def listing(session, actor: Actor) -> list[RepNotAFitItem]:
    _require(actor)
    rows = (await session.execute(
        select(RepNotAFitRecord, AccountRecord.name, AccountRecord.domain, not_a_fit.NotAFitRecord.prospects)
        .join(AccountRecord, AccountRecord.id == RepNotAFitRecord.company_id).outerjoin(not_a_fit.NotAFitRecord, not_a_fit.NotAFitRecord.id == RepNotAFitRecord.not_a_fit_id)
        .where(RepNotAFitRecord.decided_at.is_(None), AccountRecord.deleted_at.is_(None)).order_by(RepNotAFitRecord.created_at.desc())
    )).all()  # fmt: skip
    users = {row.id: row for row in (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.is_active))).all()}

    def named(user_id: uuid.UUID | None) -> str | None:
        user = users.get(user_id) if user_id else None
        return None if user is None else user.name if user.is_active else f"{user.name} (left)"

    aes, sdrs = await suggester(session, sdr=False), await suggester(session, sdr=True)
    items = []
    for row, company, domain, prospects in rows:
        # Someone else: the rep who said it isn't a fit for them keeps out of the suggestion.
        ae = aes.pick(exclude=(row.was_ae_id, row.by_id))
        items.append(RepNotAFitItem(
            id=row.id, company_id=row.company_id, company=company, domain=domain, reason=row.reason, marked_by=named(row.by_id), marked_at=row.created_at, prospects_rejected=len(prospects or []),
            was_ae=named(row.was_ae_id), was_sdr=named(row.was_sdr_id), suggested_ae=ae, suggested_sdr=sdrs.pick(with_ae=ae.id if ae else None, exclude=(row.was_sdr_id, row.by_id)),
        ))  # fmt: skip
    return items


async def _open(session, actor: Actor, row_id: uuid.UUID) -> tuple[RepNotAFitRecord, AccountRecord]:
    _require(actor)
    row = await session.get(RepNotAFitRecord, row_id, with_for_update=True)
    if row is None or row.decided_at is not None:
        raise NotFound("That account has already been decided.")
    account = await session.get(AccountRecord, row.company_id, with_for_update=True)
    if account is None:
        raise NotFound("That account isn't in the CRM any more.")
    return row, account


def _decided(row: RepNotAFitRecord, actor: Actor, decision: str, now: datetime) -> None:
    row.decision, row.decided_by_id, row.decided_at = decision, actor.user_id, now


async def reassign(session, actor: Actor, row_id: uuid.UUID, body: ReassignIn, now: datetime) -> Reassigned:
    """Back in play with someone else: the Not a fit is undone (its people back, held steps back to their rep), and the new owners take it and are told."""
    if body.ae_id is None and body.sdr_id is None:
        raise Unprocessable("Pick a new AE, a new SDR, or both.")
    row, account = await _open(session, actor, row_id)
    ae = await handover.active_person(session, body.ae_id, sdr=False)
    sdr = await handover.active_person(session, body.sdr_id, sdr=True)
    back = await not_a_fit.undo(session, account, actor.user_id, now) if account.account_status == not_a_fit.STATUS else 0
    await session.flush()
    moved = await handover.hand_over(session, account, now, ae=ae, sdr=sdr)
    account = await session.get(AccountRecord, row.company_id)
    told = []
    for person in (ae, sdr):
        if person is not None and await nudge.send(session, person.id, account.id, f"{actor.name} gave you {account.name}", f"A rep marked it Not a fit: {row.reason}\nIt's back in play with you.", now, dedupe="assigned"):
            told.append(person.name)
    _decided(row, actor, REASSIGNED, now)
    await session.commit()
    return Reassigned(prospects_back=back, prospects_moved=moved.ae_moved + moved.sdr_moved, told=told)


async def drop(session, actor: Actor, row_id: uuid.UUID, now: datetime) -> None:
    """It stays Not a fit, off everyone's list, with the people who followed its owners."""
    row, account = await _open(session, actor, row_id)
    ae, sdr = account.assigned_to_id, account.sdr_id
    if ae:
        await session.execute(_CLEAR_AE, {"now": now, "company": account.id, "owner": ae})
    if sdr:
        await session.execute(_CLEAR_SDR, {"now": now, "company": account.id, "owner": sdr})
    await session.execute(_CLEAR_OWNERS, {"now": now, "company": account.id})
    _decided(row, actor, DROPPED, now)
    await session.commit()
    session.expire(account)
