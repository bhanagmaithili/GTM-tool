from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
import jwt
from starlette.responses import Response

from app.config import settings
from app.core.one_time import OneTimeStoreUnavailable, claim_once

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GMAIL_PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GOOGLE_EMAIL_SCOPE = "openid email"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
# Sending and moving invites the rep has approved on the Deal cycle tab (spec 33.2, 33.3). Asked for only once
# GOOGLE_CALENDAR_WRITE_SCOPE is on, which Rakesh does after the migration (docs/MIGRATION_RUNBOOK.md).
CALENDAR_EVENTS_SCOPE = "https://www.googleapis.com/auth/calendar.events"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
# drive.file: allows Zippy to create/upload files it generates (MOM, NDA, drafts).
# Narrower than full `drive` — only covers files the app itself creates.
DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
# gmail.settings.basic: reading the mailbox's send-as aliases, so outreach can go from one (spec 49.3). A consent from before
# this asks again from Settings > My outreach inboxes ("Allow sending").
GMAIL_SETTINGS_SCOPE = "https://www.googleapis.com/auth/gmail.settings.basic"
# Combined scope requested during OAuth — mail, send, calendar, drive read + file create.
# gmail.send is requested on every new connection so reps can reply from inside
# the CRM. Users connected before this scope was added show a banner in
# Settings prompting them to reconnect.
PERSONAL_OAUTH_SCOPES = (
    f"{GMAIL_SCOPE} {GMAIL_SEND_SCOPE} {GMAIL_SETTINGS_SCOPE} {CALENDAR_SCOPE} {DRIVE_SCOPE} {DRIVE_FILE_SCOPE}"
)
STATE_ALGORITHM = "HS256"


def build_gmail_connect_url(state: str, include_calendar: bool = True, scopes: str | None = None) -> str:
    from urllib.parse import urlencode

    personal = f"{PERSONAL_OAUTH_SCOPES} {CALENDAR_EVENTS_SCOPE}" if settings.GOOGLE_CALENDAR_WRITE_SCOPE else PERSONAL_OAUTH_SCOPES
    scope = scopes or (personal if include_calendar else GMAIL_SCOPE)
    params = {
        "client_id": settings.gmail_client_id,
        "redirect_uri": settings.GMAIL_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "scope": scope,
        "access_type": "offline",
        # Always ask which Google account: a rep connects every mailbox they
        # send from (beacon.li, beaconli.com), and without the chooser Google
        # quietly reuses whichever account the browser is signed in to.
        "prompt": "select_account consent",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


STATE_TTL_SECONDS = 15 * 60
# HttpOnly cookie that ties a connect `state` to the browser that asked for it.
CONNECT_COOKIE = "beacon_google_connect"
_USED_STATE_PREFIX = "oauth:connect_state_used:"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _origin(url: str) -> tuple[str, str]:
    parsed = urlparse(url or "")
    return (parsed.scheme.lower(), parsed.netloc.lower())


def connect_state_bound_to_browser() -> bool:
    """Whether connect states are also bound to the initiating browser.

    The SPA fetches the connect URL with an XHR, and a browser keeps a cookie
    from an XHR response only when the SPA and the API share an origin. They
    do in production and staging (relative /api URLs behind one host). The
    docker dev stack serves them from different ports, where the cookie would
    never be stored and every connect would fail — there a state is
    single-use + TTL only.
    """
    return _origin(settings.FRONTEND_URL) == _origin(settings.GMAIL_OAUTH_REDIRECT_URI)


def create_gmail_oauth_state(user_id: str, *, flow: str = "shared", browser_nonce: Optional[str] = None) -> str:
    payload = {
        "sub": user_id,
        "scope": "gmail_connect",
        "flow": flow,
        # Burned on first use (consume_connect_state), so a captured consent
        # link can't be replayed within its 15 minutes.
        "jti": secrets.token_urlsafe(16),
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + timedelta(seconds=STATE_TTL_SECONDS),
    }
    if browser_nonce:
        payload["bnd"] = _digest(browser_nonce)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=STATE_ALGORITHM)


