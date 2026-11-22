"""Phase 2 pilot (AI answers, Technical SEO audit): the values the setup page SHOWS but never saves (read-only fields) and the preflight table. Reads only; nothing here writes, sends, posts or spends.

``readonly_values(session, section)``  computed text for a read-only field: BeaconTrack prompts watched, the Search Console property. Blank when unknown (the page says "not connected").
``preflight(type_key)``                 [{key, input, source, state, detail}]: what the monitor / audit needs. Rows ask hand B's ``audits_in_ai_answers.preflight`` and hand C's ``audits_in_site.preflight`` when those modules exist;
                                        until then every row is 'to_build' (never 'ready' on a guess).
"""
from __future__ import annotations

import importlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_plan.metric_models import MetricValueRecord

NOT_CONNECTED = "Not connected"
SECTION = {"ai_answers": "AI-answers tracking", "audit": "Audit"}
ROWS: dict[str, tuple[tuple[str, str, str], ...]] = {  # type key -> (key, input, source)
    "ai_answers": (("run_date", "Run date", "BeaconTrack weekly read"), ("items", "Answers read (text and cited URLs)", "BeaconTrack"), ("beacon_domains", "Beacon's own domains", "Site map"),
                   ("competitors", "Competitors tracked", "This channel's setup"), ("engines", "Engines", "This channel's setup")),
    "audit": (("pages", "Pages (the list to audit)", "Site map and Search Console pages"), ("naming_rules", "Default meta and naming rules", "House style on the channel"),
              ("known_urls", "Approved facts and known URLs", "Approved facts; site map"), ("max_link_checks", "Maximum links to check", "Fixed at 50 per run")),
}
HOOKS = {"ai_answers": "gtm.modules.marketing_plan.audits_in_ai_answers", "audit": "gtm.modules.marketing_plan.audits_in_site"}


async def readonly_values(session: AsyncSession, section: str) -> dict[str, str]:
    """Computed text per read-only key of a section; '' when unknown."""
    if section == "AI-answers tracking":
        row = await session.scalar(select(MetricValueRecord).where(MetricValueRecord.metric_key == "beacontrack_prompts_tracked").order_by(MetricValueRecord.as_of.desc()).limit(1))
        text = f"{int(row.value)} prompts, read {row.as_of:%d %b}" if row is not None else ""
        return {"prompts_watched": text}
    if section == "Audit":
        site = await session.scalar(select(GoogleSyncSettings.gsc_site).limit(1))
        return {"property": site or ""}
    return {}


def preflight(type_key: str | None) -> list[dict[str, Any]]:
    rows = [{"section": SECTION.get(type_key or "", ""), "key": k, "input": i, "source": s, "state": "to_build", "detail": "Not built yet."} for k, i, s in ROWS.get(type_key or "", ())]
    try:
        hook = importlib.import_module(HOOKS[type_key or ""]).preflight
    except (KeyError, ImportError, AttributeError):
        return rows
    try:
        answers = {a["key"]: a for a in hook() if isinstance(a, dict) and "key" in a}
    except Exception:  # noqa: BLE001 - a failing dry run shows as not built, never breaks the page
        return rows
    return [{**r, **{k: answers[r["key"]][k] for k in ("state", "detail") if k in answers.get(r["key"], {})}} for r in rows]
