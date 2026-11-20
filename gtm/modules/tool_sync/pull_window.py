"""What a tool's pull says besides numbers, and how far back a dry run may look.

A pull returns counts (numbers) and may add ``notes``: plain sentences about what it found, for a tool whose result is people and not a metric (the LinkedIn lead forms). The notes are kept on the run row
beside the counts and shown on the card in place of the generic numbers line. A dry run of such a tool may look 1, 7 or 30 days back (``ToolSpec.dry_days``); a real run always reads its one scheduled period.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.tool_sync.spec import ToolSpec
from gtm.platform.errors import Unprocessable

IS_DRY: ContextVar[bool] = ContextVar("tool_sync_is_dry", default=False)  # a pull may read more freely when nothing will be kept
_KEPT = ("leads_", "aeo_")
_KEPT_NAMES = ("forms", "forms_failed", "responses", "pull_switch_off")


def start_point(settings: dict[str, Any] | None) -> datetime | None:
    """The tool's pull cursor (settings key ``pull_since``), as the card shows it; None while none is set."""
    try:
        moment = datetime.fromisoformat(str((settings or {}).get("pull_since") or ""))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def dry_period(spec: ToolSpec, today: date, days: int | None, default: date) -> date:
    if days is None or not spec.dry_days:
        return default
    if days not in spec.dry_days:
        raise Unprocessable(f"A dry run can look back {', '.join(str(d) for d in spec.dry_days)} days.")
    return today - timedelta(days=days)


async def pulled(spec: ToolSpec, session: AsyncSession, client: Any, period: date, dry: bool) -> tuple[dict[str, float], list[str]]:
    if not spec.pull:
        return {}, []
    token = IS_DRY.set(dry)
    try:
        got = await spec.pull(session, client, period)
    finally:
        IS_DRY.reset(token)
    notes = [str(n) for n in got.get("notes") or []]
    return {k: float(v) for k, v in got.items() if k != "notes"}, notes


def kept(numbers: dict[str, float], notes: list[str]) -> dict[str, Any]:
    """The pull counts a recorded run keeps (and its notes)."""
    out: dict[str, Any] = {k: v for k, v in numbers.items() if k.startswith(_KEPT) or k in _KEPT_NAMES}
    return {**out, "notes": notes} if notes else out


def run_fields(counts: dict[str, Any] | None) -> dict[str, Any]:
    """A run row's counts for the view: the numbers, and the notes apart."""
    counts = counts or {}
    return {"counts": {k: v for k, v in counts.items() if k != "notes"}, "notes": [str(n) for n in counts.get("notes") or []]}
