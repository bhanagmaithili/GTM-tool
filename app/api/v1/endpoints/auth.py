"""
Authentication endpoints — Google OAuth2 login, token exchange, user management.

New users default to 'sdr'. Outside production the first user to sign in is
granted 'admin' so a fresh local database is usable; production never does that.
"""
import logging
from typing import List, Optional
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel, func, select

from app.config import settings
from app.core.dependencies import CurrentUser, DBSession, DirectUser
from app.core.exceptions import ForbiddenError, NotFoundError, UnauthorizedError, ValidationError
from app.core.one_time import OneTimeStoreUnavailable
from app.models.user import User, UserRead, UserUpdate
from app.models.user_alias import UserAlias
from app.services.auth import (
    OWNER_ROLES,
    SUPERADMIN_EMAILS,
    build_google_login_url,
    create_access_token,
    create_impersonation_token,
    exchange_google_code,
    issue_login_code,
    login_state_matches,
    new_login_state,
    redeem_login_code,
)
from app.services.permissions import require_workspace_permission

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])
# `agency` (outsourced prospecting partners) is assignable as an AE/SDR owner in
# assignments.py / account_sourcing.py, so user management has to accept it too.
_ROLE_ORDER = ("ceo", "superadmin", "admin", "sales_head", "ae", "sdr", "marketing_head", "marketing", "agency", "finance")
# Admin-level roles (gtm.platform.identity.ADMIN_ROLES), and the owners among them, who hold a superadmin's powers.
_ADMIN_ROLES = frozenset({"admin", "sales_head", *OWNER_ROLES})
# Finance sees event approvals and nothing else (gtm.platform.finance_access); only admins give it or change it, like an admin role.
_ADMIN_GIVEN_ROLES = frozenset({*_ADMIN_ROLES, "finance"})
ALLOWED_USER_ROLES = set(_ROLE_ORDER)
_ROLE_CHOICES_MESSAGE = "Role must be one of: " + ", ".join(_ROLE_ORDER)

# Alternate domains whose users are auto-linked to their beacon.li primary account
# by username match (e.g. sipra@beaconli.com → sipra@beacon.li).
_ALIAS_DOMAINS = {"beaconli.com", "beaconli.co"}
_PRIMARY_DOMAIN = "beacon.li"


def _sign_in_domains() -> list[str]:
    """Domains whose Google accounts may sign in; an empty list means any account.

    ALLOWED_EMAIL_DOMAINS wins whenever it is set. Production never runs open:
    with the setting unset it falls back to the workspace's own domain, so a
    stray Google account cannot self-register as an SDR. Outside production an
    unset value still admits anyone, so local dev and staging keep working with
    personal test accounts.
    """
    configured = settings.allowed_email_domains
    if configured or not settings.is_production:
        return configured
    return [_PRIMARY_DOMAIN]


def _domain_may_sign_in(email_domain: str) -> bool:
    # _ALIAS_DOMAINS (beaconli.com, beaconli.co) are always let through because
    # they map onto existing beacon.li accounts.
    allowed = _sign_in_domains()
    return not allowed or email_domain in _ALIAS_DOMAINS or email_domain in allowed


def _role_for_new_user(email: str, user_count: int) -> str:
    """Role for a first-time sign-in: superadmins always get superadmin, emails
    on ADMIN_BOOTSTRAP_EMAILS get admin, everyone else sdr. The legacy "first
    user to sign in becomes admin" fallback only exists for a fresh local/dev
    database — in production an empty users table must not hand admin to
    whoever happens to arrive first."""
    if email in SUPERADMIN_EMAILS:
        return "superadmin"
    if email.lower() in settings.admin_bootstrap_emails:
        return "admin"
    if user_count == 0 and not settings.is_production:
        return "admin"
    return "sdr"


# ── Google OAuth flow ────────────────────────────────────────────────────────

