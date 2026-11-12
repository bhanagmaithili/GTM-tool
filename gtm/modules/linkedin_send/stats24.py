"""Each rep's last 24 hours, for admins (Rakesh, 12 Nov 2026): what the CRM took in (from the intake log, one grouped query) and what the rep's own Watchtower says
it did (the X-Beacon-Stats header, 0.4.8 and later). The header is untrusted input: size-limited, whitelisted keys, numbers clamped, and nothing here ever raises."""
from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.intake_log import DROPPED, DUPLICATE, MATCHED, SUGGESTED
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.models_log import LinkedInIntakeLogRecord
from gtm.modules.linkedin_send.schemas import ExtStats24, RepLast24
from gtm.modules.outreach.linkedin_touch import _activities

_L = LinkedInIntakeLogRecord
UNCHECKED = "unchecked"  # verify.UNCHECKED: not imported, verify imports the views' siblings
MAX_HEADER_BYTES = 600
MAX_NUMBER = 10_000_000
WINDOW = timedelta(hours=24)
READS = ("sweep_sent", "connections", "monitor", "observed")  # what the CRM took in: diag, health and events are left out
_GROUPS = {"t": ("pv", "cc", "pf", "rows", "msg"), "ok": ("obs", "sweep", "conn", "mon", "diag"), "fail": ("req", "rows")}


def _number(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return max(0, min(int(value), MAX_NUMBER)) if abs(value) < 1e15 else None


def _when(value: Any) -> str | None:
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) and len(value) <= 40 else None
    except ValueError:
        return None
    return at.astimezone(timezone.utc).replace(tzinfo=None).isoformat() if at and at.tzinfo else (at.isoformat() if at else None)


def parse(raw: str | None) -> dict[str, Any] | None:
    """The header as a small clean dict, or None for anything missing, oversize, malformed or empty. Never raises."""
    try:
        if not raw or len(raw.encode("utf-8", "ignore")) > MAX_HEADER_BYTES:
            return None
        body = json.loads(raw)
        if not isinstance(body, dict):
            return None
        found: dict[str, Any] = {}
        for key in ("w", "drop"):
            if (number := _number(body.get(key))) is not None:
                found[key] = number
        for group, names in _GROUPS.items():
            part = body.get(group)
            numbers = {name: n for name in names if isinstance(part, dict) and (n := _number(part.get(name))) is not None}
            if numbers:
                found[group] = numbers
        if last := _when(body.get("last_ok")):
            found["last_ok"] = last
        return found or None
    except Exception:  # noqa: BLE001
        return None


def note(rep: LinkedInSendRepRecord, raw_header: str | None, now: datetime) -> bool:
    """Keeps what this rep's Watchtower said about its last 24 hours. Nothing sent (an older Watchtower) or nothing usable leaves what was there."""
    found = parse(raw_header)
    if found is None:
        return False
    rep.stats24, rep.stats24_at = found, now
    return True


def _ext(rep: LinkedInSendRepRecord | None) -> ExtStats24 | None:
    data = rep.stats24 if rep is not None and isinstance(rep.stats24, dict) and rep.stats24_at else None
    if data is None:
        return None
    tracked, ok, failed = (data.get(name) or {} for name in ("t", "ok", "fail"))
    return ExtStats24(
        window_h=data.get("w", 24), profile_visits=tracked.get("pv", 0), connect_clicks=tracked.get("cc", 0), pending_flips=tracked.get("pf", 0), rows_read=tracked.get("rows", 0), messages=tracked.get("msg", 0),
        posted_ok=sum(ok.values()), ok_observed=ok.get("obs", 0), ok_sweep=ok.get("sweep", 0), ok_connections=ok.get("conn", 0), ok_monitor=ok.get("mon", 0), ok_diag=ok.get("diag", 0),
        failed_requests=failed.get("req", 0), failed_rows=failed.get("rows", 0), dropped=data.get("drop", 0), last_ok=data.get("last_ok"), reported_at=rep.stats24_at,
    )  # fmt: skip


async def intake(session: AsyncSession, now: datetime) -> dict[uuid.UUID, RepLast24]:
    """Every rep's last 24 hours of the intake log, in one grouped query (rep, verdict, reason)."""
    rows = (await session.execute(
        select(_L.rep_user_id, _L.verdict, _L.verdict_detail, func.count(), func.max(_L.received_at)).where(_L.received_at >= now - WINDOW, _L.endpoint.in_(READS)).group_by(_L.rep_user_id, _L.verdict, _L.verdict_detail)
    )).all()  # fmt: skip
    found: dict[uuid.UUID, RepLast24] = {}
    reasons: dict[uuid.UUID, Counter[str]] = {}
    for rep, verdict, reason, count, last in rows:
        mine = found.setdefault(rep, RepLast24())
        mine.received += count
        if verdict in (MATCHED, DROPPED, SUGGESTED, DUPLICATE):
            setattr(mine, verdict, getattr(mine, verdict) + count)
        if verdict == DROPPED:
            reasons.setdefault(rep, Counter())[reason or "no reason"] += count
        if mine.last_post_at is None or last > mine.last_post_at:
            mine.last_post_at = last
    for rep, counter in reasons.items():
        found[rep].top_drop = counter.most_common(1)[0][0]
    return found


async def settled(session: AsyncSession, now: datetime) -> dict[uuid.UUID, tuple[int, int]]:
    """Each rep's LinkedIn touches in 24 hours: logged through Watchtower, and settled on their word. One grouped query."""
    meta = _activities.c.metadata
    rows = (await session.execute(
        select(_activities.c.created_by_id, func.count().filter(meta["via"].astext == "watchtower"), func.count().filter(meta["marked"].astext == UNCHECKED))
        .where(_activities.c.type == "linkedin", _activities.c.created_at >= now - WINDOW, _activities.c.created_by_id.is_not(None)).group_by(_activities.c.created_by_id)
    )).all()  # fmt: skip
    return {rep: (through, word) for rep, through, word in rows}


async def for_reps(session: AsyncSession, reps: dict[uuid.UUID, LinkedInSendRepRecord], rep_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, RepLast24]:
    """Two statements for everyone: the intake log and the touches."""
    taken, done = await intake(session, now), await settled(session, now)
    out: dict[uuid.UUID, RepLast24] = {}
    for rep_id in rep_ids:
        mine = taken.get(rep_id, RepLast24())
        mine.settled_watchtower, mine.settled_unchecked = done.get(rep_id, (0, 0))
        mine.ext = _ext(reps.get(rep_id))
        out[rep_id] = mine
    return out
