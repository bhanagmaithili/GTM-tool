"""
Centralised FastAPI dependency injectors.

All route files should import from here — not from app.database directly.
This single import point makes it trivial to swap the DB backend, add auth,
rate-limiting, or request-scoped tracing in one place later.
"""
from typing import Annotated, Any, Optional
from uuid import UUID

from fastapi import Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

# Re-export the session dependency so routes only need this module
from app.database import bind_audit_actor, get_session
from app.models.user import User
from app.services.auth import decode_access_token
from app.core.exceptions import UnauthorizedError, ForbiddenError

# ── Typed shorthand ──────────────────────────────────────────────────────────
# Use as: async def my_route(session: DBSession): ...
DBSession = Annotated[AsyncSession, Depends(get_session)]


# ── Pagination params ────────────────────────────────────────────────────────
class PaginationParams:
    def __init__(
        self,
        skip: int = Query(default=0, ge=0, description="Records to skip"),
        limit: int = Query(default=50, ge=1, le=2000, description="Max records to return"),
    ):
        # Centralizing pagination defaults here keeps list endpoints consistent.
        self.skip = skip
        self.limit = limit


Pagination = Annotated[PaginationParams, Depends(PaginationParams)]


# ── Auth dependencies ────────────────────────────────────────────────────────


async def _load_user(session: AsyncSession, user_id: Any) -> Optional[User]:
    return (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()


async def get_current_user(
    request: Request,
    session: DBSession,
    authorization: Optional[str] = Header(default=None),
) -> User:
    """
    Extract and validate JWT from the Authorization header.
    Returns the authenticated User or raises UnauthorizedError.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError("Missing or invalid authorization header")

    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_access_token(token)
    if payload is None:
        raise UnauthorizedError("Invalid or expired token")

    # Impersonation is read-only: a superadmin viewing as another user may read
    # their data but never write/act as them. The `imp_by` claim marks such a
    # token; block any mutating method. (Safe reads are GET/HEAD/OPTIONS.)
    impersonator_id = payload.get("imp_by")
    # ...unless the admin behind it holds view_as_write (Rakesh only; gtm.platform.view_as logs every change).
    if impersonator_id and request.method not in ("GET", "HEAD", "OPTIONS") and not await _may_write_as_viewed(session, impersonator_id):
        raise ForbiddenError(
            "Read-only: you're viewing as another user. Switch back to your own account to make changes."
        )

    # We still load the user from the database so auth reflects deactivation or
    # role changes that happened after the JWT was issued.
    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedError("Invalid token payload")

    user = await _load_user(session, user_id)
    if not user or not user.is_active:
        raise UnauthorizedError("User not found or deactivated")
    # Agency members are tracked as owners of the prospects they work; they never sign in (owner, 2026-10-28).
    if getattr(user, "role", None) == "agency":
        raise UnauthorizedError("Agency accounts don't sign in to the CRM.")

    # Finance only uses the approval pages: the one allow-list the /api/v2 check reads too (gtm.platform.finance_access), deny by default.
    if (getattr(user, "role", None) or "").strip().lower() == "finance":
        from gtm.platform.finance_access import FINANCE_REFUSAL, finance_may

        if not finance_may(request.method, request.scope):
            raise ForbiddenError(FINANCE_REFUSAL)

    if impersonator_id:
        # A view-as token is only as good as the admin behind it: once they are
        # demoted, deactivated or deleted it stops working, instead of living
        # out its 24 hours.
        impersonator = await _load_user(session, impersonator_id)
        if not impersonator or not impersonator.is_active or not impersonator.is_admin:
            raise UnauthorizedError("This view-as session has ended. Sign in again.")
        request.state.impersonated_by = impersonator.id

    # Record history (the audit trigger) names whoever made each edit. Tests
    # that stub the session with a mock skip it.
    if isinstance(session, AsyncSession):
        await bind_audit_actor(session, user.id)
    # Who a prospect change is attributed to in the prospect activity log.
    from app.services.contact_audit import set_audit_actor, via_from_path

    # The Chrome extension marks its requests, so its edits read "Chrome extension" in the history.
    via = "extension" if request.headers.get("x-beacon-client") == "extension" else via_from_path(request.method, request.url.path)
    set_audit_actor(user, via)
    return user


async def _may_write_as_viewed(session, impersonator_id) -> bool:
    from gtm.platform import view_as

    try:
        return isinstance(session, AsyncSession) and await view_as.may_write(session, UUID(str(impersonator_id)))
    except ValueError:
        return False


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_direct_user(request: Request, user: CurrentUser) -> User:
    """CurrentUser, but refused for view-as (impersonation) tokens.

    For routes that act with the signed-in user's own Google credentials
    (Drive listing) or mint OAuth state for them: viewing a teammate's CRM must
    not reach into their Drive, or let the admin connect a mailbox to the
    teammate's account.
    """
    if getattr(request.state, "impersonated_by", None):
        raise ForbiddenError(
            "Not available while viewing as another user. Switch back to your own account first."
        )
    return user


DirectUser = Annotated[User, Depends(get_direct_user)]


async def require_admin(user: CurrentUser) -> User:
    """Dependency that ensures the current user has administrator capability."""
    if not user.is_admin:
        raise ForbiddenError("Admin access required")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def lookup_admin_only(request: Request, user: User, message: str) -> None:
    """Re-enrich and Validate email are for admins, and an admin viewing as a rep keeps them. The rule itself is gtm.platform.view_as's, the same one every v2 route uses."""
    from types import SimpleNamespace

    from gtm.platform import view_as

    if not view_as.admin_at_keyboard(SimpleNamespace(is_admin=user.is_admin, impersonated_by=getattr(request.state, "impersonated_by", None))):
        raise ForbiddenError(message)


async def require_direct_admin(user: DirectUser) -> User:
    """AdminUser that is also not a view-as token (see get_direct_user)."""
    if not user.is_admin:
        raise ForbiddenError("Admin access required")
    return user


DirectAdminUser = Annotated[User, Depends(require_direct_admin)]


def is_marketing_operator(user: User, marketing_scope: bool = True) -> bool:
    """Admins, and the marketing role inside Marketing Inbound only.

    The marketing role gets admin-level actions on marketing leads (adding
    accounts and prospects, uploads, owner picks) and nowhere else, so callers
    pass whether the request is marketing-scoped.
    """
    return user.is_admin or (marketing_scope and (user.role or "").lower() in {"marketing", "marketing_head"})


async def require_admin_or_marketing(user: CurrentUser) -> User:
    """Dependency for endpoints that only ever act on Marketing Inbound leads."""
    if not is_marketing_operator(user):
        raise ForbiddenError("Admin access required")
    return user


AdminOrMarketingUser = Annotated[User, Depends(require_admin_or_marketing)]


__all__ = [
    "get_session", "DBSession", "PaginationParams", "Pagination",
    "get_current_user", "CurrentUser", "get_direct_user", "DirectUser",
    "require_admin", "AdminUser", "require_direct_admin", "DirectAdminUser", "lookup_admin_only",
    "is_marketing_operator", "require_admin_or_marketing", "AdminOrMarketingUser",
]
