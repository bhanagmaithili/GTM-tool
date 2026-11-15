"""Writing while viewing as someone (Rakesh, 4 Nov: "View-as with write actions, for Rakesh only").

View as is read-only, except for whoever holds the personal permission ``view_as_write`` (a ``user_permissions`` row,
seeded by migration 286 for Rakesh only). It's given by person, never by role, so other admins stay read-only. Every
change asked for while viewing as someone, allowed or refused, goes in the access log with what it was and how it ended.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

import jwt
from fastapi import FastAPI, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import access_log
from gtm.platform.config import get_settings
from gtm.platform.db import get_session
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserPermissionRecord

logger = logging.getLogger(__name__)

CAPABILITY = "view_as_write"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Lookups a person presses are for admins (Rakesh, 15 Nov). What a rep is told when they try.
RE_ENRICH_ADMINS = "Only an admin can re-enrich. Ask an admin to look this up."
VALIDATE_ADMINS = "Only an admin can validate an email."


def admin_at_keyboard(actor: Any) -> bool:
    """An admin, or an admin viewing as a rep (only admins can view as someone)."""
    return bool(actor.is_admin or getattr(actor, "impersonated_by", None))


def admin_only(actor: Any, message: str) -> None:
    """The one rule for every Re-enrich and Validate email a person presses. Accepting or skipping a flagged address is not a lookup, and stays open to reps."""
    if not admin_at_keyboard(actor):
        raise Forbidden(message)


async def may_write(session: AsyncSession, impersonator_id: uuid.UUID | None) -> bool:
    """Whether the person viewing as someone may change things as them."""
    if impersonator_id is None:
        return False
    found = await session.scalar(
        select(UserPermissionRecord.allowed).where(UserPermissionRecord.user_id == impersonator_id, UserPermissionRecord.capability == CAPABILITY)
    )
    return bool(found)


async def real_person(session: AsyncSession, actor: Any) -> tuple[uuid.UUID, str, str]:
    """Who is really at the keyboard (id, name, email): the admin behind a view-as, else the actor. What a lookup costs is booked to them, never to the one being viewed."""
    if actor.impersonated_by is None:
        return actor.user_id, actor.name, actor.email
    from gtm.platform.identity import UserRecord

    admin = await session.get(UserRecord, actor.impersonated_by)
    return (admin.id, admin.name, admin.email) if admin is not None else (actor.impersonated_by, "An admin", "")


async def note_lookup(session: AsyncSession, actor: Any, action: str, what: str, *, target_type: str, target_id: object) -> None:
    """The access-log line for a lookup an admin ran while viewing as someone ("Found LinkedIn while viewing as Bhavya"). Nothing when nobody is being viewed. The caller commits."""
    if actor.impersonated_by is not None:
        await access_log.record(session, actor_id=actor.user_id, impersonated_by=actor.impersonated_by, action=action, summary=f"{what} while viewing as {actor.name}", target_type=target_type, target_id=target_id)


def _claims(request: Request) -> dict[str, Any] | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    settings = get_settings()
    try:
        return jwt.decode(token.strip(), settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


async def _log(request: Request, viewed: uuid.UUID | None, by: uuid.UUID, status: int) -> None:
    """In its own transaction, once the request is over, so a change that failed or was refused is logged too. The session
    comes the way a route's does (``get_session``, or what replaces it)."""
    method, path = request.method, request.url.path
    try:
        sessions = request.app.dependency_overrides.get(get_session, get_session)()
        session = await anext(sessions)
        try:
            outcome = "done" if status < 400 else "refused" if status in (401, 403) else "failed"
            await access_log.record(
                session, actor_id=viewed, impersonated_by=by, action="view_as_write", summary=f"{method} {path} ({outcome}, {status})",
                target_type="request", target_id=path[:80], detail={"method": method, "path": path, "status": status, "outcome": outcome},
            )  # fmt: skip
            await session.commit()
        finally:
            await sessions.aclose()
    except Exception:
        logger.exception("Couldn't log a change made while viewing as someone: %s %s", method, path)


def install(app: FastAPI) -> None:
    """Log every change asked for while viewing as someone, whatever came of it."""
    if getattr(app.state, "view_as_logged", False):
        return
    app.state.view_as_logged = True

    @app.middleware("http")
    async def log_writes_while_viewing_as(request: Request, call_next):
        claims = _claims(request) if request.method not in SAFE_METHODS else None
        by = _uuid(claims.get("imp_by")) if claims else None
        if by is None:
            return await call_next(request)
        viewed = _uuid(claims.get("sub"))
        try:
            response = await call_next(request)
        except Exception:
            await _log(request, viewed, by, 500)
            raise
        await _log(request, viewed, by, response.status_code)
        return response
