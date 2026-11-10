"""Studio asks the CRM which companies it already knows, before it spends research on them (decision of 10 Nov: the run no longer has to carry the whole list).

The answers come from the same rules as the skip list research was sent and the gate applies on hand-back (``sourcing.known``), read for only the
candidates asked about. It reads and tells; the one thing it writes is the run's counts, when Studio names the run, so the run log shows the lookup was used.
"""
from __future__ import annotations

import time
import uuid
from collections import deque
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import known
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

MAX_CANDIDATES = 200
# Calls a token may make a minute to this route. Counted in each worker process, so across workers the true ceiling is a few times this: it stops a stuck agent looping, not a determined caller.
CALLS_PER_MINUTE = 120
WINDOW_SECONDS = 60.0

_calls: dict[str, deque[float]] = {}


def too_many(token_id: str, now: float | None = None) -> float | None:
    """None if this call may go ahead (and counts it), else the seconds to wait."""
    moment = time.monotonic() if now is None else now
    recent = _calls.setdefault(token_id, deque())
    while recent and moment - recent[0] >= WINDOW_SECONDS:
        recent.popleft()
    if len(recent) >= CALLS_PER_MINUTE:
        return max(1.0, WINDOW_SECONDS - (moment - recent[0]))
    recent.append(moment)
    return None


def forget_calls() -> None:
    _calls.clear()


async def lookup(session: AsyncSession, today: Any, candidates: list[tuple[str, str]], run_id: uuid.UUID | None, now: datetime) -> list[dict[str, Any]]:
    skip = await known.build(session, today, known.candidates_from(candidates))
    answers = [known.verdict_for(skip, domain, name) for domain, name in candidates]
    if run_id is not None:
        run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.id == run_id, StudioRunRecord.status.in_(ACTIVE_RUN_STATES)).with_for_update())
        if run is not None:
            counts = dict(run.counts or {})
            counts["lookup_calls"] = int(counts.get("lookup_calls") or 0) + 1
            counts["lookup_asked"] = int(counts.get("lookup_asked") or 0) + len(answers)
            counts["lookup_known"] = int(counts.get("lookup_known") or 0) + sum(1 for answer in answers if answer["known"])
            run.counts = counts
            await session.commit()
    return answers
