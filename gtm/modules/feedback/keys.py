"""Keys for the machines around the board. "build" lets a build session read approved work and report progress. "live" lets whoever checks a deploy mark what it carried.

They're separate so whoever builds can't say it's live. An approver makes them, each is shown once and only its SHA-256 is kept, a new one replaces the old, and each change goes in the access log.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback.access import Access
from gtm.modules.feedback.models import FeedbackKeyRecord
from gtm.modules.feedback.schemas import FeedbackKeyCreated, FeedbackKeyView
from gtm.modules.feedback.vocabulary import BUILD_KEY, LIVE_KEY, FeedbackKeyScope
from gtm.platform import access_log
from gtm.platform.auth import Actor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unauthorized
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

PREFIX = "bf_"
_k = FeedbackKeyRecord


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _need_approver(access: Access) -> None:
    if not access.approve:
        raise Forbidden("Only an approver can manage these keys.")


async def views(session: AsyncSession, access: Access) -> list[FeedbackKeyView]:
    _need_approver(access)
    rows = (await session.execute(select(_k, UserRecord.name).outerjoin(UserRecord, UserRecord.id == _k.created_by_id).order_by(_k.created_at.desc()))).all()
    return [FeedbackKeyView(id=row.id, scope=row.scope, prefix=row.prefix, created_by=name, created_at=row.created_at, last_used_at=row.last_used_at, revoked_at=row.revoked_at) for row, name in rows]


async def create(session: AsyncSession, actor: Actor, access: Access, scope: FeedbackKeyScope, now: datetime) -> FeedbackKeyCreated:
    """The key is shown this once. A new one replaces the old one of its kind, so there's only ever one to think about."""
    _need_approver(access)
    for old in (await session.scalars(select(_k).where(_k.scope == scope, _k.revoked_at.is_(None)))).all():
        old.revoked_at = now
    raw = PREFIX + secrets.token_urlsafe(32)
    row = _k(id=uuid.uuid4(), scope=scope, prefix=raw[:10], key_hash=digest(raw), created_by_id=actor.user_id, created_at=now)
    session.add(row)
    await access_log.record(session, actor_id=actor.user_id, action="feedback_key", target_type="feedback_key", target_id=row.id, summary=f"Made a new {scope} key for the Feedback board", detail={"scope": scope, "prefix": row.prefix})
    await session.commit()
    return FeedbackKeyCreated(id=row.id, scope=row.scope, prefix=row.prefix, key=raw, created_by=actor.name, created_at=now, last_used_at=None, revoked_at=None)


async def revoke(session: AsyncSession, actor: Actor, access: Access, key_id: uuid.UUID, now: datetime) -> None:
    _need_approver(access)
    row = await session.get(_k, key_id)
    if row is None:
        raise NotFound("That key isn't here.")
    if row.revoked_at is None:
        row.revoked_at = now
        await access_log.record(session, actor_id=actor.user_id, action="feedback_key", target_type="feedback_key", target_id=row.id, summary=f"Revoked a {row.scope} key for the Feedback board", detail={"scope": row.scope, "prefix": row.prefix})
    await session.commit()


async def _presented(request: Request, session: DbSession) -> FeedbackKeyRecord:
    raw = (request.headers.get("x-beacon-key") or "").strip()
    if not raw.startswith(PREFIX):
        raise Unauthorized("Send a Feedback board key in the X-Beacon-Key header.")
    row = await session.scalar(select(_k).where(_k.key_hash == digest(raw)))
    if row is None or row.revoked_at is not None:
        raise Unauthorized("That key isn't valid any more. An approver can make a new one in Settings → Feedback.")
    row.last_used_at = utc_now_naive()
    return row


async def build_key(row: Annotated[FeedbackKeyRecord, Depends(_presented)]) -> FeedbackKeyRecord:
    if row.scope != BUILD_KEY:
        raise Forbidden("This key can't do that. It takes the build key.")
    return row


async def live_key(row: Annotated[FeedbackKeyRecord, Depends(_presented)]) -> FeedbackKeyRecord:
    if row.scope != LIVE_KEY:
        raise Forbidden("This key can't do that. It takes the live key.")
    return row


BuildKey = Annotated[FeedbackKeyRecord, Depends(build_key)]
LiveKey = Annotated[FeedbackKeyRecord, Depends(live_key)]
