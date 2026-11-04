"""Settings → Sales Navigator extension: the kill switch, the limits, each AE's switches and their sync log (spec 14.3)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing.models import SourcingSettingsRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.watchtower import signado_hook
from gtm.modules.watchtower.models import SalesNavPersonRecord, SalesNavQueueRecord, SalesNavRunRecord
from gtm.modules.watchtower.schemas import Calibration, ExtensionConfig, SalesNavOverview, SalesNavPersonChange, SalesNavPersonView, SalesNavSettings
from gtm.modules.watchtower.vocabulary import COUNTED_SAVES, DEFAULT_SALESNAV, MAX_CALIBRATION_BYTES, RETRYABLE
from gtm.platform.config import get_settings
from gtm.platform import access_log, workspace
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord, capabilities_for
from gtm.platform.schemas import PersonRef

_q = SalesNavQueueRecord
_DAY = timedelta(hours=24)


def settings_of(row: SourcingSettingsRecord) -> dict[str, Any]:
    return {**DEFAULT_SALESNAV, **(row.salesnav or {})}


def cap_for(settings: dict[str, Any], person: SalesNavPersonRecord | None) -> int:
    """Their own limit, else the org default. Always a positive number, whatever's been stored."""
    for value in (person.save_cap if person else None, settings.get("save_cap")):
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return int(DEFAULT_SALESNAV["save_cap"])  # type: ignore[call-overload]


async def ensure_person(session: AsyncSession, user_id: uuid.UUID) -> SalesNavPersonRecord:
    """Their switches, created at the defaults the first time their extension calls or someone changes them."""
    await session.execute(insert(SalesNavPersonRecord).values(user_id=user_id).on_conflict_do_nothing(index_elements=["user_id"]))
    return await session.get(SalesNavPersonRecord, user_id, populate_existing=True)  # type: ignore[return-value]


def syncing(settings: dict[str, Any], person: SalesNavPersonRecord | None) -> bool:
    """Sync runs once their Watchtower has reported a Sales Navigator page, unless someone switched it off (spec 48.7). A rep
    with LinkedIn sending only never has it on, so never sees a Sales Navigator error."""
    return bool(settings["enabled"]) and person is not None and person.enabled and person.salesnav_seen_at is not None


