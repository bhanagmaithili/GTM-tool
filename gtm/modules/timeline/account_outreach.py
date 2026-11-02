"""What the account list's Outreach column shows (spec 37): the counts from the rollup, and how people answered, read as the People tab reads it."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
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
    """Accounts with nobody in a campaign are left out: their column shows the last touch instead."""
    if not account_ids:
        return {}
    cutoff = late_before(now)
    rollup = account_rollup(cutoff).subquery()
    rows = (await session.execute(select(rollup).where(rollup.c.company_id.in_(account_ids)))).all()
    if not rows:
        return {}
    ids = [row.company_id for row in rows]
    late = late_runs(cutoff).subquery()
    kinds: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    oldest: dict[uuid.UUID, datetime] = {}
    for company_id, kind, due_at in await session.execute(select(late.c.company_id, late.c.kind, late.c.due_at).where(late.c.company_id.in_(ids))):
        kinds[company_id][kind] += 1
        oldest[company_id] = min(oldest.get(company_id, due_at), due_at)
    people = list((await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_(ids)))).all())
    answers: dict[uuid.UUID, list[builder.PersonRow]] = defaultdict(list)
    for person, row in await campaign.read(session, people):
        answers[person.company_id].append(row)
    found = {}
    for row in rows:
        said = builder.summarize(answers[row.company_id])
        found[row.company_id] = {
            "status": row.status, "total": int(row.total or 0), "done": int(row.done or 0), "late": int(row.late or 0), "positive": said["positive"], "negative": said["negative"],
            "late_detail": _late_detail(kinds[row.company_id], oldest[row.company_id], now) if row.company_id in oldest else None,
        }  # fmt: skip
    return found
