"""The alerts due now from the rules that are switched on. The legacy job delivers them (bell, phone push) and creates any tasks."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts import evaluate, rules
from gtm.modules.alerts.schemas import Alert


async def due_alerts(session: AsyncSession, now: datetime | None = None) -> list[Alert]:
    enabled = await rules.switched_on(session)
    if not enabled:
        return []
    return await evaluate.run_checks(session, enabled, now)
