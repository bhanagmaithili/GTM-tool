"""Reading and changing the alert rules. Admins and whoever can manage the team (the Head of Sales) change them."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts.catalog import BY_KEY, RULES, RuleDef
from gtm.modules.alerts.models import AlertRuleRecord
from gtm.modules.alerts.schemas import AlertRule, AlertRules, AlertRuleUpdate, AlertSettingField
from gtm.modules.plan import service as plan_service
from gtm.modules.plan.schemas import PlanSettings
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord, capabilities_for
from gtm.platform.schemas import PersonRef


# Rules whose alerts quote someone's scorecard: only people who may see every scorecard can be told.
SCORECARD_RULES = frozenset({"pipeline_coverage_low", "sdr_behind_pace", "plan_milestone", "plan_watch"})


def can_edit(actor: Actor) -> bool:
    return actor.can("manage_alerts") and not actor.impersonated_by


def described(rule: RuleDef, plan: PlanSettings) -> str:
    """A rule that waits on a sales plan number says which, with the plan's value today."""
    return rule.description.replace("{stall_days}", str(plan.stall_days))


def merged(rule: RuleDef, stored: dict[str, Any] | None) -> dict[str, Any]:
    out = rule.defaults()
    for f in rule.fields:
        if stored and f.key in stored:
            out[f.key] = stored[f.key]
    return out


async def _managers(session: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    rows = (await session.execute(select(UserRecord.id, UserRecord.role).where(UserRecord.id.in_(ids)))).all() if ids else []
    return {r.id for r in rows if r.role in ADMIN_ROLES or "view_team_scorecards" in await capabilities_for(session, r.role, r.id)}


async def _active(session: AsyncSession) -> dict[uuid.UUID, str]:
    rows = await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.email).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))
    return {r.id: r.name or r.email for r in rows}


def _clean(rule: RuleDef, raw: dict[str, Any], active: dict[uuid.UUID, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in rule.fields:
        value = raw.get(f.key, f.default)
        if f.kind == "people":
            try:
                ids = [uuid.UUID(str(v)) for v in (value or [])]
            except ValueError as exc:
                raise Unprocessable(f"{f.label}: pick teammates from the list.") from exc
            if unknown := [i for i in ids if i not in active]:
                raise Unprocessable(f"{f.label}: {unknown[0]} isn't an active teammate.")
            out[f.key] = [str(i) for i in dict.fromkeys(ids)]
        elif f.kind == "weekday":
            if not isinstance(value, int) or not 0 <= value <= 6:
                raise Unprocessable(f"{f.label}: pick a day of the week.")
            out[f.key] = value
        else:
            if not isinstance(value, int | float) or (f.min is not None and value < f.min) or (f.max is not None and value > f.max):
                raise Unprocessable(f"{f.label}: use a number from {f.min} to {f.max}.")
            out[f.key] = value
    return out


async def view(session: AsyncSession, actor: Actor) -> AlertRules:
    stored = {r.key: r for r in (await session.scalars(select(AlertRuleRecord))).all()}
    active = await _active(session)
    plan = (await plan_service.context(session))[0].settings
    rules = []
    for rule in RULES:
        row = stored.get(rule.key)
        updated_by = PersonRef(id=row.updated_by_id, name=active[row.updated_by_id]) if row and row.updated_by_id in active else None
        rules.append(AlertRule(
            key=rule.key, label=rule.label, description=described(rule, plan), who=rule.who, enabled=row.enabled if row else rule.starts_on,
            settings=merged(rule, row.settings if row else None), updated_by=updated_by, updated_at=row.updated_at if row else None,
            fields=[AlertSettingField(key=f.key, label=f.label, kind=f.kind, hint=f.hint, unit=f.unit, min=f.min, max=f.max) for f in rule.fields],
        ))  # fmt: skip
    return AlertRules(rules=rules, people=[PersonRef(id=i, name=n) for i, n in active.items()], can_edit=can_edit(actor))


async def save(session: AsyncSession, actor: Actor, key: str, body: AlertRuleUpdate) -> AlertRules:
    if not can_edit(actor):
        raise Forbidden("Only admins and the Head of Sales change alert rules.")
    rule = BY_KEY.get(key)
    if rule is None:
        raise NotFound("No such alert rule.")
    active = await _active(session)
    settings = _clean(rule, body.settings, active)
    if key in SCORECARD_RULES:
        chosen = [uuid.UUID(v) for f in rule.fields if f.kind == "people" for v in settings[f.key]]
        if outsiders := [active[i] for i in chosen if i not in await _managers(session, chosen)]:
            raise Unprocessable(f"These alerts show people's scorecards, so only admins and whoever manages the team can get them: {outsiders[0]} can't.")
    row = await session.get(AlertRuleRecord, key)
    if row is None:
        row = AlertRuleRecord(key=key)
        session.add(row)
    row.enabled, row.settings, row.updated_by_id, row.updated_at = body.enabled, settings, actor.user_id, datetime.now(UTC)
    await session.commit()
    return await view(session, actor)


async def switched_on(session: AsyncSession) -> list[tuple[RuleDef, dict[str, Any]]]:
    """The rules the hourly run checks: switched on, or on from the start and never switched off."""
    rows = {r.key: r for r in (await session.scalars(select(AlertRuleRecord))).all()}
    return [(rule, merged(rule, rows[rule.key].settings if rule.key in rows else None)) for rule in RULES
            if not rule.on_event and (rows[rule.key].enabled if rule.key in rows else rule.starts_on)]  # fmt: skip


async def settings_if_on(session: AsyncSession, key: str) -> dict[str, Any] | None:
    """A rule's settings when it's on, else None; for the rules sent as things happen."""
    rule, row = BY_KEY[key], await session.get(AlertRuleRecord, key)
    on = row.enabled if row else rule.starts_on
    return merged(rule, row.settings if row else None) if on else None
