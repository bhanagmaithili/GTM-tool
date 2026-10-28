"""Alert rules in Settings: everyone sees them; admins and the Head of Sales switch them on and set who hears."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.alerts import rules
from gtm.modules.alerts.schemas import AlertRules, AlertRuleUpdate
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("/rules", response_model=AlertRules)
async def get_alert_rules(session: DbSession, actor: CurrentActor) -> AlertRules:
    return await rules.view(session, actor)


@router.put("/rules/{key}", response_model=AlertRules)
async def save_alert_rule(key: str, body: AlertRuleUpdate, session: DbSession, actor: CurrentActor) -> AlertRules:
    return await rules.save(session, actor, key, body)
