"""Inbound leads: the endpoint senders post to, the lead inbox, list imports, and the senders' keys.

Posting a lead needs an integration key, not a person's sign-in. Working the inbox (deciding what
happens to a lead, importing a list) is for admins and any role given "CRM import" in Settings →
Roles & permissions; keys are for admins.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from gtm.modules.intake import keys, service
from gtm.modules.intake.models import IntegrationKeyRecord
from gtm.modules.intake.schemas import Decision, ImportRequest, Inbox, IntakeResult, KeyCreate, KeyCreated, KeyRead, LeadBatch, LeadIn
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.picklists import PicklistOption

router = APIRouter(prefix="/intake", tags=["intake"])


def _triage(actor: Actor) -> None:
    if not actor.can("crm_import"):
        raise Forbidden("Working the lead inbox is for admins and roles given CRM import in Settings → Roles & permissions.")


def _admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only admins manage integration keys.")


@router.post("/leads", response_model=IntakeResult, status_code=202)
async def receive_leads(body: LeadBatch | LeadIn, session: DbSession, key: keys.Sender) -> IntakeResult:
    """For senders, with an integration key in X-Beacon-Key: one lead, or {"leads": [...]} with up to 100.

    Leads wait in the lead inbox until marketing accepts them; nothing is added to the CRM before that.
    A retry with the same external_id is counted once, and leads from the workspace's own domains are kept aside as tests.
    """
    if isinstance(body, LeadIn) and "leads" in (body.model_extra or {}):
        raise Unprocessable("Send at most 100 leads at a time.")
    return await service.receive(session, body.leads if isinstance(body, LeadBatch) else [body], key=key)


@router.get("/leads", response_model=Inbox)
async def get_lead_inbox(
    session: DbSession,
    _actor: CurrentActor,
    status: Literal["pending", "accepted", "rejected", "duplicate", "test", "all"] = "pending",
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Inbox:
    """The lead inbox, newest first, with the account and prospect each lead matches."""
    return await service.inbox(session, status, q, limit, offset)


@router.post("/leads/{lead_id}/decision", status_code=204)
async def decide_inbound_lead(lead_id: uuid.UUID, body: Decision, session: DbSession, actor: CurrentActor) -> Response:
    """Record what happened to a lead: accepted (with the prospect it became), rejected with a reason, a duplicate, or back to pending."""
    _triage(actor)
    await service.decide(session, actor, lead_id, body)
    return Response(status_code=204)


@router.post("/import", response_model=IntakeResult)
async def import_leads(body: ImportRequest, session: DbSession, actor: CurrentActor) -> IntakeResult:
    """An event or webinar list, mapped to lead fields in the browser, into the inbox (up to 2,000 rows)."""
    _triage(actor)
    return await service.import_rows(session, actor, body)


@router.get("/sources", response_model=list[PicklistOption])
async def get_lead_sources(session: DbSession, _actor: CurrentActor) -> list[PicklistOption]:
    """The marketing sources leads can be filed under."""
    return await service.sources(session)


@router.get("/keys", response_model=list[KeyRead])
async def list_integration_keys(session: DbSession, actor: CurrentActor) -> list[KeyRead]:
    _admin(actor)
    rows = (await session.scalars(select(IntegrationKeyRecord).order_by(IntegrationKeyRecord.revoked_at.is_not(None), IntegrationKeyRecord.created_at.desc()))).all()
    people = await service.names(session, {row.created_by_id for row in rows})
    options = await service.sources(session)
    return [KeyRead(**keys.view(row, people, options)) for row in rows]


@router.post("/keys", response_model=KeyCreated, status_code=201)
async def create_integration_key(body: KeyCreate, session: DbSession, actor: CurrentActor) -> KeyCreated:
    """A new key for a sender. The key is in this response only; keep it in the sender's settings."""
    _admin(actor)
    options = await service.sources(session)
    channel = service.serialize_channel(body.channel, options)
    if channel is None:
        raise Unprocessable("Pick one of the marketing sources, or Other or Events with a name.")
    raw, prefix, digest = keys.new_key()
    key = IntegrationKeyRecord(id=uuid.uuid4(), name=" ".join(body.name.split()), channel=channel, prefix=prefix, key_hash=digest, created_by_id=actor.user_id,
                               created_at=datetime.now(UTC))  # fmt: skip
    session.add(key)
    await session.commit()
    return KeyCreated(**keys.view(key, {actor.user_id: actor.name}, options), key=raw)


@router.delete("/keys/{key_id}", status_code=204)
async def revoke_integration_key(key_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    """Stop a key working at once. Its leads stay in the inbox."""
    _admin(actor)
    key = await session.get(IntegrationKeyRecord, key_id)
    if key is None:
        raise NotFound("That key doesn't exist.")
    key.revoked_at = key.revoked_at or datetime.now(UTC)
    await session.commit()
    return Response(status_code=204)
