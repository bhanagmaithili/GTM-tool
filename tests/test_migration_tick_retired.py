"""The migration is finished (Rakesh, 16 Nov 2026): its 20-second tick isn't scheduled, so it leaves System health; its code, screen and data stay."""
from __future__ import annotations

from app.celery_app import celery_app


def test_the_migration_tick_is_not_scheduled():
    schedule = celery_app.conf.beat_schedule or {}
    assert "migration-tick" not in schedule
    assert [name for name, entry in schedule.items() if str(entry.get("task", "")) == "app.tasks.migration.run_migration"] == []


def test_the_task_and_the_module_are_still_there():
    from app.tasks import migration
    from gtm.modules.migration import runner

    assert migration.run_migration.name == "app.tasks.migration.run_migration"
    assert "app.tasks.migration" in celery_app.conf.include
    assert callable(runner.tick)


def test_the_rest_of_the_schedule_is_untouched():
    schedule = celery_app.conf.beat_schedule or {}
    assert schedule["sourcing-tick"]["task"] == "app.tasks.sourcing.sourcing_tick"
