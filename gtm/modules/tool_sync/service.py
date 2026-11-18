"""The generic engine: save a tool's keys sealed, test it, read one period, write it into the metric store, and run the due tools on a schedule.

Same rules as the Google sync: off by default; read-only toward the tool; a number someone typed or imported is never overwritten (skipped and counted); a rerun changes only
this job's own rows; a dry run reads and matches then undoes its writes; a failure is a run row and one task for a person; nothing is written outside the metric values,
the two tool tables and that task.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.modules.google_sync.service import _admin_fallback
from gtm.modules.marketing_assets import metrics_parse as mp
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tasks.repo import tasks
from gtm.modules.tool_sync.models import ToolConnection, ToolSyncRun
from gtm.modules.tool_sync.registry import SPECS
from gtm.modules.tool_sync.schemas import (
    ToolConnectionList,
    ToolConnectionView,
    ToolDryRunResult,
    ToolFieldView,
    ToolRunView,
    ToolTestResult,
)
from gtm.modules.tool_sync.spec import Site, ToolSpec
from gtm.platform import workspace
from gtm.platform.config import get_settings
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.secrets import seal, unseal
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
TASK_SOURCE = "tool_sync"


def spec_of(tool: str) -> ToolSpec:
    if tool not in SPECS:
        raise NotFound("That tool is not one the CRM can connect.")
    return SPECS[tool]


SOURCE_NAMES = {
    "linkedin_page": "LinkedIn page",
    "linkedin_ads": "LinkedIn ads",
    "reddit_ads": "Reddit ads",
}  # tools whose label heads collide


def source_text(spec: ToolSpec) -> str:
    """The source text on this tool's own rows: distinct per tool ("LinkedIn page sync" and "LinkedIn ads sync", not both "LinkedIn sync")."""
    return f"{SOURCE_NAMES.get(spec.tool) or spec.label.split(' (')[0]} sync"


def old_source_text(spec: ToolSpec) -> str:
    """What the first version wrote (the label's first words), still recognised as this job's own row."""
    return f"{spec.label.split(' (')[0]} sync"


async def peek(session: AsyncSession, tool: str) -> ToolConnection:
    """The tool's row for READING: the saved one, or an empty one that is never added. A list or a status must work on a database with no tool rows, and must not insert."""
    return await session.get(ToolConnection, tool) or ToolConnection(tool=tool, enabled=False, settings={})


async def row_of(session: AsyncSession, tool: str) -> ToolConnection:
    row = await session.get(ToolConnection, tool)
    if row is None:
        row = ToolConnection(tool=tool, enabled=False, settings={})
        session.add(row)
        await session.flush()
    return row


