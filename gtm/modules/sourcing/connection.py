"""What the CRM holds to talk to Agent Studio: the service token it hands out, and the key its agent calls use (spec 29.2 and 29.3).

The token's kept sealed as well as hashed, because the CRM has to put it in each ``runAgent`` callback. Nothing here returns a secret,
except the token once, when it's made.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import AgentAccess, StudioNotConnected
from gtm.modules.sourcing.models import StudioConnectionRecord
from gtm.modules.sourcing.schemas import AgentAccessChange, ConnectionView, NewServiceToken
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.secrets import seal, unseal

_c = StudioConnectionRecord
_PREFIX = "bstudio_"


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _row(session: AsyncSession) -> StudioConnectionRecord:
    row = await session.get(_c, 1)
    if row is None:
        row = _c(id=1)
        session.add(row)
    return row


def results_url() -> str:
    settings = get_settings()
    return settings.studio_results_url or f"{settings.frontend_url.rstrip('/')}/api/v1/studio/results"


def _admin(actor: Actor) -> None:
    if not actor.is_admin or actor.impersonated_by:
        raise Forbidden("Only an admin can change the Agent Studio connection.")


def _can_seal() -> None:
    settings = get_settings()
    if settings.is_production and not settings.token_encryption_key:
        raise Conflict("An admin has to set TOKEN_ENCRYPTION_KEY first, so these aren't stored in the clear.")


async def view(session: AsyncSession) -> ConnectionView:
    row = await session.get(_c, 1)
    if row is None:
        return ConnectionView(token_set=False, token_last4=None, token_created_at=None, token_created_by=None, agent_key_set=False, agent_secret_set=False, agent_user_id=None, results_url=results_url())
    author = await session.get(UserRecord, row.token_created_by_id) if row.token_created_by_id else None
    return ConnectionView(
        token_set=bool(row.token_hash), token_last4=row.token_last4, token_created_at=row.token_created_at, token_created_by=PersonRef(id=author.id, name=author.name) if author else None,
        agent_key_set=bool(row.agent_key_sealed), agent_secret_set=bool(row.agent_secret_sealed), agent_user_id=row.agent_user_id, results_url=results_url(),
    )  # fmt: skip


async def generate_token(session: AsyncSession, actor: Actor, now: datetime) -> NewServiceToken:
    """A new token, which also ends the last one. This is the only time it's shown."""
    _admin(actor)
    _can_seal()
    token = f"{_PREFIX}{secrets.token_urlsafe(32)}"
    row = await _row(session)
    row.token_sealed, row.token_hash, row.token_last4, row.token_created_at, row.token_created_by_id, row.updated_at = seal(token), _digest(token), token[-4:], now, actor.user_id, now
    await session.commit()
    return NewServiceToken(token=token, connection=await view(session))


async def revoke_token(session: AsyncSession, actor: Actor, now: datetime) -> ConnectionView:
    _admin(actor)
    row = await _row(session)
    row.token_sealed, row.token_hash, row.token_last4, row.token_created_at, row.token_created_by_id, row.updated_at = None, None, None, None, None, now
    await session.commit()
    return await view(session)


async def save_agent_access(session: AsyncSession, actor: Actor, body: AgentAccessChange, now: datetime) -> ConnectionView:
    """Only what was sent changes, so a saved key isn't lost by leaving its box empty."""
    _admin(actor)
    _can_seal()
    row = await _row(session)
    fields = body.model_dump(exclude_unset=True)
    if (fields.get("api_key") or "").strip():
        row.agent_key_sealed = seal(fields["api_key"].strip())
    if (fields.get("api_secret") or "").strip():
        row.agent_secret_sealed = seal(fields["api_secret"].strip())
    if "user_id" in fields:
        row.agent_user_id = (fields["user_id"] or "").strip() or None
    row.updated_at = now
    await session.commit()
    return await view(session)


async def token_ok(session: AsyncSession, presented: str | None) -> bool:
    """With no token made, nothing gets in. A revoked one's gone, so it stops working at once."""
    if not presented:
        return False
    row = await session.get(_c, 1)
    if row is None or not row.token_hash:
        return False
    return hmac.compare_digest(row.token_hash, _digest(presented.strip()))


async def agent_access(session: AsyncSession) -> AgentAccess:
    row = await session.get(_c, 1)
    key, secret = unseal(row.agent_key_sealed) if row else None, unseal(row.agent_secret_sealed) if row else None
    token = unseal(row.token_sealed) if row else None
    if not key or not secret:
        raise StudioNotConnected("The runAgent key and secret aren't set. An admin can add them in Settings → Integrations.")
    if not token:
        raise StudioNotConnected("There's no service token for agents to answer with. An admin can generate one in Settings → Integrations.")
    return AgentAccess(api_key=key, api_secret=secret, user_id=row.agent_user_id, callback_url=results_url(), callback_token=token)
