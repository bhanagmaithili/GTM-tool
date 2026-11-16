"""Authentication for /api/v2.

Accepts the same signed tokens the legacy app issues, with the same rules:
deactivated users are refused, and "view as" (impersonation) is read-only, unless the
admin behind it holds ``view_as_write`` (gtm.platform.view_as), and ends as soon as they
stop being an active admin.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated, Any

import jwt
from fastapi import Depends, Request

from gtm.platform import view_as
from gtm.platform.config import get_settings
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Unauthorized
from gtm.platform.finance_access import ALLOW_FINANCE, FINANCE_REFUSAL, finance_may  # noqa: F401  (ALLOW_FINANCE is the list this check reads; kept importable from here)
from gtm.platform.identity import ADMIN_ROLES, UserRecord, capabilities_for

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: uuid.UUID
    email: str
    name: str
    role: str
    capabilities: frozenset[str] = frozenset()
    impersonated_by: uuid.UUID | None = None

    @property
    def is_admin(self) -> bool:
        return self.role in ADMIN_ROLES

    def can(self, capability: str) -> bool:
        return self.is_admin or capability in self.capabilities


def _bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    return token.strip() or None


def _as_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


async def _actor_of(request: Request, session: DbSession, *, write_while_viewing_as: bool) -> Actor:
    token = _bearer_token(request)
    if token is None:
        raise Unauthorized("Sign in to continue.")
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise Unauthorized("Your session has expired. Sign in again.") from None

    user_id = _as_uuid(claims.get("sub"))
    impersonator_id = _as_uuid(claims["imp_by"]) if claims.get("imp_by") else None
    if user_id is None or (claims.get("imp_by") and impersonator_id is None):
        raise Unauthorized("Your session isn't valid. Sign in again.")
    if impersonator_id and request.method not in SAFE_METHODS and not write_while_viewing_as and not await view_as.may_write(session, impersonator_id):
        raise Forbidden("You're viewing as another user. Switch back to your own account to make changes.")

    user = await session.get(UserRecord, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Your account isn't active. Sign in again.")
    # Agency members are tracked as owners of the prospects they work; they never sign in (owner, 2026-10-28).
    if user.role == "agency":
        raise Unauthorized("Agency accounts don't sign in to the CRM.")
    # Finance only uses the approval pages: one allow-list, deny by default (gtm.platform.finance_access). A view-as session is judged as
    # the person viewed, so an admin viewing as Finance sees only what Finance sees.
    if (user.role or "").strip().lower() == "finance" and not finance_may(request.method, request.scope):
        raise Forbidden(FINANCE_REFUSAL)
    if impersonator_id:
        impersonator = await session.get(UserRecord, impersonator_id)
        if impersonator is None or not impersonator.is_active or impersonator.role not in ADMIN_ROLES:
            raise Unauthorized("This view-as session has ended. Sign in again.")

    actor = Actor(
        user_id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        capabilities=await capabilities_for(session, user.role, user.id),
        impersonated_by=impersonator_id,
    )
    request.state.actor = actor
    return actor


async def current_actor(request: Request, session: DbSession) -> Actor:
    return await _actor_of(request, session, write_while_viewing_as=False)


async def current_actor_writing_while_viewing_as(request: Request, session: DbSession) -> Actor:
    """For the rare route that saves as the real person behind a view-as (``impersonated_by``), never as the one being viewed."""
    return await _actor_of(request, session, write_while_viewing_as=True)


CurrentActor = Annotated[Actor, Depends(current_actor)]
CurrentActorMayWriteWhileViewingAs = Annotated[Actor, Depends(current_actor_writing_while_viewing_as)]


def require_capability(capability: str) -> Any:
    """Route dependency for workspace-level powers such as ``prospect_migration``."""

    async def dependency(actor: CurrentActor) -> Actor:
        if not actor.can(capability):
            raise Forbidden(f"Your role doesn't include {capability.replace('_', ' ')}.")
        return actor

    return Depends(dependency)
