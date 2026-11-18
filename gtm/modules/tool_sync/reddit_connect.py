"""Connect Reddit (row 17): the admin goes to Reddit, approves read-only access, and the refresh token lands sealed on the Reddit Ads connection, as a pasted one does.

State is the proof, because Reddit's redirect carries no sign-in: 32 random bytes, only their hash kept on the tool row with the admin who asked and a 10-minute expiry, used once.
Nothing here turns the connection on. Nothing is live until Reddit approves API access and the app has this redirect address registered.
"""
from __future__ import annotations

import hashlib
import logging
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import reddit_oauth
from gtm.integrations.brevo import ToolError
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.tool_sync import service
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord, capabilities_for
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
TOOL = "reddit_ads"
STATE_TTL = timedelta(minutes=10)
KEY = "connect_state"


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def _landing(outcome: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/settings/integrations?reddit={outcome}"


async def start(session: AsyncSession, actor: Actor, now: datetime | None = None) -> str:
    """The Reddit consent link for this admin. Needs the client id and secret saved first (they are not asked for again)."""
    now = now or utc_now_naive()
    spec = service.spec_of(TOOL)
    row = await service.row_of(session, TOOL)
    values = service._values(spec, row)
    if not (values.get("client_id") and values.get("client_secret")):
        raise Unprocessable("Save the Reddit client id and secret first.")
    state = secrets.token_urlsafe(32)
    row.settings = {**(row.settings or {}), KEY: {"hash": _hash(state), "user_id": str(actor.user_id), "expires": (now + STATE_TTL).isoformat()}}
    await session.flush()
    return reddit_oauth.authorize_url(values["client_id"], get_settings().reddit_oauth_redirect_uri, state)


async def finish(session: AsyncSession, code: str | None, state: str | None, error: str | None, now: datetime | None = None) -> str:
    """Where to send the browser after Reddit sends it back. Never raises: a missing or wrong state, or any fault, is a redirect to ?reddit=error (or failed), never a 500. Any failure leaves the saved token as it was."""
    if not state or not (code or error):
        return _landing("error")  # nothing to vouch for it: no database read at all
    try:
        return await _finish(session, code, state, error, now or utc_now_naive())
    except Exception:  # noqa: BLE001  a public route: whatever went wrong, the browser gets a plain redirect and the log gets the reason
        logger.exception("Reddit connect callback failed")
        await session.rollback()
        return _landing("error")


async def _finish(session: AsyncSession, code: str | None, state: str, error: str | None, now: datetime) -> str:
    spec = service.spec_of(TOOL)
    row = await service.peek(session, TOOL)
    pending = (row.settings or {}).get(KEY) if row.settings else None
    if not state or not isinstance(pending, dict) or not hmac.compare_digest(str(pending.get("hash") or ""), _hash(state)):
        return _landing("failed")
    row = await service.row_of(session, TOOL)
    row.settings = {k: v for k, v in (row.settings or {}).items() if k != KEY}  # one use: gone whatever happens next
    await session.flush()
    try:
        if datetime.fromisoformat(str(pending["expires"])) < now:
            return _landing("expired")
        if not await _still_admin(session, uuid.UUID(str(pending["user_id"]))):
            return _landing("failed")
        if error or not code:
            return _landing("declined")
        values = service._values(spec, row)
        token = await reddit_oauth.exchange_code(values["client_id"], values["client_secret"], get_settings().reddit_oauth_redirect_uri, code)
        await service.save_values(session, TOOL, {"refresh_token": token})
    except (ToolError, Unprocessable, ValueError, KeyError):
        return _landing("failed")
    return _landing("connected")


async def _still_admin(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """The person who pressed Connect must still be an active marketing admin when Reddit sends the browser back."""
    user = await session.get(UserRecord, user_id)
    if user is None or not user.is_active:
        return False
    actor = Actor(user_id=user.id, email=user.email, name=user.name, role=user.role, capabilities=await capabilities_for(session, user.role, user.id))
    return is_marketing_admin(actor)
