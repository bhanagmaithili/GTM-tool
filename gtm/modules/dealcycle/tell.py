"""Telling people. The spec's "DM": the bell, plus an email through Settings → Notifications, as the CRM has no Google Chat app that can message someone directly."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, column, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import chat_card
from gtm.modules.deals.models import DealRecord
from gtm.modules.notifications import events, service
from gtm.modules.notifications.vocabulary import DEAL_ESCALATION, DEAL_HIGHLIGHTS, DEAL_NUDGE
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

_bell = table(
    "notifications", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("dedup_key", String), column("dismissed_at", DateTime), column("created_at", DateTime), column("updated_at", DateTime),
    column("workspace", String),
)  # fmt: skip


def deal_url(deal_id: uuid.UUID) -> str:
    return events.crm_url(f"/deals/{deal_id}")


def meeting_url(meeting_id: uuid.UUID | str) -> str:
    return events.crm_url(f"/meetings/{meeting_id}")


async def bell(session: AsyncSession, user_id: uuid.UUID | None, kind: str, title: str, body: str, deal_id: uuid.UUID | None, now: datetime, *, dedupe: str | None = None, meeting_id: uuid.UUID | str | None = None, side: str | None = None, url: str | None = None) -> bool:
    if user_id is None:
        return False
    if dedupe and await session.scalar(select(_bell.c.id).where(_bell.c.user_id == user_id, _bell.c.dedup_key == dedupe).limit(1)):
        return False
    payload: dict[str, Any] = {"deal_id": str(deal_id)} if deal_id else {}
    if meeting_id:
        payload["meeting_id"] = str(meeting_id)
    if url:  # where the bell opens, when it isn't a deal or a meeting (the inbox takes a path that starts with one slash)
        payload["url"] = url
    # A partner deal's bell is Partnerships' (46.4), whichever workspace the job runs in.
    of = await session.scalar(select(DealRecord.workspace).where(DealRecord.id == deal_id).execution_options(**workspace.ALL_WORKSPACES)) if deal_id else None
    await session.execute(_bell.insert().values(
        id=uuid.uuid4(), user_id=user_id, type=kind, title=title[:300], body=body, action_payload=payload, dedup_key=dedupe, created_at=now, updated_at=now, workspace=of or side or workspace.current(session),
    ))  # fmt: skip
    return True


async def clear_bells(session: AsyncSession, dedupe_starts: str, now: datetime, *, keep_ending: str | None = None) -> None:
    """They needn't look any more. An email that's gone has gone. ``keep_ending`` spares the ones whose key ends so (today's)."""
    found = update(_bell).where(_bell.c.dedup_key.startswith(dedupe_starts, autoescape=True), _bell.c.dismissed_at.is_(None))
    if keep_ending:
        found = found.where(~_bell.c.dedup_key.endswith(keep_ending, autoescape=True))
    await session.execute(found.values(dismissed_at=now, updated_at=now))


async def nudge(session: AsyncSession, user_id: uuid.UUID | None, kind: str, title: str, body: str, deal: DealRecord | None, now: datetime, *, dedupe: str, path: str | None = None) -> None:
    """To one person: the bell, and an email. Nothing doubles up if it's asked for twice. ``path`` is where the email's link goes, when not the deal itself."""
    if user_id is None:
        return
    deal_id = deal.id if deal is not None else None
    if not await bell(session, user_id, kind, title, body, deal_id, now, dedupe=dedupe):
        return
    url = events.crm_url(path) if path else deal_url(deal_id) if deal_id else events.crm_url("/review-send")
    await service.emit(session, DEAL_NUDGE, {"owner": await events.person_of(session, user_id), "deal_id": str(deal_id) if deal_id else None, "dedupe": f"{dedupe}:{user_id}", "tokens": {"title": title, "body": body, "url": url}}, now)


async def escalate(session: AsyncSession, email: str | None, deal: DealRecord, body: str, now: datetime, *, dedupe: str) -> int:
    """To John or Rakesh: email through the rule, and the bell if they've an account."""
    if not email:
        return 0
    person = await session.scalar(select(UserRecord).where(UserRecord.email == email).limit(1))
    if person is not None:
        await bell(session, person.id, "deal_cycle_reminder", f"Escalation: {deal.name}", body, deal.id, now, dedupe=dedupe)
    return await service.emit(session, DEAL_ESCALATION, {"owner": {"email": email, "name": person.name if person else email, "role": "ae"}, "deal_id": str(deal.id), "dedupe": dedupe, "tokens": {"deal": deal.name, "body": body, "url": deal_url(deal.id)}}, now)


async def highlights(session: AsyncSession, deal: DealRecord, meeting_title: str, text: str, now: datetime, *, dedupe: str, meeting_id: uuid.UUID | str | None = None) -> int:
    """The short card, to the AE and the AE daily briefing space (spec 33.2), linking to the meeting's page with the full brief. A deal moved to Demo scheduled before any invite has only the deal to link to."""
    url = meeting_url(meeting_id) if meeting_id else deal_url(deal.id)
    return await service.emit(session, DEAL_HIGHLIGHTS, {"owner": await events.person_of(session, deal.assigned_to_id), "deal_id": str(deal.id), "dedupe": dedupe, "tokens": {"highlights": text, "meeting": meeting_title, "url": url}, "chat_tokens": {"highlights": chat_card.for_chat(text)}, "email_tokens": {"highlights": chat_card.for_email(text)}}, now)
