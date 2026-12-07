"""Email replies API. Each owner sees the replies of their own emails to sort; the Marketing workspace can see everyone's. Deciding is the owner's, or a marketing admin's. Nothing here sends an email."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from gtm.modules.email_replies import brevo, service
from gtm.modules.email_replies.models import EmailReplyRecord as Reply
from gtm.modules.marketing_plan.access import MarketingAdmin, is_marketing_admin
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/email-replies", tags=["email-replies"])


class ReplyOut(BaseModel):
    id: uuid.UUID
    from_email: str
    subject: str | None
    answered_subject: str | None
    preview: str | None
    body: str | None
    received_at: datetime
    mailbox_kind: str
    owner: str | None
    mine: bool
    verdict: str
    kind: str
    label: str | None
    confidence: int | None
    basis: str | None
    labelled_by: str | None
    state: str
    reason: str | None
    note: str | None
    away_until: date | None
    lead_id: uuid.UUID | None


class ReplyList(BaseModel):
    items: list[ReplyOut]
    to_sort_mine: int
    to_sort_all: int | None = Field(None, description="Everyone's waiting replies; only for the Marketing workspace.")
    labels_changed: int
    labelled: int


class Reason(BaseModel):
    reason: str = Field(max_length=1000)


class LabelIn(BaseModel):
    label: Literal["interested", "meeting", "question", "not_now", "not_interested", "remove", "wrong_person", "unclear"]


def _sees_all(actor: Actor) -> bool:
    return is_marketing_admin(actor) or actor.can("marketing_workspace")


def _decides(actor: Actor, row: Reply) -> bool:
    return is_marketing_admin(actor) or (row.owner_id is not None and row.owner_id == actor.user_id)


async def _out(session: DbSession, rows: list[Reply], actor: Actor) -> list[ReplyOut]:
    names = {r.id: r.name for r in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({x.owner_id for x in rows if x.owner_id})))).all()} if rows else {}
    return [ReplyOut(
        id=r.id, from_email=r.from_email, subject=r.subject, answered_subject=r.answered_subject, preview=r.preview, body=r.body, received_at=r.received_at, mailbox_kind=r.mailbox_kind, owner=names.get(r.owner_id) if r.owner_id else None,
        mine=r.owner_id is not None and r.owner_id == actor.user_id, verdict=r.verdict, kind=r.kind, label=r.label, confidence=r.confidence, basis=r.basis, labelled_by=r.labelled_by, state=r.state, reason=r.reason, note=r.note, away_until=r.away_until, lead_id=r.lead_id,
    ) for r in rows]  # fmt: skip


@router.get("", response_model=ReplyList)
async def list_replies(session: DbSession, actor: CurrentActor, scope: Literal["mine", "all"] = "mine", state: Literal["to_sort", "all"] = "to_sort", limit: int = Query(200, ge=1, le=500)) -> ReplyList:
    """Replies the rules could not place (the to-sort list), or every reply read. Your own by default; the Marketing workspace can ask for all."""
    everyone = scope == "all" and _sees_all(actor)
    query = select(Reply).order_by(Reply.received_at.desc()).limit(limit)
    if not everyone:
        query = query.where(Reply.owner_id == actor.user_id)
    if state == "to_sort":
        query = query.where(Reply.state == "to_sort")
    rows = list((await session.scalars(query)).all())
    mine = int(await session.scalar(select(func.count()).select_from(Reply).where(Reply.state == "to_sort", Reply.owner_id == actor.user_id)) or 0)
    allw = int(await session.scalar(select(func.count()).select_from(Reply).where(Reply.state == "to_sort")) or 0) if _sees_all(actor) else None
    changed, total = await service.corrected(session)
    return ReplyList(items=await _out(session, rows, actor), to_sort_mine=mine, to_sort_all=allw, labels_changed=changed, labelled=total)


async def _row(session: DbSession, reply_id: uuid.UUID, actor: Actor) -> Reply:
    row = await service.get(session, reply_id)
    if not _decides(actor, row):
        raise Forbidden("A reply is sorted by the owner of the email it answered, or a marketing admin.")
    return row


@router.post("/{reply_id}/make-lead", response_model=ReplyOut)
async def make_lead(reply_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReplyOut:
    """Make a lead of this reply (or add it to the person's lead). Their score counts the reply."""
    row = await _row(session, reply_id, actor)
    await service.make_lead(session, actor, row, utc_now_naive())
    await session.commit()
    return (await _out(session, [row], actor))[0]


@router.post("/{reply_id}/not-lead", response_model=ReplyOut)
async def not_lead(reply_id: uuid.UUID, body: Reason, session: DbSession, actor: CurrentActor) -> ReplyOut:
    """This reply is not a lead. A reason is required."""
    row = await _row(session, reply_id, actor)
    await service.not_a_lead(session, actor, row, body.reason, utc_now_naive())
    await session.commit()
    return (await _out(session, [row], actor))[0]


@router.put("/{reply_id}/label", response_model=ReplyOut)
async def change_label(reply_id: uuid.UUID, body: LabelIn, session: DbSession, actor: CurrentActor) -> ReplyOut:
    """Change the label. It undoes nothing already done and sends nothing."""
    row = await _row(session, reply_id, actor)
    await service.relabel(session, actor, row, body.label, utc_now_naive())
    await session.commit()
    return (await _out(session, [row], actor))[0]



# ---- Brevo's webhook for mass emails ----
events_router = APIRouter(prefix="/email-events", tags=["email-events"])


class TokenOut(BaseModel):
    token: str
    path: str = Field(description="Where Brevo posts: add it to Brevo's marketing webhooks as this path plus ?token=<token>.")


class Ingested(BaseModel):
    logged: int
    bounced: int
    ignored: int


@events_router.post("/brevo/token", response_model=TokenOut)
async def rotate_token(session: DbSession, actor: MarketingAdmin) -> TokenOut:
    """A new secret for Brevo's webhook (marketing admins). The old one stops working; the token is shown once, here."""
    value = await brevo.token(session, rotate=True)
    await session.commit()
    return TokenOut(token=value or "", path="/api/v2/email-events/brevo")


@events_router.post("/brevo", response_model=Ingested, include_in_schema=False)
async def brevo_webhook(request: Request, session: DbSession, token: str | None = Query(None)) -> Ingested:
    """Brevo's marketing webhook. No sign-in: the secret token is the proof. Off (401) until an admin has made a token."""
    if not brevo.token_ok(await brevo.token(session), token):
        raise HTTPException(status_code=401, detail="Not allowed.")
    try:
        body = await request.json()
    except ValueError:
        return Ingested(logged=0, bounced=0, ignored=0)
    events = [e for e in (body if isinstance(body, list) else [body]) if isinstance(e, dict)][:500]
    out = await brevo.ingest(session, events, utc_now_naive())
    await session.commit()
    return Ingested(**out)