# Random per-sign-in value, set when the browser starts the login and checked on
# the callback (OAuth `state`) and again when the SPA swaps the one-time code.
# It ties both steps to the browser that started them, which is what stops a
# login-CSRF link from signing someone into another person's account.
_LOGIN_STATE_COOKIE = "beacon_login_state"
_LOGIN_STATE_MAX_AGE = 10 * 60  # time allowed on Google's consent screen
_LOGIN_STATE_COOKIE_PATH = "/api/v1/auth"  # login, callback and exchange only


def _set_login_state_cookie(response: Response, state: str) -> None:
    response.set_cookie(
        _LOGIN_STATE_COOKIE,
        state,
        max_age=_LOGIN_STATE_MAX_AGE,
        httponly=True,
        # Lax still rides along on Google's top-level redirect back to us.
        samesite="lax",
        secure=settings.GOOGLE_REDIRECT_URI.lower().startswith("https://"),
        path=_LOGIN_STATE_COOKIE_PATH,
    )


def _clear_login_state_cookie(response: Response) -> None:
    response.delete_cookie(
        _LOGIN_STATE_COOKIE,
        path=_LOGIN_STATE_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=settings.GOOGLE_REDIRECT_URI.lower().startswith("https://"),
    )


def _login_error_redirect(reason: str) -> RedirectResponse:
    """Send the browser back to the login page with a machine-readable reason."""
    return RedirectResponse(f"{settings.FRONTEND_URL}/login?{urlencode({'error': reason})}")


@router.get("/google/login")
async def google_login():
    """Redirect the user to Google's OAuth consent screen."""
    # Fail fast if the backend is missing the credentials required to start OAuth.
    if not settings.GOOGLE_CLIENT_ID:
        raise UnauthorizedError(
            "Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
        )
    state = new_login_state()
    response = RedirectResponse(build_google_login_url(settings.GOOGLE_REDIRECT_URI, state))
    _set_login_state_cookie(response, state)
    return response