def _secrets(row: ToolConnection) -> dict[str, str]:
    plain = unseal(row.secrets)
    try:
        data = json.loads(plain) if plain else {}
    except ValueError:
        return {}
    return {k: str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def _values(spec: ToolSpec, row: ToolConnection) -> dict[str, str]:
    return {**{k: str(v) for k, v in (row.settings or {}).items()}, **_secrets(row)}


def _ready(spec: ToolSpec, row: ToolConnection) -> bool:
    values = _values(spec, row)
    return all(values.get(f.name) for f in spec.fields if not f.optional)


def can_save_secrets() -> bool:
    return bool((get_settings().token_encryption_key or "").strip())


async def view(session: AsyncSession, spec: ToolSpec) -> ToolConnectionView:
    row = await peek(session, spec.tool)
    values = _values(spec, row)
    runs = (
        await session.scalars(
            select(ToolSyncRun).where(ToolSyncRun.tool == spec.tool).order_by(ToolSyncRun.finished_at.desc()).limit(6)
        )
    ).all()
    return ToolConnectionView(
        tool=spec.tool, label=spec.label, about=spec.about, cadence=spec.cadence, enabled=row.enabled, ready=_ready(spec, row), csv_fallback=spec.csv_fallback,
        fields=[ToolFieldView(name=f.name, label=f.label, secret=f.secret, saved=bool(values.get(f.name)), value=None if f.secret else values.get(f.name)) for f in spec.fields],
        last_synced_at=row.last_synced_at, last_period=row.last_period, last_status=row.last_status, last_error=row.last_error,
        recent=[ToolRunView(period=r.period, kind=r.kind, status=r.status, error=r.error, finished_at=r.finished_at) for r in runs],
    )  # fmt: skip


async def listing(session: AsyncSession) -> ToolConnectionList:
    return ToolConnectionList(
        items=[await view(session, s) for s in SPECS.values()], can_save_secrets=can_save_secrets()
    )


async def save_values(session: AsyncSession, tool: str, given: dict[str, str]) -> ToolConnectionView:
    """Keep the fields that were sent (blank = leave as is). Secrets go in sealed; the CRM refuses when it has no encryption key."""
    spec = spec_of(tool)
    known = {f.name: f for f in spec.fields}
    if unknown := sorted(set(given) - set(known)):
        raise Unprocessable(f"Not a field of this tool: {', '.join(unknown)}.")
    sent = {k: v.strip() for k, v in given.items() if v and v.strip()}
    if spec.check and sent:
        try:
            spec.check({**_values(spec, await peek(session, tool)), **sent})
        except ToolError as error:
            raise Unprocessable(str(error)) from error
    row = await row_of(session, tool)
    if any(known[k].secret for k in sent):
        if not can_save_secrets():
            raise Unprocessable(
                "The CRM has no encryption key set (TOKEN_ENCRYPTION_KEY), so a key cannot be saved safely. Ask whoever deploys to set it."
            )
        row.secrets = seal(json.dumps({**_secrets(row), **{k: v for k, v in sent.items() if known[k].secret}}))
    row.settings = {**(row.settings or {}), **{k: v for k, v in sent.items() if not known[k].secret}}
    await session.flush()
    return await view(session, spec)


async def set_enabled(session: AsyncSession, tool: str, enabled: bool) -> ToolConnectionView:
    spec = spec_of(tool)
    row = await row_of(session, tool)
    if enabled and not _ready(spec, row):
        raise Unprocessable("Save every field first.")
    row.enabled = enabled
    await session.flush()
    return await view(session, spec)


async def _client(session: AsyncSession, spec: ToolSpec):
    row = await row_of(session, spec.tool)
    if not _ready(spec, row):
        raise Unprocessable("Save every field first.")
    return spec.make_client(_values(spec, row))


async def test_connection(session: AsyncSession, tool: str) -> ToolTestResult:
    spec = spec_of(tool)
    try:
        client = await _client(session, spec)
        message = await spec.test(client)
        can, note = spec.scopes_check(client) if spec.scopes_check else (None, None)
        return ToolTestResult(ok=True, message=message, can_write=can, write_note=note)
    except ToolError as error:
        return ToolTestResult(ok=False, message=str(error))


# ---- writing one period ------------------------------------------------------------------------------------------------------------------------------


def period_for(spec: ToolSpec, today: date) -> date:
    """The period a scheduled run reads: yesterday for a daily tool, the Monday of the last finished week for a weekly one."""
    return today - timedelta(days=1) if spec.cadence == "daily" else mp.week_of(today) - timedelta(weeks=1)


def _as_of(spec: ToolSpec, period: date) -> datetime:
    day = period if spec.cadence == "daily" else period + timedelta(days=6)
    return datetime.combine(day, datetime.min.time())


async def write_values(
    session: AsyncSession, as_of: datetime, own: str, sites: list[Site], also: tuple[str, ...] = ()
) -> tuple[int, int]:
    """Site numbers into the metric values. This job's own row (source starts with ``own``) for the same key and day is replaced; one someone else entered for it stays."""
    written, skipped = 0, 0
    for site in sites:
        rows = (
            await session.scalars(
                select(MetricValueRecord).where(
                    MetricValueRecord.metric_key == site.key, MetricValueRecord.as_of == as_of
                )
            )
        ).all()
        if any(not r.source.startswith((own, *also)) for r in rows):
            skipped += 1
            continue
        value = Decimal(str(round(site.value, 4)))
        if rows:
            rows[0].value, rows[0].unit, rows[0].source = value, site.unit, own
        else:
            session.add(
                MetricValueRecord(metric_key=site.key, value=value, unit=site.unit, as_of=as_of, source=own, note=own)
            )
        written += 1
    await session.flush()
    return written, skipped


async def write_sites(session: AsyncSession, spec: ToolSpec, period: date, sites: list[Site]) -> tuple[int, int]:
    return await write_values(session, _as_of(spec, period), source_text(spec), sites, (old_source_text(spec),))


async def sync_period(
    session: AsyncSession, spec: ToolSpec, client: Any, period: date, *, dry_run: bool
) -> ToolDryRunResult:
    sites = await spec.fetch(client, period)
    nested = await session.begin_nested()
    written, skipped = await write_sites(session, spec, period, sites)
    pulled = await spec.pull(session, client, period) if spec.pull else {}
    result = ToolDryRunResult(
        period=period, numbers={**{s.key: s.value for s in sites}, **{k: float(v) for k, v in pulled.items()}}, written=written, skipped_manual=skipped
    )
    await (nested.rollback() if dry_run else nested.commit())
    return result


async def dry_run(session: AsyncSession, tool: str) -> ToolDryRunResult:
    """Never a 500: a refusal from the tool, or anything unexpected, comes back as a plain 422 message the card shows."""
    spec = spec_of(tool)
    try:
        return await sync_period(
            session, spec, await _client(session, spec), period_for(spec, datetime.now(UTC).date()), dry_run=True
        )
    except ToolError as error:
        await session.rollback()
        raise Unprocessable(str(error)) from error
    except (Unprocessable, NotFound):
        raise
    except Exception as error:  # noqa: BLE001 - a plain message for the person, the detail in the server log
        logger.exception("%s dry run failed", spec.tool)
        await session.rollback()
        raise Unprocessable("The dry run hit an unexpected error. It is in the server log.") from error


# ---- runs, failures and the schedule ------------------------------------------------------------------------------------------------------------------


async def _record(
    session: AsyncSession,
    spec: ToolSpec,
    period: date,
    kind: str,
    status: str,
    started: datetime,
    counts: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    now = datetime.now(UTC)
    session.add(
        ToolSyncRun(
            id=uuid.uuid4(),
            tool=spec.tool,
            period=period,
            kind=kind,
            status=status,
            counts=counts or {},
            error=error,
            started_at=started,
            finished_at=now,
        )
    )
    row = await row_of(session, spec.tool)
    if status != "skipped":
        row.last_synced_at, row.last_period, row.last_status, row.last_error = now, period, status, error
    await session.flush()


async def _close_failure_task(session: AsyncSession, tool: str) -> None:
    """A run succeeded: the one open failure task for this tool is done (a person need not close it)."""
    now = utc_now_naive()
    await session.execute(
        update(tasks)
        .where(tasks.c.system_key == f"tool_sync_failed:{tool}", tasks.c.status == "open")
        .values(status="completed", completed_at=now, updated_at=now)
    )


async def _failure_task(session: AsyncSession, spec: ToolSpec, period: date, message: str) -> None:
    """ONE open task per tool, however many periods fail: a later failure updates its title and text."""
    key, now = f"tool_sync_failed:{spec.tool}", utc_now_naive()
    title = f"{spec.label} sync failed for {period:%d %b %Y}"[:500]
    existing = await session.scalar(
        select(tasks.c.id).where(tasks.c.system_key == key, tasks.c.status == "open").limit(1)
    )
    if existing:
        await session.execute(
            tasks.update().where(tasks.c.id == existing).values(title=title, description=message, updated_at=now)
        )
        return
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=title, description=message, status="open",
        priority="medium", source=TASK_SOURCE, system_key=key, due_at=now + timedelta(days=2), assigned_to_id=await _admin_fallback(session), created_at=now, updated_at=now,
        workspace=workspace.MARKETING,
    ))  # fmt: skip


