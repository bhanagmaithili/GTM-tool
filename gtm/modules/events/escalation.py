"""Who is told when an event item stays overdue: the settings the ``checklist_overdue`` alert ladder reads, shown and saved from Events settings.

There is no second copy: this reads and writes the alert rule's own settings (the owner step, the first and last escalation lists for marketing and sales items, and the
days). Saving never changes whether the alert is on; that switch stays in the alerts catalog. Nothing here sends anything.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts import rules as alert_rules
from gtm.modules.alerts.catalog import BY_KEY
from gtm.modules.alerts.models import AlertRuleRecord
from gtm.modules.events.escalation_schemas import EscalationChange, EscalationSide, EscalationView
from gtm.platform.errors import Unprocessable

KEY = "checklist_overdue"
MAX_PEOPLE = 8  # a step with more names than this is a broadcast, not an escalation


def _ids(values: Any) -> list[uuid.UUID]:
    out: list[uuid.UUID] = []
    for value in values or []:
        try:
            out.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return out


async def view(session: AsyncSession) -> EscalationView:
    rule = BY_KEY[KEY]
    row = await session.get(AlertRuleRecord, KEY)
    settings = alert_rules.merged(rule, row.settings if row else None)
    return EscalationView(
        alert_enabled=row.enabled if row else rule.starts_on,
        owner_after_days=int(settings["owner_after_days"]), first_after_days=int(settings["first_after_days"]), last_after_days=int(settings["last_after_days"]),
        marketing=EscalationSide(first=_ids(settings["first_notify"]), last=_ids(settings["last_notify"])),
        sales=EscalationSide(first=_ids(settings["sales_first_notify"]), last=_ids(settings["sales_last_notify"])),
        updated_at=row.updated_at if row else None,
    )  # fmt: skip


def _check_days(owner: int, first: int, last: int) -> None:
    if not owner <= first:
        raise Unprocessable("The owner is told first: the first escalation can't come before the owner's reminder.")
    if not first < last:
        raise Unprocessable("The last escalation must come after the first: use more days for the last step.")


async def save(session: AsyncSession, actor_id: uuid.UUID, body: EscalationChange) -> EscalationView:
    """Replace the ladder's days and lists. The alert's on/off state is left exactly as it was (a missing row is created OFF)."""
    rule = BY_KEY[KEY]
    active = await alert_rules._active(session)
    for label, side in (("Marketing items", body.marketing), ("Sales items", body.sales)):
        for step, people in (("first told", side.first), ("last told", side.last)):
            if len(people) > MAX_PEOPLE:
                raise Unprocessable(f"{label}, {step}: name at most {MAX_PEOPLE} people.")
            if gone := [p for p in people if p not in active]:
                raise Unprocessable(f"{label}, {step}: {gone[0]} isn't an active teammate.")
        if side.first and set(side.first) == set(side.last):
            raise Unprocessable(
                f"{label}: the first and last step name the same people, so the escalation would add no one new."
            )
    _check_days(body.owner_after_days, body.first_after_days, body.last_after_days)
    row = await session.get(AlertRuleRecord, KEY)
    stored = alert_rules.merged(rule, row.settings if row else None)
    stored.update(
        owner_after_days=body.owner_after_days, first_after_days=body.first_after_days, last_after_days=body.last_after_days,
        first_notify=[str(p) for p in dict.fromkeys(body.marketing.first)], last_notify=[str(p) for p in dict.fromkeys(body.marketing.last)],
        sales_first_notify=[str(p) for p in dict.fromkeys(body.sales.first)], sales_last_notify=[str(p) for p in dict.fromkeys(body.sales.last)],
    )  # fmt: skip
    cleaned = alert_rules._clean(rule, stored, active)  # the catalog's own bounds (days, active people)
    if row is None:
        row = AlertRuleRecord(key=KEY, enabled=rule.starts_on)
        session.add(row)
    row.settings, row.updated_by_id, row.updated_at = cleaned, actor_id, datetime.now(UTC)
    await session.commit()
    return await view(session)


__all__ = ["KEY", "save", "view"]
