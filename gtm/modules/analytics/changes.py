"""Date-of-meeting and amount edits, read back from the deal's activity log.

The classic deal page logs every edit as a system activity whose text reads
"close_date_est: 2026-11-15 → 2026-12-10" or "value: 50000 → 130000". That
history is how a date's pushes and an amount's changes are counted (the log
keeps no history of the real close date).
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.tables import activities

_LINE = re.compile(r"^\s*(close_date_est|value):\s*(.*?)\s*→\s*(.*?)\s*$")


@dataclass(frozen=True)
class Change:
    deal_id: uuid.UUID
    at: datetime
    field: str
    before: date | float | None
    after: date | float | None

    @property
    def pushed(self) -> bool:
        """The date of meeting moved later (a first date set from nothing isn't a push)."""
        return self.field == "close_date_est" and isinstance(self.before, date) and isinstance(self.after, date) and self.after > self.before

    @property
    def amount_delta(self) -> float:
        if self.field != "value":
            return 0.0
        return float(self.after or 0) - float(self.before or 0)


def _parse(field: str, text: str) -> date | float | None:
    text = text.strip()
    if not text or text.lower() in {"none", "null", "—", "-"}:
        return None
    try:
        return date.fromisoformat(text[:10]) if field == "close_date_est" else float(re.sub(r"[^\d.\-]", "", text))
    except ValueError:
        return None


def parse(deal_id: uuid.UUID, at: datetime, content: str | None) -> Change | None:
    match = _LINE.match(content or "")
    if not match:
        return None
    field = match.group(1)
    return Change(deal_id, at, field, _parse(field, match.group(2)), _parse(field, match.group(3)))


async def field_changes(session: AsyncSession, deal_ids: list[uuid.UUID]) -> list[Change]:
    if not deal_ids:
        return []
    a = activities
    rows = await session.execute(
        select(a.c.deal_id, a.c.created_at, a.c.content)
        .where(a.c.type == "field_change", a.c.deal_id.in_(deal_ids), a.c.content.op("~")(r"^\s*(close_date_est|value):"))
        .order_by(a.c.created_at)
    )
    return [change for row in rows.all() if (change := parse(row.deal_id, row.created_at, row.content))]
