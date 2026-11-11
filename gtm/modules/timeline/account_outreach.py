"""What the account list's Outreach column shows (spec 37): the counts from the rollup, and how people answered, read as the People tab reads it."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.timeline import campaign
from gtm.modules.timeline import touches as builder
from gtm.modules.timeline.pace import late_before, working_days_since
from gtm.modules.timeline.rollup import account_rollup, late_runs

_KIND_WORDS = {"call": ("call", "calls"), "email": ("email", "emails"), "linkedin": ("LinkedIn task", "LinkedIn tasks")}


def _late_detail(kinds: dict[str, int], oldest: datetime, now: datetime) -> str:
    """ "2 calls, 1 LinkedIn task · oldest 4 days" """
    parts = [f"{count} {_KIND_WORDS.get(kind, ('step', 'steps'))[count != 1]}" for kind, count in sorted(kinds.items(), key=lambda item: (-item[1], item[0]))]
    days = working_days_since(oldest, now)
    return f"{', '.join(parts)} · oldest {days} {'day' if days == 1 else 'days'}"


async def for_accounts(session: AsyncSession, account_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, dict[str, Any]]:
    """With no campaign an account still says how people answered, as most replies came before any campaign here. Only an account nobody was ever in a campaign at or reached is left out."""
    if not account_ids:
        return {}
    cutoff = late_before(now)
    rollup = account_rollup(cutoff, account_ids).subquery()
    rows = {row.company_id: row for row in await session.execute(select(rollup).where(rollup.c.company_id.in_(account_ids)))}
    late = late_runs(cutoff, account_ids).subquery()
    kinds: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    oldest: dict[uuid.UUID, datetime] = {}
    for company_id, kind, due_at in await session.execute(select(late.c.company_id, late.c.kind, late.c.due_at).where(late.c.company_id.in_(list(rows)))):
        kinds[company_id][kind] += 1
        oldest[company_id] = min(oldest.get(company_id, due_at), due_at)
    answers = await campaign.rows_by_account(session, account_ids)
    found = {}
    for account_id in account_ids:
        said = builder.summarize(answers.get(account_id, []))
        people = {"positive": said["positive"], "negative": said["negative"], "people": said["people"], "reached": said["reached"]}
        row = rows.get(account_id)
        if row:
            found[account_id] = {
                "status": row.status, "total": int(row.total or 0), "done": int(row.done or 0), "late": int(row.late or 0), **people,
                "late_detail": _late_detail(kinds[account_id], oldest[account_id], now) if account_id in oldest else None,
            }  # fmt: skip
        elif said["reached"]:
            found[account_id] = {"status": "none", "total": 0, "done": 0, "late": 0, **people, "late_detail": None}
    return found