LOOKBACK = 4  # periods before the latest that are filled in when they never succeeded
RE_READ_WEEKS = 2  # a weekly tool re-reads its last two finished weeks every run: the first read of a week can be short while the source settles


def _step(spec: ToolSpec) -> timedelta:
    return timedelta(days=1) if spec.cadence == "daily" else timedelta(weeks=1)


async def periods_to_run(session: AsyncSession, spec: ToolSpec, today: date) -> list[date]:
    """Oldest first: the latest period, every period of the last LOOKBACK without a successful run (when the tool can be read back), and for a weekly tool the last two again."""
    latest, step = period_for(spec, today), _step(spec)
    if not spec.catch_up:
        return [latest]
    wanted = [latest - step * i for i in range(LOOKBACK + 1)]
    done = set(
        (
            await session.scalars(
                select(ToolSyncRun.period).where(
                    ToolSyncRun.tool == spec.tool, ToolSyncRun.status == "ok", ToolSyncRun.period >= wanted[-1]
                )
            )
        ).all()
    )
    again = {latest - step * i for i in range(RE_READ_WEEKS)} if spec.cadence == "weekly" else {latest}
    return sorted(p for p in wanted if p not in done or p in again)


async def run_period(session: AsyncSession, spec: ToolSpec, period: date, kind: str = "scheduled") -> str:
    """One period of one tool, recorded. A failure is recorded with a plain message and the tool's one task; nothing raises."""
    started = datetime.now(UTC)
    try:
        result = await sync_period(session, spec, await _client(session, spec), period, dry_run=False)
    except (ToolError, Unprocessable) as error:
        await session.rollback()
        message = str(error)
    except Exception:  # noqa: BLE001 - recorded and handed to a person, not hidden
        logger.exception("%s sync failed for %s", spec.tool, period)
        await session.rollback()
        message = "The sync hit an unexpected error. It is in the server log."
    else:
        await _record(
            session,
            spec,
            period,
            kind,
            "ok",
            started,
            {"written": result.written, "skipped_manual": result.skipped_manual, **{k: v for k, v in result.numbers.items() if k.startswith("leads_")}},
        )
        await _close_failure_task(session, spec.tool)
        return "ok"
    await _record(session, spec, period, kind, "failed", started, error=message)
    await _failure_task(session, spec, period, message)
    return "failed"


