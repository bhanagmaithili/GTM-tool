"""What the CRM holds to talk to Agent Studio: the service token it hands out, and the key its agent calls use (spec 29.2 and 29.3).

The token's kept sealed as well as hashed, because the CRM has to put it in each ``runAgent`` callback. Nothing here returns a secret,
except the token once, when it's made.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import AgentAccess, Studio, StudioError, StudioNotConnected
from gtm.modules.outreach.vocabulary import DRAFTER_SLOT
from gtm.modules.sourcing.models import StudioConnectionRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.schemas import AgentAccessChange, ConnectionTest, ConnectionView, NewServiceToken
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.secrets import seal, unseal

logger = logging.getLogger(__name__)
_c = StudioConnectionRecord
_r = StudioRunRecord
# What can go in a request header: one word of plain characters. A sentence pasted by mistake can't.
_KEY_SHAPE = re.compile(r"[\x21-\x7e]+")
_PREFIX = "bstudio_"
_TEST_MODE = "connection_test"
# Someone who clicks twice doesn't start two. One that never answered stops holding up the next try.
_TEST_WAIT = timedelta(minutes=5)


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
    tested = await _last_test(session)
    return ConnectionView(
        token_set=bool(row.token_hash), token_last4=row.token_last4, token_created_at=row.token_created_at, token_created_by=PersonRef(id=author.id, name=author.name) if author else None,
        agent_key_set=bool(row.agent_key_sealed), agent_secret_set=bool(row.agent_secret_sealed), agent_user_id=row.agent_user_id, results_url=results_url(),
        last_test=_test_view(tested) if tested is not None else None, last_result_at=await session.scalar(select(func.max(_r.ended_at)).where(_r.output_hash.is_not(None))),
    )  # fmt: skip


async def _last_test(session: AsyncSession) -> StudioRunRecord | None:
    return await session.scalar(select(_r).where(_r.request["mode"].astext == _TEST_MODE).order_by(_r.queued_at.desc()).limit(1).execution_options(populate_existing=True))


def _test_view(run: StudioRunRecord) -> ConnectionTest:
    """Where the round trip got to, in words someone can act on."""
    if run.status in ACTIVE_RUN_STATES:
        state, message = "waiting", "Studio accepted the call. Waiting for the agent's answer to come back."
    elif run.status == "failed_to_start":
        state, message = "refused", f"Studio didn't start the agent. {run.error or ''} Check the runAgent key, secret and Studio user ID here, and the drafter's agent ID.".replace("  ", " ")
    elif run.status == "no_result":
        state, message = "no_answer", "Studio accepted the call, but no answer came back. Studio couldn't reach the results address, or the agent never finished."
    elif run.status == "succeeded":
        seconds = int((run.ended_at - run.started_at).total_seconds()) if run.ended_at and run.started_at else None
        state, message = "connected", f"Connected: Studio started the agent and its answer came back{f' in {seconds}s' if seconds is not None else ''}."
    else:
        fields = ", ".join(sorted(run.output)) if isinstance(run.output, dict) else "nothing"
        # A test has no customer data behind it, so what the agent said can be shown.
        said = str(run.output.get("agent_response"))[:200] if isinstance(run.output, dict) and run.output.get("agent_response") is not None else None
        state, message = "unreadable", f"The answer came back with the token accepted, so they can talk, but the CRM couldn't use it: {(run.error or '').rstrip('.')}. It held: {fields}.{f' The agent said: {said}' if said else ''}"
    return ConnectionTest(state=state, message=message, started_at=run.started_at or run.queued_at, ended_at=run.ended_at)


async def start_test(session: AsyncSession, actor: Actor, studio: Studio, now: datetime) -> ConnectionView:
    """One small agent call, there and back, with no contact or draft behind it, so nothing in the CRM changes whatever comes back."""
    _admin(actor)
    running = await _last_test(session)
    if running is not None and running.status in ACTIVE_RUN_STATES and now - running.queued_at < _TEST_WAIT:
        raise Conflict("A test is already waiting for its answer.")
    slot = await session.get(StudioJobSlotRecord, DRAFTER_SLOT)
    if slot is None or not slot.ready:
        raise Conflict("The test uses the outreach drafter agent, which has no agent ID or is switched off. An admin can set it in Settings → Agents & Workflows.")
    run = _r(id=uuid.uuid4(), job_slot=DRAFTER_SLOT, workflow_id=slot.studio_id, execution_id=None, status="running", is_test=True, started_by_id=actor.user_id, queued_at=now, started_at=now, counts={}, skipped=[], request={"mode": _TEST_MODE})
    run.execution_id = str(run.id)
    session.add(run)
    await session.flush()
    query = {"mode": _TEST_MODE, "crm_run_id": str(run.id), "instruction": 'A connection test from the CRM: there is no contact and nothing to write. Use no tools, and answer with exactly this JSON and nothing else: {"ok": true}'}
    try:
        await studio.run_agent(await agent_access(session), agent_id=slot.studio_id, query=json.dumps(query), metadata={"crm_run_id": str(run.id), "job": DRAFTER_SLOT, "entity_type": "", "entity_id": ""})
    except StudioError as exc:
        run.status, run.error, run.ended_at = "failed_to_start", str(exc), now
    except Exception as exc:
        # This button is how someone finds out what's wrong, so it says, rather than failing itself. Only the kind of error: never its text, which could quote a key.
        logger.exception("The Agent Studio connection test couldn't make its call.")
        run.status, run.error, run.ended_at = "failed_to_start", f"The CRM couldn't make the call ({type(exc).__name__}).", now
    await session.commit()
    return await view(session)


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
    for name, label in (("api_key", "API key"), ("api_secret", "API secret")):
        if (fields.get(name) or "").strip() and not _KEY_SHAPE.fullmatch(fields[name].strip()):
            raise Unprocessable(f"That doesn't look like the runAgent {label}: it has spaces or characters a key can't have. Copy it again from Agent Studio's Settings → API keys.")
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
