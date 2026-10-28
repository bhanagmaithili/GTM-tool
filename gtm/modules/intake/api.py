"""Inbound leads: the endpoint senders post to, the lead inbox, list imports, and the senders' keys.

Posting a lead needs an integration key, not a person's sign-in. Working the inbox (deciding what
happens to a lead, importing a list) is for the approvers named in Settings → Lead routing and
admins; before any are named, any role given "CRM import" approves, as before. Routing settings
are for admins and whoever can manage the team (the sales head); keys are for admins.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from gtm.modules.intake import keys, routing, service
from gtm.modules.intake.models import IntegrationKeyRecord
from gtm.modules.intake.schemas import (
    Decision, ImportRequest, Inbox, IntakeResult, KeyCreate, KeyCreated, KeyRead, LeadBatch, LeadIn, RoutingSettings, RoutingSuggestion, RoutingView,
)  # fmt: skip
from gtm.platform import access_log
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.picklists import PicklistOption
from gtm.platform.scope import TeamOnly

router = APIRouter(prefix="/intake", tags=["intake"])


async def _triage(session: DbSession, actor: Actor) -> None:
    if not await routing.is_approver(session, actor):
        raise Forbidden("Only the lead approvers in Settings → Lead routing, and admins, work the lead inbox.")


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


@router.get("/leads", response_model=Inbox, dependencies=[TeamOnly])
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


@router.post("/leads/{lead_id}/decision", status_code=204, dependencies=[TeamOnly])
async def decide_inbound_lead(lead_id: uuid.UUID, body: Decision, session: DbSession, actor: CurrentActor) -> Response:
    """Record what happened to a lead: accepted (with the prospect it became), rejected with a reason, a duplicate, or back to pending."""
    await _triage(session, actor)
    await service.decide(session, actor, lead_id, body)
    return Response(status_code=204)


@router.post("/import", response_model=IntakeResult, dependencies=[TeamOnly])
async def import_leads(body: ImportRequest, session: DbSession, actor: CurrentActor) -> IntakeResult:
    """An event or webinar list, mapped to lead fields in the browser, into the inbox (up to 2,000 rows)."""
    await _triage(session, actor)
    return await service.import_rows(session, actor, body)


@router.get("/leads/{lead_id}/routing", response_model=RoutingSuggestion, dependencies=[TeamOnly])
async def get_lead_routing(lead_id: uuid.UUID, session: DbSession, actor: CurrentActor,
                           country: Annotated[str | None, Query(max_length=80, description="Where a new company is based.")] = None) -> RoutingSuggestion:  # fmt: skip
    """Who should get this lead and why: whoever already works its account, else the next rep in the rotation for where the account is based."""
    await _triage(session, actor)
    return await routing.suggest(session, lead_id, country)


@router.get("/routing", response_model=RoutingView, dependencies=[TeamOnly])
async def get_lead_routing_settings(session: DbSession, _actor: CurrentActor) -> RoutingView:
    """Who approves leads, the rotation and each rep's coverage and hours, and the pickup rule."""
    return await routing.view(session)


@router.put("/routing", response_model=RoutingView, dependencies=[TeamOnly])
async def save_lead_routing_settings(body: RoutingSettings, session: DbSession, actor: CurrentActor) -> RoutingView:
    """Save lead routing: admins and whoever can manage the team (the sales head)."""
    if not actor.can("manage_routing"):
        raise Forbidden("Lead routing is for admins and whoever can manage the team.")
    return await routing.save(session, actor, body)


@router.get("/sources", response_model=list[PicklistOption], dependencies=[TeamOnly])
async def get_lead_sources(session: DbSession, _actor: CurrentActor) -> list[PicklistOption]:
    """The marketing sources leads can be filed under."""
    return await service.sources(session)


@router.get("/keys", response_model=list[KeyRead], dependencies=[TeamOnly])
async def list_integration_keys(session: DbSession, actor: CurrentActor) -> list[KeyRead]:
    _admin(actor)
    rows = (await session.scalars(select(IntegrationKeyRecord).order_by(IntegrationKeyRecord.revoked_at.is_not(None), IntegrationKeyRecord.created_at.desc()))).all()
    people = await service.names(session, {row.created_by_id for row in rows})
    options = await service.sources(session)
    return [KeyRead(**keys.view(row, people, options)) for row in rows]


@router.post("/keys", response_model=KeyCreated, status_code=201, dependencies=[TeamOnly])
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
    await access_log.record(session, actor_id=actor.user_id, action="integration_key", summary=f"Created the integration key {key.name} ({prefix}…)",
                            target_type="integration_key", target_id=key.id)  # fmt: skip
    await session.commit()
    return KeyCreated(**keys.view(key, {actor.user_id: actor.name}, options), key=raw)


@router.delete("/keys/{key_id}", status_code=204, dependencies=[TeamOnly])
async def revoke_integration_key(key_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    """Stop a key working at once. Its leads stay in the inbox."""
    _admin(actor)
    key = await session.get(IntegrationKeyRecord, key_id)
    if key is None:
        raise NotFound("That key doesn't exist.")
    key.revoked_at = key.revoked_at or datetime.now(UTC)
    await access_log.record(session, actor_id=actor.user_id, action="integration_key", summary=f"Revoked the integration key {key.name} ({key.prefix}…)",
                            target_type="integration_key", target_id=key.id)  # fmt: skip
    await session.commit()
    return Response(status_code=204)
