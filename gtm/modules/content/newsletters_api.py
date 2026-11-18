"""Newsletters (row 18): each newsletter is a content sequence of kind newsletter, and an admin gives it its own Brevo list and sender here. Empty values fall back to the Brevo slot's.

Name, rhythm, owner and approver are edited where sequences are edited today; a new newsletter is made from the Newsletter template there. This sets delivery only: nothing is sent or scheduled, and the slot stays as it is.
"""
from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.content import service
from gtm.modules.content.tool_publish_models import NewsletterRecord as Newsletter
from gtm.modules.content_sequences import service as sequences
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["content"])  # included by gtm.modules.content.tool_publish_api
_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


class NewsletterDelivery(BaseModel):
    list_id: int | None = Field(None, ge=1, description="The Brevo list's number. Empty: the Brevo slot's list.")
    sender_name: str | None = Field(None, max_length=200)
    sender_email: str | None = Field(None, max_length=320)
    reply_to: str | None = Field(None, max_length=320)
    test_addresses: list[str] = Field(default_factory=list, description="Internal addresses Send test goes to. Empty: the slot's.")
    reply_mailbox: str | None = Field(None, max_length=320)


class NewsletterItem(BaseModel):
    sequence_id: uuid.UUID
    name: str
    rhythm: str
    interval_days: int | None
    status: str
    delivery: NewsletterDelivery = Field(description="Empty values mean the Brevo slot's value is used.")


def _delivery(row: Newsletter | None) -> NewsletterDelivery:
    if row is None:
        return NewsletterDelivery()
    return NewsletterDelivery(list_id=row.list_id, sender_name=row.sender_name, sender_email=row.sender_email, reply_to=row.reply_to, test_addresses=list(row.test_addresses or []), reply_mailbox=row.reply_mailbox)


def _item(seq: Sequence, row: Newsletter | None) -> NewsletterItem:
    return NewsletterItem(sequence_id=seq.id, name=seq.name, rhythm=seq.rhythm, interval_days=seq.interval_days, status=seq.status, delivery=_delivery(row))


@router.get("/publish-slots/newsletters", response_model=list[NewsletterItem])
async def list_content_newsletters(session: DbSession, actor: CurrentActor) -> list[NewsletterItem]:
    """Every newsletter (a content sequence of kind newsletter) with its own delivery settings, if it has any."""
    service.require_marketing(actor)
    seqs = (await session.scalars(select(Sequence).where(Sequence.piece_kind == "newsletter").order_by(Sequence.name))).all()
    rows = {r.sequence_id: r for r in (await session.scalars(select(Newsletter))).all()}
    return [_item(s, rows.get(s.id)) for s in seqs]


def _clean(value: str | None, what: str, *, email: bool = False) -> str | None:
    text = (value or "").strip() or None
    if text and email and not _EMAIL.match(text):
        raise Unprocessable(f"{what} must be one email address.")
    return text


def _checked(body: NewsletterDelivery) -> dict[str, Any]:
    """The delivery values trimmed and validated (single email addresses, empty = None)."""
    tests = [a.strip() for a in body.test_addresses if a.strip()]
    for address in tests:
        _clean(address, "A test address", email=True)
    return {
        "list_id": body.list_id, "sender_name": _clean(body.sender_name, "The sender's name"), "sender_email": _clean(body.sender_email, "The sender's address", email=True),
        "reply_to": _clean(body.reply_to, "The reply-to address", email=True), "test_addresses": list(dict.fromkeys(tests)), "reply_mailbox": _clean(body.reply_mailbox, "The reply mailbox", email=True),
    }  # fmt: skip


def _apply(row: Newsletter, values: dict[str, Any]) -> None:
    for name, value in values.items():
        setattr(row, name, value)
    row.updated_at = utc_now_naive()


@router.put("/publish-slots/newsletters/{sequence_id}", response_model=NewsletterItem)
async def change_content_newsletter(sequence_id: uuid.UUID, body: NewsletterDelivery, session: DbSession, actor: CurrentActor) -> NewsletterItem:
    """Admins only: set a newsletter's own Brevo list and sender. An empty value clears it, so the Brevo slot's value is used."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes a newsletter's delivery.")
    seq = await sequences.get(session, sequence_id)
    if seq.piece_kind != "newsletter":
        raise Unprocessable("That sequence is not a newsletter.")
    delivery = _checked(body)
    row = await session.scalar(select(Newsletter).where(Newsletter.sequence_id == sequence_id))
    if row is None:
        row = Newsletter(sequence_id=sequence_id, created_by_id=actor.user_id)
        session.add(row)
    _apply(row, delivery)
    await session.commit()
    return _item(seq, row)


class NewsletterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="The newsletter's name, e.g. The Beacon Bulletin.")
    cadence: Literal["weekly", "fortnightly", "monthly", "custom"]
    interval_days: int | None = Field(None, ge=1, le=365, description="Custom cadence only: days between issues.")
    start_date: date = Field(description="The first issue's period starts here; later ones follow the cadence.")
    channel: str = Field(min_length=1, max_length=120, description="The plan channel (the Newsletter template's plan_channels).")
    program: str | None = Field(None, max_length=80)
    owner_id: uuid.UUID | None = Field(None, description="The plan channel's owner when left out, else you.")
    approver_id: uuid.UUID | None = Field(None, description="The head-of-marketing seat when left out.")
    delivery: NewsletterDelivery = Field(default_factory=NewsletterDelivery)


@router.post("/publish-slots/newsletters", response_model=NewsletterItem, status_code=201)
async def create_content_newsletter(body: NewsletterCreate, session: DbSession, actor: CurrentActor) -> NewsletterItem:
    """Admins only: make a newsletter in one step: a DRAFT sequence from the Newsletter template (name, cadence, owner, approver) and its own Brevo list and sender. Nothing is sent or scheduled and the Brevo slot is not touched."""
    from gtm.modules.content_sequence_templates import api as templates_api  # lazy: that module imports the content package

    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin adds a newsletter.")
    cadence = {"weekly": ("weekly", None), "fortnightly": ("custom", 14), "monthly": ("monthly", None), "custom": ("custom", body.interval_days)}[body.cadence]
    if body.cadence == "custom" and not body.interval_days:
        raise Unprocessable("A custom cadence needs the number of days between issues.")
    sequences.check_rhythm(*cadence)
    delivery = _checked(body.delivery)
    await sequences.check_people(session, body.owner_id, body.approver_id)
    made = await templates_api.create_content_sequence_from_template(
        "newsletter", templates_api.ContentTemplateCreate(channel=body.channel, program=body.program, start_date=body.start_date, name=body.name, owner_id=body.owner_id), session, actor
    )
    seq = await sequences.get(session, made.id)
    seq.rhythm, seq.interval_days = cadence
    if body.approver_id:
        seq.approver_id = body.approver_id
    row = await session.scalar(select(Newsletter).where(Newsletter.sequence_id == seq.id))
    if row is None:
        row = Newsletter(sequence_id=seq.id, created_by_id=actor.user_id)
        session.add(row)
    _apply(row, delivery)
    await session.commit()
    return _item(seq, row)