async def run_tool(session: AsyncSession, spec: ToolSpec, today: date) -> str:
    """The scheduled run of one tool: its latest period plus the catch-up. Off = nothing is recorded and nothing is called. Stops at the first failure."""
    if not (await row_of(session, spec.tool)).enabled:
        return "off"
    for period in await periods_to_run(session, spec, today):
        if await run_period(session, spec, period) != "ok":
            return "failed"
        await session.commit()
    return "ok"


async def refresh(session: AsyncSession, tool: str) -> ToolConnectionView:
    """The Refresh button: one run now, exactly as the schedule would run it (so only while the switch is on). A failure is recorded and shows on the card."""
    spec = spec_of(tool)
    row = await row_of(session, tool)
    if not row.enabled:
        raise Unprocessable("Turn the sync on first. Refresh runs exactly what the schedule runs.")
    for period in await periods_to_run(session, spec, datetime.now(UTC).date()):
        if await run_period(session, spec, period, "manual") != "ok":
            break
        await session.commit()
    return await view(session, spec)


async def scheduled(session: AsyncSession, today: date) -> dict[str, str]:
    """The daily job. A weekly tool only runs on a Tuesday. Each tool is committed on its own, so one failing tool never loses another's numbers."""
    out: dict[str, str] = {}
    for spec in SPECS.values():
        if spec.cadence == "weekly" and today.weekday() != 1:
            continue
        out[spec.tool] = await run_tool(session, spec, today)
        await session.commit()
    return out
