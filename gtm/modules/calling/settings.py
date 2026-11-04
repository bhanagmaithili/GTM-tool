"""Settings > Calling (spec 54.2): the tools, the Aircall connection, each rep's Aircall user and number, and the rules.

The Aircall credentials are entered here only, sealed like the CRM's other secrets, and never read back out. Until an admin
enters them, the AIRCALL_* environment values are the fallback (for one release, Rakesh 4 Nov).
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.calling.models import CallingRepRecord, CallingSettingsRecord
from gtm.modules.calling.schemas import AircallState, CallingRep, CallingRepChange, CallingRule, CallingSettings, CallingSettingsChange, MyCalling, ToolView
from gtm.modules.calling.vocabulary import AIRCALL, PHONE, STARTING_DEFAULT, STARTING_RULES, TOOL_LABELS
from gtm.platform import access_log
from gtm.platform.config import get_settings
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.secrets import seal, unseal

LAUNCHES = {PHONE: "Rings your phone or opens this device's dialler, as today.", AIRCALL: "Aircall rings your Aircall app, then dials them from your number."}
logger = logging.getLogger(__name__)
REP_ROLES = ("sdr", "ae", "admin", "ceo", "sales_head")


@dataclass(frozen=True)
class Credentials:
    api_id: str
    api_token: str
    webhook_token: str | None
    source: str


async def load(session: AsyncSession) -> CallingSettingsRecord:
    row = await session.get(CallingSettingsRecord, 1)
    if row is None:
        row = CallingSettingsRecord(id=1, tools_on={PHONE: True, AIRCALL: True}, rules=list(STARTING_RULES), default_tool=STARTING_DEFAULT, override_allowed=True)
        session.add(row)
        await session.flush()
    return row


def _environment() -> Credentials | None:
    env = get_settings()
    if env.aircall_api_id and env.aircall_api_token:
        return Credentials(env.aircall_api_id, env.aircall_api_token, env.aircall_webhook_secret or None, "environment")
    return None


def credentials(row: CallingSettingsRecord) -> Credentials | None:
    """What Settings holds, else the environment's. Never logged or shown."""
    raw = unseal(row.aircall_sealed)
    if raw:
        try:
            found = json.loads(raw)
            return Credentials(str(found["api_id"]), str(found["api_token"]), found.get("webhook_token") or None, "settings")
        except (ValueError, KeyError, TypeError):
            return None
    return _environment()


async def webhook_token(session: AsyncSession) -> str | None:
    """The token entered in Settings for the webhook Aircall sends. The classic webhook checks the environment's first."""
    try:
        row = await session.get(CallingSettingsRecord, 1)
        raw = unseal(row.aircall_sealed) if row is not None else None
        return (json.loads(raw).get("webhook_token") or None) if raw else None
    except Exception:  # noqa: BLE001 - unreadable settings mean no Settings token; the environment's still counts
        logger.warning("Calling settings couldn't be read for the Aircall webhook token")
        return None


async def view(session: AsyncSession, *, can_edit: bool) -> CallingSettings:
    row = await load(session)
    found = credentials(row)
    connected = found is not None
    reps = await _reps(session)
    return CallingSettings(
        can_edit=can_edit,
        tools=[ToolView(key=tool, label=TOOL_LABELS[tool], on=bool((row.tools_on or {}).get(tool, True)), launches=LAUNCHES[tool], connected=None if tool == PHONE else connected) for tool in (PHONE, AIRCALL)],  # type: ignore[arg-type]
        rules=[CallingRule(**rule) for rule in row.rules or []], default_tool=row.default_tool, override_allowed=row.override_allowed,  # type: ignore[arg-type]
        aircall=AircallState(connected=connected, source=found.source if found else None, connected_at=row.aircall_connected_at if found and found.source == "settings" else None),  # type: ignore[arg-type]
        reps=reps,
    )


async def mine(session: AsyncSession, user_id: uuid.UUID) -> MyCalling:
    """What the rep sees of their own Aircall set-up. Nothing secret: their Aircall user and number only."""
    row = await load(session)
    rep = await session.get(CallingRepRecord, user_id)
    return MyCalling(
        aircall_on=bool((row.tools_on or {}).get(AIRCALL, True)), connected=credentials(row) is not None, set_up=bool(rep and rep.aircall_user_id and rep.aircall_number_id),
        aircall_user=(rep.aircall_user_email or (str(rep.aircall_user_id) if rep.aircall_user_id else None)) if rep else None, aircall_number=rep.aircall_number if rep else None,
    )  # fmt: skip


