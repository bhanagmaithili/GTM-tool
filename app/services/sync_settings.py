"""Targeted, atomic writes to ``workspace_settings.sync_schedule_settings``.

That column is ONE JSON blob shared by every scheduled job (tldv sync, RecoTap
watermarks, the pod reports, the weekly digest, the team activity report).
The old pattern — load the row, copy the dict, set one key, write the whole
dict back — is a lost-update race: a job that loaded the row early and writes
late silently erases keys another job saved in between. On 2026-10-05 that
erased the team activity report's "already sent this week" key and the report
went out twice.

The helpers here are single ``UPDATE ... jsonb_set(...)`` statements, so they
only touch the keys they name and are serialised by the row lock. Writers go
through them: ``merge_sync_settings_block`` for a report's config block,
``merge_sync_settings_keys`` for top-level scalars (RecoTap watermarks, tl;dv
toggles), and the report-send claim helpers below. The one whole-blob writer
left is the tl;dv task's cursor save (tests/test_sync_settings_writers.py
tracks it).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import WorkspaceSettings

_MERGE_BLOCK_SQL = """
UPDATE workspace_settings
SET sync_schedule_settings = jsonb_set(
    COALESCE(sync_schedule_settings::jsonb, '{}'::jsonb),
    ARRAY[CAST(:block AS text)],
    COALESCE(sync_schedule_settings::jsonb -> CAST(:block AS text), '{}'::jsonb)
        || CAST(:fields AS jsonb),
    true
)::json
WHERE id = 1
"""

_MERGE_TOP_LEVEL_SQL = """
UPDATE workspace_settings
SET sync_schedule_settings = (
    COALESCE(sync_schedule_settings::jsonb, '{}'::jsonb) || CAST(:fields AS jsonb)
)::json
WHERE id = 1
"""


async def merge_sync_settings_block(
    session: AsyncSession, block_key: str, fields: dict[str, Any]
) -> None:
    """Merge ``fields`` into the object stored under ``block_key`` (e.g.
    ``"team_activity_report"``), leaving its other fields and every other
    top-level key alone. Does not commit."""
    await session.execute(text(_MERGE_BLOCK_SQL), {"block": block_key, "fields": json.dumps(fields)})


async def merge_sync_settings_keys(session: AsyncSession, fields: dict[str, Any]) -> None:
    """Set top-level keys (RecoTap watermarks, tl;dv toggles, ...) without
    rewriting the rest of the blob — in particular without restoring a stale
    copy of the report blocks, whose "already sent" markers another job may
    have just written. Does not commit."""
    await session.execute(text(_MERGE_TOP_LEVEL_SQL), {"fields": json.dumps(fields)})


async def read_sync_settings(session: AsyncSession) -> dict[str, Any]:
    """The blob as committed right now.

    Selects the column rather than the entity on purpose: ``session.get`` hands
    back the identity-mapped row, whose copy dates from whenever this session
    first loaded it — before any claim or progress write made since.
    """
    value = (
        await session.execute(
            select(WorkspaceSettings.sync_schedule_settings).where(WorkspaceSettings.id == 1)
        )
    ).scalar_one_or_none()
    return dict(value) if isinstance(value, dict) else {}


async def read_sync_settings_block(session: AsyncSession, block_key: str) -> dict[str, Any]:
    block = (await read_sync_settings(session)).get(block_key)
    return dict(block) if isinstance(block, dict) else {}


# ── Scheduled report sends ───────────────────────────────────────────────────
#
# One report "slot" per config block and report type (the pod blocks carry a
# daily and a weekly slot; the digest and team report have one). Each slot has
#   * a completion marker (the existing ``last_scheduled_*send_key`` fields the
#     Settings page shows) — written only once every recipient is covered, and
#   * a claim lease (``*claimed_send_key`` + ``*claimed_at``), taken atomically
#     BEFORE anything is sent so two runs can never both send the same key.
# A run that fails part-way releases its claim (the next tick retries only the
# recipients not yet covered). A run that dies mid-send cannot release it, so a
# claim older than the lease counts as abandoned and may be taken over — the
# per-recipient progress makes that takeover send only to whoever is missing.

REPORT_CLAIM_LEASE_SECONDS = 70 * 60  # above the 60-min Celery hard time limit
PROGRESS_FIELD = "partial_sent_recipients_by_key"


def report_slot_fields(slot: str) -> dict[str, str]:
    """Field names for one report slot. ``slot`` is the report type for the pod
    blocks ("daily"/"weekly") and "" for single-report blocks."""
    prefix = f"{slot}_" if slot else ""
    return {
        "done": f"last_scheduled_{prefix}send_key",
        "claim": f"{prefix}claimed_send_key",
        "claim_at": f"{prefix}claimed_at",
    }


def _iso(moment: datetime) -> str:
    # Fixed width (no microseconds) so the lease check can compare ISO strings.
    return moment.isoformat(timespec="seconds")


async def claim_report_send(
    session: AsyncSession,
    block_key: str,
    *,
    slot: str,
    send_key: str,
    now: datetime,
    lease_seconds: int = REPORT_CLAIM_LEASE_SECONDS,
) -> bool:
    """Atomically claim ``send_key`` for one report slot. Commits.

    Wins only when the key is not already completed and nobody holds a live
    claim on it. ``now`` must be timezone-aware (UTC) so every stored claim
    time shares one format.
    """
    fields = report_slot_fields(slot)
    result = await session.execute(
        text(
            _MERGE_BLOCK_SQL
            + """
            AND COALESCE(
                sync_schedule_settings::jsonb -> CAST(:block AS text) ->> CAST(:done_field AS text), ''
            ) <> CAST(:send_key AS text)
            AND (
                COALESCE(
                    sync_schedule_settings::jsonb -> CAST(:block AS text) ->> CAST(:claim_field AS text), ''
                ) <> CAST(:send_key AS text)
                OR COALESCE(
                    sync_schedule_settings::jsonb -> CAST(:block AS text) ->> CAST(:claim_at_field AS text), ''
                ) < CAST(:stale_before AS text)
            )
            RETURNING id
            """
        ),
        {
            "block": block_key,
            "send_key": send_key,
            "done_field": fields["done"],
            "claim_field": fields["claim"],
            "claim_at_field": fields["claim_at"],
            "stale_before": _iso(now - timedelta(seconds=lease_seconds)),
            "fields": json.dumps({fields["claim"]: send_key, fields["claim_at"]: _iso(now)}),
        },
    )
    claimed = result.first() is not None
    await session.commit()
    return claimed


def covered_recipients(block: dict[str, Any], send_key: str) -> set[str]:
    """Recipients already covered for ``send_key``: delivered, or skipped as
    permanently undeliverable. Reads the per-key map, plus the single legacy
    ``partial_send_key`` slot older runs wrote."""
    covered: set[str] = set()
    progress = block.get(PROGRESS_FIELD)
    if isinstance(progress, dict) and isinstance(progress.get(send_key), list):
        covered |= {str(r).strip().lower() for r in progress[send_key] if r}
    if block.get("partial_send_key") == send_key:
        covered |= {
            str(r).strip().lower() for r in (block.get("partial_sent_recipients") or []) if r
        }
    return covered


def progress_with(
    block: dict[str, Any], send_key: str, covered: set[str] | None
) -> dict[str, list[str]]:
    """The progress map with ``send_key`` set to ``covered`` (or removed when
    None). Entries from other days are dropped — send keys start with their
    local date, and a past day's report is never resumed."""
    day = send_key.split(":", 1)[0]
    progress = block.get(PROGRESS_FIELD)
    kept = {
        key: list(value)
        for key, value in (progress.items() if isinstance(progress, dict) else [])
        if isinstance(key, str) and key.split(":", 1)[0] == day and key != send_key
    }
    if covered is not None:
        kept[send_key] = sorted(covered)
    return kept


# Bookkeeping the report tasks own inside each report's config block. A
# Settings save writes the block's CONFIG fields only: writing these back from
# the copy the page loaded would erase a send claim or delivery progress a
# report took in the meantime — the same lost update as the whole-blob writers.
REPORT_BOOKKEEPING_FIELDS = frozenset(
    {
        "last_scheduled_send_at",
        "partial_send_key",
        "partial_sent_recipients",
        PROGRESS_FIELD,
        *(name for slot in ("", "daily", "weekly") for name in report_slot_fields(slot).values()),
    }
)


def report_config_fields(block: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in block.items() if key not in REPORT_BOOKKEEPING_FIELDS}


def report_schedule_reset(slots: tuple[str, ...]) -> dict[str, Any]:
    """What a schedule change clears, so the new schedule sends again today:
    every slot's completion marker and all delivery progress."""
    reset: dict[str, Any] = {
        "last_scheduled_send_key": None,
        "last_scheduled_send_at": None,
        "partial_send_key": None,
        "partial_sent_recipients": [],
        PROGRESS_FIELD: {},
    }
    for slot in slots:
        reset[report_slot_fields(slot)["done"]] = None
    return reset