@router.get("/google/callback")
async def google_callback(
    request: Request,
    session: DBSession,
    code: Optional[str] = Query(None, description="Authorization code from Google"),
    state: Optional[str] = Query(None, description="OAuth state echoed back by Google"),
    error: Optional[str] = Query(None, description="Set by Google when consent was refused"),
):
    """
    Handle the OAuth callback from Google.
    Creates the user if first login, then issues a JWT and hands it to the
    frontend through a one-time code (see /auth/exchange).
    """
    # Checked before anything else, Google included: a callback this browser
    # didn't start (login CSRF) or an expired attempt goes back to the login page.
    if not login_state_matches(request.cookies.get(_LOGIN_STATE_COOKIE), state):
        logger.warning("Rejected Google sign-in callback: OAuth state missing or mismatched")
        return _login_error_redirect("login_expired")
    if error or not code:
        return _login_error_redirect("google_failed")

    # Google sends back a short-lived authorization code; we exchange it for the
    # user's identity details that our app stores locally.
    try:
        google_info = await exchange_google_code(code, settings.GOOGLE_REDIRECT_URI)
    except Exception:
        # Log the underlying error server-side, but never echo provider/internal
        # detail back to the browser.
        logger.exception("Google OAuth exchange failed")
        return _login_error_redirect("google_failed")

    email = google_info["email"]

    # Domain allowlist (see _sign_in_domains): explicit ALLOWED_EMAIL_DOMAINS,
    # else the workspace domain in production, else anyone. Rejected accounts
    # are bounced to the login screen with a machine-readable reason (no
    # sensitive detail leaked).
    email_domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
    if not _domain_may_sign_in(email_domain):
        logger.warning(
            "Rejected sign-in for %s: domain %r not in allowlist",
            email,
            email_domain,
        )
        error_url = f"{settings.FRONTEND_URL}/login?{urlencode({'error': 'domain_not_allowed'})}"
        return RedirectResponse(error_url)
    # Beacon's own domains (beacon.li, beaconli.com, beaconli.co) are Google Workspace domains Beacon controls
    # (owner, 2026-10-27): an address on them must be verified and managed by that Workspace, so a personal Google
    # account registered with such an address can't sign in or be linked to someone's beacon.li account.
    if settings.REQUIRE_WORKSPACE_SIGN_IN and email_domain in _ALIAS_DOMAINS | {_PRIMARY_DOMAIN} and "hosted_domain" in google_info and (
        not google_info.get("email_verified") or google_info.get("hosted_domain") != email_domain
    ):
        logger.warning("Rejected sign-in for %s: not a verified %s Workspace account", email, email_domain)
        error_url = f"{settings.FRONTEND_URL}/login?{urlencode({'error': 'domain_not_allowed'})}"
        return RedirectResponse(error_url)

    # We treat Google as the source of truth for identity, so the lookup is keyed
    # by Google's stable user id rather than by email.
    user = (
        await session.execute(
            select(User).where(User.google_id == google_info["google_id"])
        )
    ).scalar_one_or_none()

    # If not found by primary google_id, check the aliases table — this covers
    # team members signing in with their alternate domain account (beaconli.com /
    # beaconli.co) after the alias was already registered.
    if user is None:
        alias = (
            await session.execute(
                select(UserAlias).where(UserAlias.google_id == google_info["google_id"])
            )
        ).scalar_one_or_none()
        if alias:
            user = (await session.execute(select(User).where(User.id == alias.user_id))).scalar_one_or_none()
            if user:
                logger.info("Alias login: %s → primary user %s", email, user.email)

    if user is None:
        # Check if a placeholder account already exists for this email (e.g. seeded
        # from ClickUp import with google_id='clickup_import_...' or 'seed_...').
        # If so, claim it by updating the google_id rather than creating a duplicate
        # which would violate the unique email constraint.
        existing_by_email = (
            await session.execute(
                select(User).where(User.email == google_info["email"])
            )
        ).scalar_one_or_none()

        if existing_by_email is not None:
            # Upgrade the placeholder: bind the real Google ID and refresh profile.
            existing_by_email.google_id = google_info["google_id"]
            existing_by_email.name = google_info["name"]
            existing_by_email.avatar_url = google_info.get("avatar_url")
            # Always enforce superadmin role for designated emails.
            if google_info["email"] in SUPERADMIN_EMAILS and existing_by_email.role not in OWNER_ROLES:
                existing_by_email.role = "superadmin"
            session.add(existing_by_email)
            await session.commit()
            await session.refresh(existing_by_email)
            user = existing_by_email

        elif email_domain in _ALIAS_DOMAINS:
            # First-time login from an alias domain (beaconli.com / beaconli.co).
            # Try to find the matching beacon.li primary account by username so we
            # can link the two rather than creating a duplicate profile.
            username = email.split("@")[0].lower()
            primary_email = f"{username}@{_PRIMARY_DOMAIN}"
            primary_user = (
                await session.execute(
                    select(User).where(func.lower(User.email) == primary_email)
                )
            ).scalar_one_or_none()

            if primary_user is not None:
                # Register the alias so future logins skip this lookup.
                alias_row = UserAlias(
                    user_id=primary_user.id,
                    google_id=google_info["google_id"],
                    email=email,
                )
                session.add(alias_row)
                from gtm.platform import access_log

                await access_log.record(session, actor_id=primary_user.id, action="domain_link",
                                        summary=f"Linked the sign-in {email} to {primary_user.email}", target_type="user", target_id=primary_user.id)
                await session.commit()
                await session.refresh(primary_user)
                user = primary_user
                logger.info(
                    "New alias registered: %s → primary user %s", email, primary_user.email
                )
            else:
                logger.warning(
                    "Alias login for %s: no matching %s account found — creating new user",
                    email,
                    primary_email,
                )

        if user is None:
            # Genuinely new user — role per _role_for_new_user (superadmin list,
            # ADMIN_BOOTSTRAP_EMAILS, dev-only first-user bootstrap, else sdr).
            user_count = (await session.execute(select(func.count(User.id)))).scalar_one()
            role = _role_for_new_user(google_info["email"], user_count)

            user = User(
                email=google_info["email"],
                name=google_info["name"],
                avatar_url=google_info.get("avatar_url"),
                google_id=google_info["google_id"],
                role=role,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
    else:
        # Keep profile fields in sync with Google so name/avatar changes show up
        # without requiring a separate profile-edit flow in this app.
        user.name = google_info["name"]
        user.avatar_url = google_info.get("avatar_url")
        # Always enforce superadmin role for designated emails.
        if google_info["email"] in SUPERADMIN_EMAILS and user.role not in OWNER_ROLES:
            user.role = "superadmin"
        session.add(user)
        await session.commit()
        await session.refresh(user)

    # Deactivated users may still exist in the database, but they should not be
    # able to complete sign-in and receive a new application token.
    if not user.is_active:
        return _login_error_redirect("account_disabled")
    # Agency members are tracked as owners of the prospects they work; they never sign in.
    if user.role == "agency":
        return _login_error_redirect("agency_no_signin")

    # After Google auth succeeds, this app issues its own JWT. It never goes in
    # a URL (browser history, Referer, proxy access logs): the redirect carries
    # a 60-second single-use code in the fragment, which browsers don't send to
    # any server, and the SPA swaps it at /auth/exchange from this same browser.
    token = create_access_token(user.id, user.role)
    try:
        login_code = await issue_login_code(token, browser_state=state)
    except OneTimeStoreUnavailable:
        logger.exception("Could not store the sign-in hand-off code")
        return _login_error_redirect("signin_unavailable")
    return RedirectResponse(f"{settings.FRONTEND_URL}/auth/callback#{urlencode({'code': login_code})}")


class LoginCodeExchangeRequest(SQLModel):
    code: str


class LoginCodeExchangeResponse(SQLModel):
    token: str


@router.post("/exchange", response_model=LoginCodeExchangeResponse)
async def exchange_login_code(payload: LoginCodeExchangeRequest, request: Request):
    """Swap the one-time code from the /auth/callback redirect for the JWT.

    Works once, within 60 seconds, and only from the browser that started the
    sign-in (the state cookie set by /auth/google/login).
    """
    try:
        token = await redeem_login_code(payload.code, browser_state=request.cookies.get(_LOGIN_STATE_COOKIE))
    except OneTimeStoreUnavailable:
        logger.exception("Could not redeem a sign-in hand-off code")
        return JSONResponse(
            status_code=503,
            content={"detail": "Sign-in is temporarily unavailable. Please try again in a minute."},
        )
    if not token:
        response = JSONResponse(
            status_code=401,
            content={"detail": "This sign-in link has expired or was already used. Please sign in again."},
        )
    else:
        response = JSONResponse(content={"token": token})
    # The state has done its job either way.
    _clear_login_state_cookie(response)
    return response


class ExtensionTokenRequest(SQLModel):
    # "connect": picked up from a signed-in CRM tab (logged); "renew": the extension refreshing its own session.
    reason: str = "connect"


class ExtensionTokenResponse(SQLModel):
    token: str
    user: UserRead


@router.post("/extension/token", response_model=ExtensionTokenResponse)
async def issue_extension_token(payload: ExtensionTokenRequest, session: DBSession, current_user: DirectUser):
    """A session of its own for the Chrome extension, from the CRM session the rep already has.

    The extension calls this from a signed-in CRM tab, so nobody signs in to it separately, and again before its
    session runs out while it's in use. A view-as session can't hand itself to the extension, and a deactivated
    teammate's token stops working everywhere at once.
    """
    token = create_access_token(current_user.id, current_user.role)
    if payload.reason == "connect":
        from gtm.platform import access_log

        await access_log.record(
            session, actor_id=current_user.id, action="extension_connected", summary="Connected the Chrome extension",
            target_type="user", target_id=current_user.id, detail={},
        )
        await session.commit()
    return ExtensionTokenResponse(token=token, user=current_user)


# ── Current user ─────────────────────────────────────────────────────────────


@router.get("/me", response_model=UserRead)
async def get_me(user: CurrentUser):
    """Return the currently authenticated user's profile."""
    return user


# A view-as session ends after this long; starting another is one click.
VIEW_AS_MINUTES = 60


class ImpersonateRequest(SQLModel):
    user_id: UUID
    # Why; it goes in the access log with the session.
    reason: str = ""


class ImpersonateResponse(SQLModel):
    token: str
    user: UserRead


@router.post("/impersonate", response_model=ImpersonateResponse)
async def impersonate_user(payload: ImpersonateRequest, session: DBSession, current_user: CurrentUser):
    """Admin-only: mint a READ-ONLY token that views the CRM as another
    teammate, so an administrator can see the app from that person's exact
    perspective (their pipeline, their scoped meetings, their tasks). Writes are
    blocked while the token is active (enforced in get_current_user). The token
    records `imp_by` for audit.

    Note: this requires the caller's own (non-impersonation) token — the
    read-only guard blocks calling it while already impersonating, which also
    prevents impersonation chaining.
    """
    if not current_user.is_admin:
        raise ForbiddenError("Only admins can view as another user.")
    target = (
        await session.execute(select(User).where(User.id == payload.user_id))
    ).scalar_one_or_none()
    if not target or not target.is_active:
        raise NotFoundError("User not found or inactive.")
    if target.id == current_user.id:
        raise ForbiddenError("You are already signed in as this user.")
    if target.role in OWNER_ROLES and current_user.role not in OWNER_ROLES:
        raise ForbiddenError("Only a superadmin can view as a superadmin or the CEO.")
    reason = (payload.reason or "").strip()
    # Superadmins monitor the team, so they aren't asked why; admins say why. Every view is logged either way.
    if len(reason) < 3 and current_user.role not in OWNER_ROLES:
        raise ValidationError("Say why you're viewing as them; it goes in the audit log.")
    token = create_impersonation_token(target.id, target.role, current_user.id, expires_minutes=VIEW_AS_MINUTES)
    from gtm.platform import access_log

    await access_log.record(
        session, actor_id=current_user.id, action="view_as", summary=(f"Viewed as {target.name or target.email}" + (f": {reason}" if reason else ""))[:2000],
        target_type="user", target_id=target.id, detail={"reason": reason[:500] or None, "minutes": VIEW_AS_MINUTES},
    )
    await session.commit()
    logging.getLogger(__name__).info(
        "impersonation: %s now viewing as %s (%s)", current_user.email, target.email, target.id
    )
    return ImpersonateResponse(token=token, user=target)


# ── User management (admin) ─────────────────────────────────────────────────


def _normalize_user_email(email: str) -> str:
    return email.strip().lower()


async def _log_teammate(session, actor: User, action: str, user: User, summary: str, detail: dict | None = None) -> None:
    """Teammate changes go in the access log (Settings → Access log), in the same transaction as the change."""
    from gtm.platform import access_log

    await access_log.record(session, actor_id=actor.id, action=action, summary=summary, target_type="user", target_id=user.id,
                            detail={"email": user.email, **(detail or {})})  # fmt: skip


def _changes(user: User, data: UserUpdate) -> list[str]:
    """What a PATCH changes about someone, in words: only fields that were sent and differ."""
    sent = data.model_dump(exclude_unset=True)
    words = []
    if "name" in sent and sent["name"] != user.name:
        words.append(f"name {user.name} → {sent['name']}")
    if "role" in sent and sent["role"] != user.role:
        words.append(f"role {user.role} → {sent['role']}")
    if "is_active" in sent and sent["is_active"] != user.is_active:
        words.append("reactivated" if sent["is_active"] else "deactivated")
    if "takes_new_accounts" in sent and sent["takes_new_accounts"] != user.takes_new_accounts:
        words.append("takes new accounts" if sent["takes_new_accounts"] else "takes no new accounts")
    return words


def _validate_seed_user(email: str, name: str, role: str) -> tuple[str, str, str]:
    normalized_email = _normalize_user_email(email)
    normalized_name = name.strip()
    normalized_role = role.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise ForbiddenError("A valid email address is required")
    if not normalized_name:
        raise ForbiddenError("Name is required")
    if normalized_role not in ALLOWED_USER_ROLES:
        raise ForbiddenError(_ROLE_CHOICES_MESSAGE)
    return normalized_email, normalized_name, normalized_role


@router.get("/users", response_model=List[UserRead])
async def list_users(session: DBSession, current_user: CurrentUser):
    """List all users for teammates allowed to manage team permissions."""
    await require_workspace_permission(session, current_user, "manage_users")
    result = await session.execute(select(User).order_by(User.name))
    return result.scalars().all()


@router.get("/users/all", response_model=List[UserRead])
async def list_all_users(session: DBSession, _user: CurrentUser):
    """List all active users. Available to any authenticated user (for assignment dropdowns)."""
    result = await session.execute(
        select(User).where(User.is_active == True).order_by(User.name)  # noqa: E712
    )
    return result.scalars().all()


@router.patch("/users/{user_id}", response_model=UserRead)
async def update_user(
    user_id: UUID,
    data: UserUpdate,
    session: DBSession,
    current_user: CurrentUser,
):
    """Update a user's name, role, active status or whether they take new accounts."""
    await require_workspace_permission(session, current_user, "manage_users")
    user = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if not user:
        raise NotFoundError("User not found")

    # Checked whenever `role` was sent at all: a blank or null role used to slip
    # past a truthiness check and be saved onto the user.
    if "role" in data.model_fields_set and data.role not in ALLOWED_USER_ROLES:
        raise ForbiddenError(_ROLE_CHOICES_MESSAGE)

    # A delegated team manager can administer ordinary teammates but must not
    # be able to create or modify administrator accounts.
    if not current_user.is_admin and (
        user.is_admin or user.role in _ADMIN_GIVEN_ROLES or data.role in _ADMIN_GIVEN_ROLES
    ):
        raise ForbiddenError("Only admins can grant or change administrator access")
    if user.role in OWNER_ROLES and current_user.role not in OWNER_ROLES:
        raise ForbiddenError("Only superadmins can change a superadmin or the CEO's account")
    # Who gets new accounts is the admins' and the Head of Sales' call, not a delegated team manager's.
    if "takes_new_accounts" in data.model_fields_set and (data.takes_new_accounts is None or not current_user.is_admin):
        raise ForbiddenError("Only admins and the Head of Sales can change who takes new accounts")
    if current_user.role not in OWNER_ROLES and data.role in OWNER_ROLES:
        raise ForbiddenError("Only superadmins can grant superadmin or CEO access")
    if data.role in OWNER_ROLES and user.email.lower() not in SUPERADMIN_EMAILS:
        raise ForbiddenError("Superadmin access is reserved for the designated workspace owners")

    # Keep role changes focused on teammate administration, not self-service,
    # so nobody can accidentally lock themselves out from this screen.
    if user.id == current_user.id and data.role and data.role != user.role:
        raise ForbiddenError("Cannot change your own role from this screen")

    admin_count = (
        await session.execute(
            select(func.count(User.id)).where(User.role.in_(sorted(_ADMIN_ROLES)), User.is_active == True)  # noqa: E712
        )
    ).scalar_one()
    demoting_last_admin = user.is_admin and data.role and data.role not in _ADMIN_ROLES and admin_count <= 1
    deactivating_last_admin = user.is_admin and data.is_active is False and admin_count <= 1
    if demoting_last_admin or deactivating_last_admin:
        raise ForbiddenError("At least one active admin must remain on the workspace")

    changed = _changes(user, data)
    # Only apply fields that were explicitly sent in the PATCH payload.
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(user, key, value)

    session.add(user)
    if changed:
        await _log_teammate(session, current_user, "user_updated", user, f"{user.name or user.email}: {', '.join(changed)}", {"changes": changed})
    await session.commit()
    await session.refresh(user)
    return user


@router.delete("/users/{user_id}", response_model=dict)
async def delete_user(
    user_id: UUID,
    session: DBSession,
    current_user: CurrentUser,
):
    """Delete a user account from the workspace (admins only: "Manage teammates" adds, changes and deactivates)."""
    if not current_user.is_admin:
        raise ForbiddenError("Only admins remove a teammate for good. Deactivate them instead.")
    user = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if not user:
        raise NotFoundError("User not found")

    if user.id == current_user.id:
        raise ForbiddenError("Cannot delete your own account from this screen")
    if not current_user.is_admin and user.is_admin:
        raise ForbiddenError("Only admins can delete administrator accounts")
    if user.role in OWNER_ROLES and current_user.role not in OWNER_ROLES:
        raise ForbiddenError("Only superadmins can delete a superadmin or the CEO's account")

    admin_count = (
        await session.execute(
            select(func.count(User.id)).where(User.role.in_(sorted(_ADMIN_ROLES)), User.is_active == True)  # noqa: E712
        )
    ).scalar_one()
    deleting_last_admin = user.is_admin and user.is_active and admin_count <= 1
    if deleting_last_admin:
        raise ForbiddenError("At least one active admin must remain on the workspace")

    try:
        await _log_teammate(session, current_user, "user_deleted", user, f"Removed {user.name or user.email} ({user.email}, {user.role})")
        await session.delete(user)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ForbiddenError("Cannot delete this user because related records still reference this account. Deactivate instead.")

    return {"status": "deleted", "user_id": str(user_id)}


class SeedUserPayload(SQLModel):
    email: str
    name: str
    role: str = "ae"


class SeedUsersRequest(SQLModel):
    users: list[SeedUserPayload]


class SeedUsersResponse(SQLModel):
    created: int
    skipped: int
    users: list[UserRead]


@router.post("/users", response_model=UserRead)
async def create_user(payload: SeedUserPayload, session: DBSession, current_user: CurrentUser):
    """Create a placeholder CRM user before their first Google sign-in."""
    await require_workspace_permission(session, current_user, "manage_users")
    email, name, role = _validate_seed_user(payload.email, payload.name, payload.role)
    if not current_user.is_admin and role in _ADMIN_GIVEN_ROLES:
        raise ForbiddenError("Only admins can create administrator accounts")
    if current_user.role not in OWNER_ROLES and role in OWNER_ROLES:
        raise ForbiddenError("Only superadmins can create superadmin or CEO accounts")
    if role in OWNER_ROLES and email not in SUPERADMIN_EMAILS:
        raise ForbiddenError("Superadmin access is reserved for the designated workspace owners")

    existing = (
        await session.execute(select(User).where(func.lower(User.email) == email).limit(1))
    ).scalar_one_or_none()
    if existing:
        raise ForbiddenError("A user with this email already exists")

    user = User(
        email=email,
        name=name,
        google_id=f"seed_{email}",
        role=role,
        is_active=True,
    )
    session.add(user)
    await _log_teammate(session, current_user, "user_created", user, f"Added {name} ({email}) as {role}", {"role": role})
    await session.commit()
    await session.refresh(user)
    return user


@router.post("/users/seed", response_model=SeedUsersResponse)
async def seed_users(payload: SeedUsersRequest, session: DBSession, current_user: CurrentUser):
    """Bulk-create team members so they can be matched during imports (CSV and similar)."""
    await require_workspace_permission(session, current_user, "manage_users")
    created = 0
    skipped = 0
    all_users: list[User] = []

    for entry in payload.users:
        try:
            email, name, role = _validate_seed_user(entry.email, entry.name, entry.role)
        except ForbiddenError:
            continue
        if not current_user.is_admin and role in _ADMIN_GIVEN_ROLES:
            raise ForbiddenError("Only admins can create administrator accounts")
        if current_user.role not in OWNER_ROLES and role in OWNER_ROLES:
            raise ForbiddenError("Only superadmins can create superadmin or CEO accounts")
        if role in OWNER_ROLES and email not in SUPERADMIN_EMAILS:
            raise ForbiddenError("Superadmin access is reserved for the designated workspace owners")
        existing = (
            await session.execute(select(User).where(func.lower(User.email) == email).limit(1))
        ).scalar_one_or_none()
        if existing:
            skipped += 1
            all_users.append(existing)
            continue

        user = User(
            email=email,
            name=name,
            google_id=f"seed_{email}",
            role=role,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        await _log_teammate(session, current_user, "user_created", user, f"Added {name} ({email}) as {role}", {"role": role})
        created += 1
        all_users.append(user)

    await session.commit()
    for u in all_users:
        await session.refresh(u)

    return SeedUsersResponse(created=created, skipped=skipped, users=all_users)
