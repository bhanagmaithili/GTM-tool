"""Signado's webhook call, as it arrives (spec 14.4): who sent it, what it is, and every delivery kept as received.

Signado signs each payload with HMAC-SHA256 in an ``x-signado-signature`` header and can't send headers of its own, so the signature is the check.
Its exact encoding isn't documented: hex or base64, with or without ``sha256=``, are all accepted. The old shared-secret header still works.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta
from typing import Any, NamedTuple

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.watchtower import signado
from gtm.modules.watchtower.models import SignadoDeliveryRecord
from gtm.platform.config import get_settings

SIGNATURE = "x-signado-signature"
OLD_HEADER = "x-beacon-webhook-secret"
KEEP_FOR = timedelta(days=90)
CAMPAIGN, BATCH, MANUAL = "campaign_generated", "warm_leads_batch_ready", "warm_leads_sent_manually"
LEAD_EVENTS = (BATCH, MANUAL)
GOOD = ("signature", "secret_header")
# Never kept: anything that proves who's calling.
_SECRET_HEADERS = {SIGNATURE, OLD_HEADER, "authorization", "cookie"}
_EVENT_KEYS = ("event", "event_type", "eventType", "event_name", "type", "trigger", "topic")


class Received(NamedTuple):
    status: int
    result: dict[str, Any]


def verify(raw: bytes, given: str | None, secret: str | None) -> bool:
    """The body signed with our secret. Constant-time, whichever encoding Signado uses."""
    if not secret or not given:
        return False
    value = given.strip()
    if value.lower().startswith("sha256="):
        value = value[7:]
    digest = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
    expected = (digest.hex(), base64.b64encode(digest).decode(), base64.urlsafe_b64encode(digest).decode())
    return any(hmac.compare_digest(candidate.encode(), (value.lower() if index == 0 else value).encode()) for index, candidate in enumerate(expected))


def event_of(body: Any) -> str | None:
    """What kind of call it is, read generously. None when it doesn't say, which is taken as leads."""
    if not isinstance(body, dict):
        return None
    key = next((key for key in _EVENT_KEYS if isinstance(body.get(key), str) and body[key].strip()), None)
    if key is None:
        return None
    words = str(body[key]).lower().replace(".", "_").replace("-", "_").replace(" ", "_")
    if "campaign" in words:
        return CAMPAIGN
    if "manual" in words:
        return MANUAL
    if "warm" in words or "batch" in words or "lead" in words:
        return BATCH
    # A lead's own "type" (comment, post) isn't an event: only a key that names one makes it something new.
    return None if key in ("type", "trigger", "topic") else words[:40]


def _kept_headers(headers: dict[str, str]) -> dict[str, str]:
    return {key.lower(): value[:500] for key, value in headers.items() if key.lower() not in _SECRET_HEADERS}


def _who(raw: bytes, headers: dict[str, str]) -> str:
    lowered = {key.lower(): value for key, value in headers.items()}
    secret = get_settings().signado_webhook_secret
    if lowered.get(SIGNATURE):
        return "signature" if verify(raw, lowered[SIGNATURE], secret) else "bad_signature"
    return "secret_header" if signado.authorized(lowered.get(OLD_HEADER)) else "no_signature"


async def receive(session: AsyncSession, raw: bytes, headers: dict[str, str], now: datetime) -> Received:
    """Keep it, then take in its leads. A refused call keeps its headers and size, never its body. Anything that isn't leads is kept and answered 200."""
    who = _who(raw, headers)
    row = SignadoDeliveryRecord(received_at=now, verified=who, headers=_kept_headers(headers), size=len(raw))
    session.add(row)
    await session.execute(delete(SignadoDeliveryRecord).where(SignadoDeliveryRecord.received_at < now - KEEP_FOR))
    if who not in GOOD:
        row.error = "The signature didn't match our secret." if who == "bad_signature" else "No signature."
        await session.commit()
        return Received(401, {"detail": "The webhook signature is missing or wrong."})
    try:
        body = json.loads(raw or b"null")
    except ValueError:
        row.body_text, row.error = raw.decode(errors="replace")[:100_000], "Not JSON."
        await session.commit()
        return Received(200, {"received": 0, "stored": 0})
    row.body, row.event = body, event_of(body)
    if row.event is not None and row.event not in LEAD_EVENTS:
        # A campaign, or something new: kept as it came, with nothing else done.
        await session.commit()
        return Received(200, {"event": row.event, "received": 0, "stored": 0})
    await session.flush()
    tally = await signado.take_in(session, body, now, commit=False)
    apply_tally(row, tally)
    await session.commit()
    return Received(200, {"event": row.event, **tally})


def apply_tally(row: SignadoDeliveryRecord, tally: dict[str, int]) -> None:
    row.leads, row.stored, row.duplicates, row.needs_mapping, row.candidates = tally["received"], tally["stored"], tally["duplicates"], tally["needs_mapping"], tally["candidates"]


class Status(NamedTuple):
    last_at: datetime | None
    stored_30d: int
    problem: str | None


async def status(session: AsyncSession, now: datetime) -> Status:
    """For Settings: when the last call came, what's been stored lately, and what went wrong with the last one."""
    last = await session.scalar(select(SignadoDeliveryRecord).order_by(SignadoDeliveryRecord.received_at.desc()).limit(1))
    stored = await session.scalar(select(func.coalesce(func.sum(SignadoDeliveryRecord.stored), 0)).where(SignadoDeliveryRecord.received_at >= now - timedelta(days=30)))
    problem = None
    if last is not None and last.verified not in GOOD:
        problem = "The last call's signature didn't match. Check the signing secret in Signado is the one on the server." if last.verified == "bad_signature" else "The last call had no signature. Set the signing secret on the endpoint in Signado."
    elif last is not None and last.needs_mapping and not last.stored:
        many = last.needs_mapping != 1
        problem = f"The last call had {last.needs_mapping} {'leads' if many else 'lead'} the CRM couldn't read. {'They are' if many else 'It is'} kept, and go{'' if many else 'es'} in once the mapping is fixed."
    return Status(last.received_at if last else None, int(stored or 0), problem)
