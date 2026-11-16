"""The event task sweep runs at a fixed minute each hour, so a deploy (which restarts beat) cannot keep postponing it."""
from __future__ import annotations

from celery.schedules import crontab

from app.celery_app import celery_app


def test_the_event_sweep_is_a_crontab_not_an_interval_from_beat_start():
    entry = celery_app.conf.beat_schedule["sweep-event-tasks"]
    assert entry["task"] == "app.tasks.event_task_sweep.sweep_event_tasks"
    assert isinstance(entry["schedule"], crontab)
    assert entry["schedule"].minute == {7} and entry["schedule"].hour == set(range(24))
