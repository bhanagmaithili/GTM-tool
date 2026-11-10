"""How many Exa searches a research run may make, and a note when it made more (Rakesh, 10 Nov: the sourcing agent must not overspend).

The limit is a motion setting (``exa_searches_per_run``, a count of search calls, not page contents, to match Studio's usage.exa_searches). A real run is sent it as
``limits.exa_searches_per_run``; a CRM Test run is sent the smaller of that and TEST_RUN_EXA_SEARCHES. The CRM doesn't stop a run: Studio holds the cap, and when a
finished run reports more searches than it was sent, the run log gets an issue saying so.
"""
from __future__ import annotations

from typing import Any

from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import DEFAULT_MOTION, TEST_RUN_EXA_SEARCHES

OVER = "exa_over_cap"


def cap_for(run: StudioRunRecord, motion_settings: dict[str, Any]) -> int:
    cap = motion_settings.get("exa_searches_per_run")
    cap = cap if isinstance(cap, int) and not isinstance(cap, bool) and cap > 0 else int(DEFAULT_MOTION["exa_searches_per_run"])  # type: ignore[call-overload]
    return min(cap, TEST_RUN_EXA_SEARCHES) if run.is_test else cap


def note_overspend(run: StudioRunRecord) -> None:
    """Add a run-log issue when the run's own usage is over the cap it was sent. Nothing else changes."""
    cap, used = (run.counts or {}).get("exa_searches_cap"), (run.usage or {}).get("exa_searches")
    if not isinstance(cap, int) or isinstance(used, bool) or not isinstance(used, (int, float)) or used <= cap:
        return
    health = dict(run.health) if isinstance(run.health, dict) else {}
    issues = [issue for issue in (health.get("issues") or []) if not (isinstance(issue, dict) and issue.get("type") == OVER)]
    issues.append({"step": "crm", "type": OVER, "error": f"Studio reported {int(used)} Exa searches; the run was sent a limit of {cap}.", "recovered": False})
    run.health = {**health, "issues": issues}
    run.counts = {**(run.counts or {}), "exa_searches_over_cap": int(used)}
