"""Every writer of workspace_settings.sync_schedule_settings merges only its own keys.

The column is one JSON blob shared by tl;dv, RecoTap and every scheduled
report. A writer that loads it, changes one key and assigns the whole dict back
erases whatever another job committed in between. On 2026-10-05 RecoTap's
04:00 UTC pull did exactly that to the team activity report's "already sent"
claim, and the report went out twice.
"""
from __future__ import annotations

import ast
import pathlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.api.v1.endpoints import settings as settings_endpoint
from app.models.settings import SyncScheduleSettingsUpdate, WeeklyDigestSettingsUpdate
from app.services.sync_settings import PROGRESS_FIELD, REPORT_BOOKKEEPING_FIELDS

APP = pathlib.Path(__file__).resolve().parents[1] / "app"

# Writers still assigning the whole blob, owned outside the reports code.
KNOWN_WHOLE_BLOB_WRITERS = {"tasks/tldv_sync.py"}


def _whole_blob_assignments() -> list[str]:
    found = []
    for path in APP.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            targets = node.targets if isinstance(node, ast.Assign) else []
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr == "sync_schedule_settings":
                    found.append(f"{path.relative_to(APP)}:{node.lineno}")
    return found


def test_no_new_whole_blob_writers():
    offenders = [
        hit for hit in _whole_blob_assignments()
        if hit.split(":")[0] not in KNOWN_WHOLE_BLOB_WRITERS
    ]
    assert offenders == [], f"use app.services.sync_settings helpers instead: {offenders}"


def _row(blob: dict) -> SimpleNamespace:
    return SimpleNamespace(sync_schedule_settings=blob)


async def test_report_settings_save_writes_config_but_never_send_bookkeeping(monkeypatch):
    row = _row({"weekly_digest": {"last_scheduled_send_key": "2026-10-19", "recipients": ["a@beacon.li"]}})
    merge = AsyncMock()
    monkeypatch.setattr(settings_endpoint, "_get_or_create", AsyncMock(return_value=row))
    monkeypatch.setattr(settings_endpoint, "merge_sync_settings_block", merge)
    session = SimpleNamespace(commit=AsyncMock())

    await settings_endpoint.update_weekly_digest_settings(
        WeeklyDigestSettingsUpdate(recipients=["a@beacon.li", "b@beacon.li"]), session, None
    )

    (_session, block_key, fields), _ = merge.await_args
    assert block_key == "weekly_digest"
    assert fields["recipients"] == ["a@beacon.li", "b@beacon.li"]
    assert not REPORT_BOOKKEEPING_FIELDS & fields.keys()


async def test_schedule_change_resets_the_sent_marker_and_progress(monkeypatch):
    row = _row({"weekly_digest": {"send_hour": 9, "last_scheduled_send_key": "2026-10-19"}})
    merge = AsyncMock()
    monkeypatch.setattr(settings_endpoint, "_get_or_create", AsyncMock(return_value=row))
    monkeypatch.setattr(settings_endpoint, "merge_sync_settings_block", merge)

    await settings_endpoint.update_weekly_digest_settings(
        WeeklyDigestSettingsUpdate(send_hour=10), SimpleNamespace(commit=AsyncMock()), None
    )

    fields = merge.await_args.args[2]
    assert fields["send_hour"] == 10
    assert fields["last_scheduled_send_key"] is None
    assert fields[PROGRESS_FIELD] == {}


async def test_sync_schedule_save_writes_only_the_edited_keys(monkeypatch):
    row = _row({"tldv_last_synced_at": "2026-10-20T00:00:00", "team_activity_report": {"x": 1}})
    merge_keys = AsyncMock()
    monkeypatch.setattr(settings_endpoint, "_get_or_create", AsyncMock(return_value=row))
    monkeypatch.setattr(settings_endpoint, "merge_sync_settings_keys", merge_keys)
    session = SimpleNamespace(commit=AsyncMock(), refresh=AsyncMock())

    await settings_endpoint.update_sync_schedule(
        SyncScheduleSettingsUpdate(tldv_page_size=500), session, None
    )

    merge_keys.assert_awaited_once()
    assert merge_keys.await_args.args[1] == {"tldv_page_size": 50}  # clamped, nothing else


async def test_stopping_tldv_writes_one_key(monkeypatch):
    merge_keys = AsyncMock()
    monkeypatch.setattr(settings_endpoint, "_get_or_create", AsyncMock(return_value=_row({})))
    monkeypatch.setattr(settings_endpoint, "merge_sync_settings_keys", merge_keys)

    await settings_endpoint.stop_tldv_sync(SimpleNamespace(commit=AsyncMock()), None)

    assert merge_keys.await_args.args[1] == {"tldv_sync_enabled": False}