async def is_enabled_for(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """For sales reps only for now (Rakesh 4 Nov): the partnerships team's Sales Navigator never syncs, whatever it reports."""
    if await workspace.on_partnerships_team(session, user_id):
        return False
    return syncing(settings_of(await load_settings(session)), await session.get(SalesNavPersonRecord, user_id))


async def config_for(session: AsyncSession, user_id: uuid.UUID, client: str | None, now: datetime, *, seen: bool = False) -> ExtensionConfig:
    """``seen``: their Watchtower has a Sales Navigator page open, so from now on their sync can run."""
    settings = settings_of(await load_settings(session))
    person = await ensure_person(session, user_id)
    if client:
        person.last_client = client[:100]
    if seen and person.salesnav_seen_at is None:
        person.salesnav_seen_at = now
    person.updated_at = now
    await session.commit()
    enabled = syncing(settings, person) and not await workspace.on_partnerships_team(session, user_id)
    return ExtensionConfig(
        enabled=enabled, saves_enabled=enabled and person.saves_enabled, save_cap=cap_for(settings, person), max_alert_pages=settings["max_alert_pages"], list_name=settings["list_name"], min_delay_s=settings["min_delay_s"], max_delay_s=settings["max_delay_s"],
    )  # fmt: skip


async def save_calibration(session: AsyncSession, user_id: uuid.UUID, payload: Any, now: datetime) -> None:
    if len(json.dumps(payload, default=str)) > MAX_CALIBRATION_BYTES:
        raise Unprocessable("That calibration is too large to keep.")
    person = await ensure_person(session, user_id)
    person.calibration, person.calibration_at, person.updated_at = payload, now, now
    await session.commit()


async def calibration_of(session: AsyncSession, user_id: uuid.UUID) -> Calibration:
    person = await session.get(SalesNavPersonRecord, user_id)
    if person is None or person.calibration_at is None:
        raise NotFound("This person hasn't sent a calibration.")
    return Calibration(received_at=person.calibration_at, payload=person.calibration)


async def reviewers(session: AsyncSession) -> list[uuid.UUID]:
    """Who looks at a calibration: whoever can turn saves on."""
    people = (await session.execute(select(UserRecord.id, UserRecord.role).where(UserRecord.is_active.is_(True)))).all()
    return [person.id for person in people if "manage_sourcing" in await capabilities_for(session, person.role, person.id)]


async def overview(session: AsyncSession, *, can_edit: bool, now: datetime) -> SalesNavOverview:
    settings = settings_of(await load_settings(session))
    rows = {row.user_id: row for row in (await session.scalars(select(SalesNavPersonRecord))).all()}
    users = (await session.execute(
        select(UserRecord.id, UserRecord.name).where((UserRecord.is_active.is_(True) & (UserRecord.role == "ae")) | UserRecord.id.in_(rows.keys())).order_by(func.lower(UserRecord.name))
    )).all()  # fmt: skip
    since = now - _DAY
    saves = dict((await session.execute(select(_q.ae_user_id, func.count()).where(_q.status.in_(COUNTED_SAVES), _q.last_attempt_at > since).group_by(_q.ae_user_id))).tuples().all())
    errors = dict((await session.execute(select(_q.ae_user_id, func.count()).where(_q.status.in_(RETRYABLE), _q.last_attempt_at > since).group_by(_q.ae_user_id))).tuples().all())
    pending = dict((await session.execute(select(_q.ae_user_id, func.count()).where(_q.status == "pending").group_by(_q.ae_user_id))).tuples().all())
    saved = dict((await session.execute(select(_q.ae_user_id, func.count()).where(_q.status.in_((*COUNTED_SAVES, "already_saved"))).group_by(_q.ae_user_id))).tuples().all())
    last_errors: dict[uuid.UUID, str] = {}
    for row in (await session.execute(select(_q.ae_user_id, _q.detail, _q.status).where(_q.status.in_(RETRYABLE), _q.last_attempt_at > since).order_by(_q.last_attempt_at))).all():
        last_errors[row.ae_user_id] = row.detail or row.status.replace("_", " ")
    last_runs: dict[uuid.UUID, SalesNavRunRecord] = {}
    for run in (await session.scalars(select(SalesNavRunRecord).order_by(SalesNavRunRecord.last_at))).all():
        last_runs[run.ae_user_id] = run
    people = []
    for user in users:
        person, run = rows.get(user.id), last_runs.get(user.id)
        people.append(SalesNavPersonView(
            user=PersonRef(id=user.id, name=user.name), enabled=person.enabled if person else True, salesnav_seen_at=person.salesnav_seen_at if person else None, saves_enabled=person.saves_enabled if person else False, save_cap=person.save_cap if person else None, last_sync_at=person.last_sync_at if person else None,
            last_client=person.last_client if person else None, alerts_read=run.alerts_read if run else 0, signals_stored=run.signals_stored if run else 0, saves_today=saves.get(user.id, 0), errors_today=errors.get(user.id, 0),
            last_error=last_errors.get(user.id), pending=pending.get(user.id, 0), saved_total=saved.get(user.id, 0), calibration_at=person.calibration_at if person else None,
        ))  # fmt: skip
    signado = await signado_hook.status(session, now)
    return SalesNavOverview(
        can_edit=can_edit, settings=SalesNavSettings(**{key: settings[key] for key in SalesNavSettings.model_fields}), people=people, last_filled_on=settings.get("last_filled_on"), signado_connected=bool(get_settings().signado_webhook_secret),
        signado_last_at=signado.last_at, signado_stored_30d=signado.stored_30d, signado_problem=signado.problem,
    )  # fmt: skip


async def save_settings(session: AsyncSession, actor_id: uuid.UUID, change: SalesNavSettings, now: datetime) -> None:
    if change.min_delay_s > change.max_delay_s:
        raise Unprocessable("The shortest wait can't be longer than the longest.")
    row = await load_settings(session)
    row.salesnav = {**settings_of(row), **change.model_dump(), "list_name": change.list_name.strip()}
    row.updated_by_id, row.updated_at = actor_id, now
    await session.commit()


async def save_person(session: AsyncSession, user_id: uuid.UUID, change: SalesNavPersonChange, now: datetime, *, actor_id: uuid.UUID | None = None) -> None:
    if await session.get(UserRecord, user_id) is None:
        raise NotFound("That person doesn't exist.")
    person = await ensure_person(session, user_id)
    # An admin's call: with no calibration to look at, it goes in the access log as theirs.
    if change.saves_enabled and person.calibration_at is None and not person.saves_enabled:
        await access_log.record(session, actor_id=actor_id, action="salesnav_saves_no_calibration", target_type="user", target_id=user_id, summary="Turned on lead saving with no calibration on file")
    if change.enabled is not None:
        person.enabled = change.enabled
    if change.saves_enabled is not None:
        person.saves_enabled = change.saves_enabled
    if "save_cap" in change.model_fields_set:
        person.save_cap = change.save_cap
    person.updated_at = now
    await session.commit()
