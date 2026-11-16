"""Instantly is no longer used (Rakesh, 16 Nov 2026): its campaign sync isn't scheduled, so it leaves System health; its code and history stay."""
from __future__ import annotations

from app.celery_app import celery_app


def test_no_instantly_job_is_scheduled():
    schedule = celery_app.conf.beat_schedule or {}
    assert "sync-instantly-campaigns" not in schedule
    assert [name for name, entry in schedule.items() if "instantly" in name.lower() or "instantly" in str(entry.get("task", "")).lower()] == []


def test_the_task_itself_is_still_there_so_nothing_that_names_it_breaks():
    from app.tasks import instantly_sync

    assert instantly_sync.sync_active_instantly_campaigns.name == "app.tasks.instantly_sync.sync_active_instantly_campaigns"
    assert "app.tasks.instantly_sync" in celery_app.conf.include


def test_system_health_lists_scheduled_jobs_only_so_the_row_goes_and_its_history_is_not_deleted():
    import inspect

    from app.api.v1.endpoints import admin_health

    source = inspect.getsource(admin_health.get_job_health)
    assert "beat_schedule" in source and "delete" not in source.lower()
