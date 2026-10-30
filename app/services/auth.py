"""
Authentication service — JWT tokens + Google OAuth2 token exchange.

Flow:
1. Frontend redirects user to GET /api/v1/auth/google/login
2. Backend builds Google OAuth URL with a random `state` (also set as an
   HttpOnly cookie) → redirects user to Google
3. Google redirects back to GET /api/v1/auth/google/callback?code=...&state=...
4. Backend checks `state` against the cookie, then exchanges code for an
   access_token via Google's token endpoint
5. Backend calls Google userinfo endpoint → gets email, name, picture
6. Backend creates/finds User in DB
7. Backend issues a JWT, parks it under a one-time code (Redis, 60 s) and
   redirects to the frontend's /auth/callback#code=...
8. Frontend POSTs the code to /api/v1/auth/exchange and receives the JWT. The
   token never appears in a URL, so it stays out of history and access logs.
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import httpx
import jwt

from app.config import settings
from app.core.one_time import put_once, take_once

# ── JWT ──────────────────────────────────────────────────────────────────────

ALGORITHM = "HS256"


def create_access_token(user_id: UUID, role: str, expires_minutes: int = 0) -> str:
    """Create a signed JWT for the given user."""
    ttl = expires_minutes or settings.JWT_EXPIRE_MINUTES
    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": datetime.utcnow() + timedelta(minutes=ttl),
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """Decode and verify a JWT. Returns payload dict or None if invalid/expired."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[ALGORITHM])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


# ── Superadmin + impersonation ────────────────────────────────────────────────

# Superadmins are a distinct persisted role with all administrator capabilities
# and role-preview controls. Administrators and superadmins can both use
# read-only person impersonation; these accounts are enforced on login so an
# accidental role edit cannot remove recovery access. The list comes from the
# SUPERADMIN_EMAILS setting (default: the two workspace owners).
SUPERADMIN_EMAILS = settings.superadmin_emails
# The workspace's owners: a superadmin, or the CEO, who holds a superadmin's powers (owner, 2026-10-29).
OWNER_ROLES = frozenset({"superadmin", "ceo"})


def is_superadmin(user) -> bool:
    return bool(user and getattr(user, "role", None) in OWNER_ROLES)


def create_impersonation_token(
    target_user_id: UUID, role: str, impersonator_id: UUID, expires_minutes: int = 0
) -> str:
    """JWT that acts AS `target_user_id` while recording who is behind it.

    The `imp_by` claim is the marker the read-only guard (get_current_user) keys
    off to block writes — so an admin can *see* a teammate's data but cannot act
    as them. Identity resolution is otherwise identical to a normal token, so
    every endpoint scopes to the target user with no other changes.
    """
    ttl = expires_minutes or settings.JWT_EXPIRE_MINUTES
    payload = {
        "sub": str(target_user_id),
        "role": role,
        "imp_by": str(impersonator_id),
        "exp": datetime.utcnow() + timedelta(minutes=ttl),
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


# ── Google OAuth2 ────────────────────────────────────────────────────────────

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"


def build_google_login_url(redirect_uri: str, state: str) -> str:
    """Build the Google OAuth2 authorization URL."""
    from urllib.parse import urlencode

    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
        # Force the standard consent flow in dev/local environments.
        "prompt": "consent",
        # Echoed back on the callback and checked against the browser's cookie.
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def new_login_state() -> str:
    return secrets.token_urlsafe(32)


def login_state_matches(cookie_value: Optional[str], returned_state: Optional[str]) -> bool:
    """The callback's `state` must equal the one this browser was given."""
    if not cookie_value or not returned_state:
        return False
    return hmac.compare_digest(cookie_value.encode("utf-8"), returned_state.encode("utf-8"))


# ── One-time sign-in hand-off code ───────────────────────────────────────────

# Long enough for a slow page load, short enough that a leaked code is useless.
LOGIN_CODE_TTL_SECONDS = 60
_LOGIN_CODE_PREFIX = "auth:login_code:"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


async def issue_login_code(token: str, *, browser_state: str) -> str:
    """Park `token` under a fresh single-use code bound to the sign-in state.

    Redis holds only digests of the code and the state, so reading the store
    does not yield a usable code. Raises OneTimeStoreUnavailable.
    """
    code = secrets.token_urlsafe(32)
    record = json.dumps({"token": token, "state": _digest(browser_state)})
    await put_once(_LOGIN_CODE_PREFIX + _digest(code), record, LOGIN_CODE_TTL_SECONDS)
    return code


async def redeem_login_code(code: str, *, browser_state: Optional[str]) -> Optional[str]:
    """Return the JWT for `code` once, and only to the browser that signed in.

    The code is consumed even when the browser check fails, so a code can never
    be tried twice. Raises OneTimeStoreUnavailable.
    """
    if not code:
        return None
    raw = await take_once(_LOGIN_CODE_PREFIX + _digest(code))
    if not raw or not browser_state:
        return None
    try:
        record = json.loads(raw)
    except ValueError:
        return None
    expected = str(record.get("state") or "")
    if not hmac.compare_digest(expected.encode("utf-8"), _digest(browser_state).encode("utf-8")):
        return None
    token = record.get("token")
    return token if isinstance(token, str) and token else None


async def exchange_google_code(code: str, redirect_uri: str) -> dict:
    """
    Exchange an authorization code for Google user info.
    Returns dict with: email, name, picture, google_id.
    """
    async with httpx.AsyncClient() as client:
        # Step 1: exchange the one-time callback code for a Google access token.
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        token_resp.raise_for_status()
        tokens = token_resp.json()
        access_token = tokens["access_token"]

        # Step 2: use that access token to fetch the user's profile details.
        userinfo_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        userinfo_resp.raise_for_status()
        info = userinfo_resp.json()

    return {
        "google_id": info["id"],
        "email": info["email"],
        "name": info.get("name", info["email"].split("@")[0]),
        "avatar_url": info.get("picture"),
        # Google says the address is verified, and (for a Google Workspace account) which domain manages it.
        "email_verified": bool(info.get("verified_email", info.get("email_verified", False))),
        "hosted_domain": (info.get("hd") or "").lower(),
    }
