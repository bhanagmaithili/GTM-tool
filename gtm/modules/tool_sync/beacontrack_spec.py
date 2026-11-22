"""BeaconTrack (A4-2, row 4): once a week, the previous finished week's AI-answer checks per engine into the AEO numbers. Read only, OFF until Rakesh pastes the project URL and the publishable key and picks the tables.

The tables are not known in advance: Test connection lists what the key can see, an admin types the prompts and answers table names, and only those two are ever read. The answers go through the same writer as the AI answers audit
(gtm/modules/marketing_plan/aeo_metrics.py): aeo_<engine>_mentions / _citations / _prompts_checked / _share_of_voice, as of the week's Sunday. A typed number for the same key and day wins.
UNVERIFIED against the real project (see gtm/integrations/beacontrack.py).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import beacontrack as bt
from gtm.integrations.beacontrack import BeaconTrack
from gtm.integrations.brevo import ToolError
from gtm.modules.marketing_plan import aeo_metrics
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tool_sync import beacontrack_tiles
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec
from gtm.platform.types import utc_now_naive


def _client(values: dict[str, str]) -> BeaconTrack:
    return BeaconTrack(values["project_url"], values["anon_key"], values.get("prompts_table"), values.get("answers_table"))


def _check(values: dict[str, str]) -> None:
    """Refused on save, before anything is stored or sent."""
    if values.get("project_url"):
        bt.check_url(values["project_url"])
    if values.get("anon_key"):
        bt.check_key(values["anon_key"])
    for name in ("prompts_table", "answers_table"):
        if values.get(name) and not bt.TABLE.match(values[name]):
            raise ToolError("A table name may only have lower-case letters, digits and underscores.")


async def client_of(session: AsyncSession) -> BeaconTrack | None:
    """The connected BeaconTrack client for a run-time read (the AI answers monitor), or None when it is switched off or a field is not saved. Read only; nothing is inserted."""
    from gtm.modules.tool_sync import service  # noqa: PLC0415 - service imports the registry, which imports this module

    row = await service.peek(session, "beacontrack")
    if not row.enabled or not service._ready(SPEC, row):  # noqa: SLF001 - the same readiness test the weekly sync uses
        return None
    return SPEC.make_client(service._values(SPEC, row))  # noqa: SLF001


async def _test(client: BeaconTrack) -> str:
    listed = await client.tables()
    if listed is None:
        return "working: connected, but Supabase does not list its tables to this key. Type the two table names yourself."
    names = ", ".join(sorted(listed)) or "none"
    chosen = [f"{t}: {', '.join(listed[t])}" for t in (client.prompts_table, client.answers_table) if t and t in listed]
    return f"working: {len(listed)} tables or views are exposed: {names}." + (f" Chosen: {'; '.join(chosen)}." if chosen else " Choose the prompts and answers tables below, then save.")


def _flag(value: Any) -> int:
    """A yes/no that may be a bool, a number, a null, or text (a cited URL counts as yes; false/no/0/null/empty as no)."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return 1 if value > 0 else 0
    return 0 if str(value or "").strip().lower() in ("", "false", "f", "no", "n", "0", "null", "none", "nan") else 1


def engines_block(rows: list[dict[str, Any]], columns: list[str], sunday: date) -> list[dict[str, Any]]:
    """One entry per engine: how many prompts were checked, how many answers named Beacon, how many cited it."""
    engine, mention, cite, prompt = (bt.pick(columns, w) for w in (bt.ENGINE_COLUMNS, bt.MENTION_COLUMNS, bt.CITE_COLUMNS, bt.PROMPT_COLUMNS))
    missing = [label for label, col in (("engine", engine), ("mentioned", mention)) if col is None]
    if missing:
        raise ToolError(f"The answers table has no column for: {', '.join(missing)}. Its columns: {', '.join(columns) or 'none seen'}.")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get(engine) or "").strip():
            groups[str(row[engine]).strip()].append(row)
    return [
        {
            "engine": name,
            "prompts_checked": len({r.get(prompt) for r in group}) if prompt else len(group),
            "mentioned": sum(_flag(r.get(mention)) for r in group),
            **({"cited": sum(_flag(r.get(cite)) for r in group)} if cite else {}),
            "checked_on": sunday.isoformat(),
        }
        for name, group in sorted(groups.items())
    ]


async def _fetch(client: BeaconTrack, monday: date) -> list[Site]:
    if not client.answers_table:
        raise ToolError("Choose the prompts and answers tables first (run Test connection to see them).")
    count = await client.prompt_count()
    return [Site("aeo_prompts_tracked", float(count), "count"), Site("beacontrack_prompts_tracked", float(count), "count")] if count is not None else []  # the second is the one the A. Be found tile reads


async def _pull(session: AsyncSession, client: BeaconTrack, monday: date) -> dict[str, int]:
    rows, columns = await client.week_answers(monday)
    block = engines_block(rows, columns, monday + timedelta(days=6))
    skipped = await aeo_metrics.take_in(session, {"engines": block}, utc_now_naive(), source=aeo_metrics.BEACONTRACK_SOURCE)
    await session.flush()
    sunday = datetime.combine(monday + timedelta(days=6), datetime.min.time())
    written = await session.scalar(select(func.count()).select_from(MetricValueRecord).where(MetricValueRecord.source == aeo_metrics.BEACONTRACK_SOURCE, MetricValueRecord.as_of == sunday, MetricValueRecord.metric_key.startswith("aeo_", autoescape=True), MetricValueRecord.metric_key != "aeo_prompts_tracked"))  # the prompts count is already in "written"
    tiles = await beacontrack_tiles.write(session, block, sunday)
    return {"aeo_answers_read": len(rows), "aeo_engines": len(block), "aeo_skipped": len(skipped), "aeo_numbers_written": (written or 0) + tiles}


SPEC = ToolSpec(
    tool="beacontrack",
    label="BeaconTrack (AI answers)",
    about="Reads BeaconTrack's tracked prompts and the answers each AI engine gave, once a week (read only, through its Supabase API), into the AI answers numbers. Use the publishable (anon) key only; a secret key is refused. Nothing is written to BeaconTrack.",
    fields=(
        Field("project_url", "Supabase project URL (https://<project>.supabase.co)"),
        Field("anon_key", "Supabase publishable (anon) key", secret=True),
        Field("prompts_table", "Prompts table (optional; choose after Test connection)", optional=True),
        Field("answers_table", "Answers table (choose after Test connection)", optional=True),
    ),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    pull=_pull,
    check=_check,
    csv_fallback="Type the numbers in Control panel > Edit tiles and numbers, or have the AI answers audit send them.",
    keys=("aeo_prompts_tracked", "beacontrack_prompts_tracked"),
)