def decode_gmail_oauth_state(token: str) -> Optional[dict[str, Any]]:
    """Signature/expiry/scope check only. Callbacks use consume_connect_state."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[STATE_ALGORITHM])
        if payload.get("scope") != "gmail_connect":
            return None
        return payload
    except jwt.PyJWTError:
        return None


def new_connect_state(user_id: str, *, flow: str) -> tuple[str, Optional[str]]:
    """A fresh connect state plus, when binding is on, the cookie value for it."""
    nonce = secrets.token_urlsafe(32) if connect_state_bound_to_browser() else None
    return create_gmail_oauth_state(user_id, flow=flow, browser_nonce=nonce), nonce


def set_connect_cookie(response: Response, nonce: Optional[str]) -> None:
    if not nonce:
        return
    response.set_cookie(
        CONNECT_COOKIE,
        nonce,
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        # Lax still rides along on Google's top-level redirect to the callback.
        samesite="lax",
        secure=settings.GMAIL_OAUTH_REDIRECT_URI.lower().startswith("https://"),
        # Only the callback that will receive Google's redirect needs it.
        path=urlparse(settings.GMAIL_OAUTH_REDIRECT_URI).path or "/",
    )


async def consume_connect_state(state: str, *, browser_nonce: Optional[str]) -> Optional[dict[str, Any]]:
    """Validate a callback's `state` and burn it. None means reject.

    Checks signature/expiry, the browser binding (when on) and single use.
    A wrong or missing cookie does not burn the state — only a callback that
    passes every other check claims it.
    """
    payload = decode_gmail_oauth_state(state)
    if not payload:
        return None
    state_id = payload.get("jti")
    if not isinstance(state_id, str) or not state_id:
        # Minted before single-use existed; those expire within 15 minutes.
        return None
    if connect_state_bound_to_browser():
        bound = payload.get("bnd")
        if not isinstance(bound, str) or not browser_nonce:
            return None
        if not hmac.compare_digest(bound.encode("utf-8"), _digest(browser_nonce).encode("utf-8")):
            return None
    try:
        first_use = await claim_once(_USED_STATE_PREFIX + state_id, STATE_TTL_SECONDS)
    except OneTimeStoreUnavailable:
        # Can't prove single use → refuse; the user can simply retry.
        logger.exception("Could not record Google connect state use; refusing the callback")
        return None
    return payload if first_use else None


async def exchange_gmail_code(code: str) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.gmail_client_id,
                "client_secret": settings.gmail_client_secret,
                "redirect_uri": settings.GMAIL_OAUTH_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        token_resp.raise_for_status()
        token_data = token_resp.json()

        email_address = None
        auth_headers = {"Authorization": f"Bearer {token_data['access_token']}"}

        profile_resp = await client.get(GMAIL_PROFILE_URL, headers=auth_headers)
        if profile_resp.status_code < 400:
            email_address = profile_resp.json().get("emailAddress")

        if not email_address:
            userinfo_resp = await client.get(GOOGLE_USERINFO_URL, headers=auth_headers)
            if userinfo_resp.status_code < 400:
                email_address = userinfo_resp.json().get("email")

        if not email_address and token_data.get("id_token"):
            id_claims = jwt.decode(token_data["id_token"], options={"verify_signature": False})
            email_address = id_claims.get("email")

        if not email_address:
            profile_resp.raise_for_status()
            raise ValueError("Google OAuth response did not include an email address")

    return {
        "email_address": email_address,
        "token_data": {
            "token": token_data.get("access_token"),
            "refresh_token": token_data.get("refresh_token"),
            "scopes": token_data.get("scope", GMAIL_SCOPE).split(" "),
            "expiry": (datetime.utcnow() + timedelta(seconds=int(token_data.get("expires_in", 3600)))).isoformat(),
        },
    }