async def _reps(session: AsyncSession) -> list[CallingRep]:
    people = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.email).where(UserRecord.is_active.is_(True), UserRecord.role.in_(REP_ROLES)).order_by(func.lower(UserRecord.name)))).all()
    mapped = {row.user_id: row for row in (await session.scalars(select(CallingRepRecord))).all()}
    shown = []
    for person in people:
        rep = mapped.get(person.id)
        shown.append(CallingRep(
            user=PersonRef(id=person.id, name=person.name), email=person.email, aircall_user_id=rep.aircall_user_id if rep else None, aircall_user_email=rep.aircall_user_email if rep else None,
            aircall_number_id=rep.aircall_number_id if rep else None, aircall_number=rep.aircall_number if rep else None, set_up=bool(rep and rep.aircall_user_id and rep.aircall_number_id),
        ))  # fmt: skip
    return shown


async def save(session: AsyncSession, actor_id: uuid.UUID, change: CallingSettingsChange, now: datetime) -> None:
    row = await load(session)
    if change.tools_on is not None:
        if change.tools_on.get(PHONE) is False:
            raise Unprocessable("Phone is how every call works without Aircall, so it stays on.")
        row.tools_on = {**(row.tools_on or {}), **change.tools_on}
    if change.rules is not None:
        rules = []
        for rule in change.rules:
            countries = sorted({code.strip().upper() for code in rule.countries if code.strip()})
            if not countries or any(len(code) != 2 or not code.isalpha() for code in countries):
                raise Unprocessable("Each rule needs two-letter country codes, like US, IN or GB.")
            rules.append({"countries": countries, "tool": rule.tool})
        row.rules = rules
    if change.default_tool is not None:
        row.default_tool = change.default_tool
    if change.override_allowed is not None:
        row.override_allowed = change.override_allowed
    row.updated_by_id, row.updated_at = actor_id, now
    await session.commit()


async def connect(session: AsyncSession, actor_id: uuid.UUID, api_id: str, api_token: str, webhook_token: str | None, now: datetime) -> None:
    """Sealed at once. The access log says who connected it, never what with."""
    row = await load(session)
    row.aircall_sealed = seal(json.dumps({"api_id": api_id.strip(), "api_token": api_token.strip(), "webhook_token": (webhook_token or "").strip() or None}))
    row.aircall_connected_at, row.updated_by_id, row.updated_at = now, actor_id, now
    await access_log.record(session, actor_id=actor_id, action="aircall_connected", target_type="calling_settings", target_id=None, summary="Connected Aircall in Settings > Calling")
    await session.commit()


async def disconnect(session: AsyncSession, actor_id: uuid.UUID, now: datetime) -> None:
    row = await load(session)
    row.aircall_sealed, row.aircall_connected_at, row.updated_by_id, row.updated_at = None, None, actor_id, now
    await access_log.record(session, actor_id=actor_id, action="aircall_disconnected", target_type="calling_settings", target_id=None, summary="Removed the Aircall connection in Settings > Calling")
    await session.commit()


async def rep_of(session: AsyncSession, user_id: uuid.UUID) -> CallingRepRecord | None:
    return await session.get(CallingRepRecord, user_id)


async def map_rep(session: AsyncSession, user_id: uuid.UUID, change: CallingRepChange, now: datetime) -> None:
    if await session.get(UserRecord, user_id) is None:
        raise NotFound("That person doesn't exist.")
    rep = await session.get(CallingRepRecord, user_id) or CallingRepRecord(user_id=user_id, preferences={})
    for name in change.model_fields_set:
        setattr(rep, name, getattr(change, name))
    rep.updated_at = now
    session.add(rep)
    await session.commit()


async def prefer(session: AsyncSession, user_id: uuid.UUID, country: str, tool: str | None, now: datetime) -> None:
    """A rep's own tool for a country, used only while reps may choose (spec 54.3)."""
    if not (await load(session)).override_allowed:
        raise Unprocessable("Your admin has turned off choosing your own calling tool.")
    rep = await session.get(CallingRepRecord, user_id) or CallingRepRecord(user_id=user_id, preferences={})
    preferences = dict(rep.preferences or {})
    if tool:
        preferences[country.upper()] = tool
    else:
        preferences.pop(country.upper(), None)
    rep.preferences, rep.updated_at = preferences, now
    session.add(rep)
    await session.commit()
