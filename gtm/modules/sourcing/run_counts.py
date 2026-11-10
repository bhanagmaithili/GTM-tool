"""What a research run's counts record when it ends (split out of runs.py)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from gtm.modules.sourcing import ingest
from gtm.modules.sourcing.models import StudioRunRecord


def counts_of(run: StudioRunRecord, output: dict[str, Any] | None, tally: ingest.Tally | None, now: datetime, *, partial: bool) -> dict[str, Any]:
    output = output or {}
    accounts = output.get("accounts") if isinstance(output.get("accounts"), list) else []
    cross = output.get("cross_routed") if isinstance(output.get("cross_routed"), list) else []
    return {
        **(run.counts or {}),
        "rounds": output.get("rounds"),
        "researched_count": output.get("researched_count"),
        "qualified_count": output.get("qualified_count", len(accounts)),
        "cross_routed_count": len(cross),
        "skipped_known_count": output.get("skipped_known_count"),
        "crm_duplicates_dropped": tally.duplicates_dropped if tally else 0,
        "possible_duplicates": tally.possible_duplicates if tally else 0,
        "routed_to_existing": tally.routed_to_existing if tally else 0,
        "inserted": tally.inserted if tally else 0,
        "others_stored": tally.others_stored if tally else 0,
        "exa_fallbacks": output.get("exa_fallbacks"),
        "sources_used": output.get("sources_used") if isinstance(output.get("sources_used"), list) else [],
        "duration_sec": int((now - run.started_at).total_seconds()) if run.started_at else None,
        "partial": partial,
    }
