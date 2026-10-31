"""The migration's foundation (spec 31.1, 31.3, 31.11): the journal that undoes a batch, the gates, and silent mode."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.intent import alerts, payload as intent_payload, results as intent_results
from gtm.modules.intent.models import IntentAlertRecord
from gtm.modules.migration import baseline, journal, service
from gtm.modules.migration.models import MigrationJobRecord
from gtm.modules.migration.schemas import MigrationSettingsChange, SnapshotConfirm
from gtm.modules.notifications import rules as notification_rules
from gtm.modules.notifications import schedule
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.schemas import SettingsBody
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.access_log import AccessEventRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for

NOW = datetime(2026, 10, 31, 16, 0)


async def actor_of(session, *, role: str = "admin", email: str = "rakesh@beacon.li") -> Actor:
    user = await make_user(session, role=role, name="Rakesh V", email=f"{uuid.uuid4().hex[:6]}.{email}")
    return Actor(user_id=user, email=email, name="Rakesh V", role=role)


# The journal


async def test_undo_takes_back_what_a_batch_created_changed_and_removed(db_session):
    company = await make_account(db_session, name="Acme", domain="acme-journal.com")
    kept = await make_prospect(db_session, company, first_name="Kept", title="VP", email="kept@acme-journal.com")
    gone = await make_prospect(db_session, company, first_name="Gone", title="CFO", email="gone@acme-journal.com")
    await db_session.commit()
    deleted_row = await journal.read_row(db_session, "contacts", {"id": str(gone)})

    batch = await journal.open_batch(db_session, "M3", "A test", None, NOW)
    await journal.update_row(db_session, batch, "contacts", {"id": str(kept)}, {"title": "SVP", "past_companies": [{"name": "Old Co"}], "touch_count": 4, "cooldown_until": "2026-12-01"}, NOW)
    await journal.delete_row(db_session, batch, "contacts", {"id": str(gone)}, NOW)
    new_id = str(uuid.uuid4())
    await journal.insert_row(db_session, batch, "contacts", {"id": new_id, "company_id": str(company), "first_name": "New", "last_name": "Person", "created_at": NOW.isoformat(), "updated_at": NOW.isoformat(), "version": 1, "do_not_contact": False, "email_status": "unknown", "phone_status": "unknown"}, now=NOW)
    await db_session.commit()

    row = await db_session.get(ProspectRecord, kept, populate_existing=True)
    assert (row.title, row.past_companies, row.touch_count, str(row.cooldown_until)) == ("SVP", [{"name": "Old Co"}], 4, "2026-12-01")
    assert await db_session.get(ProspectRecord, gone, populate_existing=True) is None
    assert await db_session.get(ProspectRecord, uuid.UUID(new_id)) is not None

    # Someone changes another field in the meantime. It stays.
    row.last_channel = "call"
    await db_session.commit()

    assert await journal.undo(db_session, batch.id, None, NOW + timedelta(hours=1)) == 3
    await db_session.commit()
    row = await db_session.get(ProspectRecord, kept, populate_existing=True)
    assert (row.title, row.past_companies, row.touch_count, row.cooldown_until, row.last_channel) == ("VP", None, None, None, "call")
    assert await db_session.get(ProspectRecord, uuid.UUID(new_id), populate_existing=True) is None
    restored = await journal.read_row(db_session, "contacts", {"id": str(gone)})
    assert restored == deleted_row

    with pytest.raises(Conflict, match="already"):
        await journal.undo(db_session, batch.id, None, NOW)


async def test_a_table_with_a_two_part_key_comes_back_too(db_session):
    company = await make_account(db_session, name="Acme", domain="acme-pair.com")
    contact = await make_prospect(db_session, company, first_name="Dana")
    deal = await make_deal(db_session, company, name="Acme deal")
    await db_session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id) VALUES (:d, :c)"), {"d": deal, "c": contact})
    await db_session.commit()
    batch = await journal.open_batch(db_session, "M3", "Pairs", None, NOW)
    key = {"deal_id": str(deal), "contact_id": str(contact)}
    await journal.delete_row(db_session, batch, "deal_contacts", key, NOW)
    assert await journal.read_row(db_session, "deal_contacts", key) is None
    await journal.undo(db_session, batch.id, None, NOW)
    assert await journal.read_row(db_session, "deal_contacts", key) is not None


def test_names_that_arent_names_are_refused():
    with pytest.raises(ValueError):
        journal._name("contacts; DROP TABLE users")


# The gates


async def test_nothing_starts_until_the_snapshot_is_confirmed(db_session):
    admin = await actor_of(db_session)
    first = await service.overview(db_session, admin)
    assert first.snapshot_confirmed_at is None and [job.key for job in first.jobs][:3] == ["M0", "M1", "M2"] and all(job.status == "not_started" for job in first.jobs)
    with pytest.raises(Conflict, match="snapshot"):
        await service.start_run(db_session, admin, "intent", NOW)

    view = await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Azure backup, 21:00 PT"), NOW)
    jobs = {job.key: job for job in view.jobs}
    assert view.snapshot_note == "Azure backup, 21:00 PT" and jobs["M0"].status == "done" and jobs["M1"].status == "done" and jobs["M2"].status == "running"
    assert set(jobs["M0"].counts) == {"companies", "contacts", "deals", "deal_contacts", "activities", "meetings", "call_recordings", "tasks", "outreach_sequences", "users"}
    # The dump's counts are the baseline, shown beside what's there.
    assert jobs["M0"].report["baseline_from"] == "beacon-prod-20261031-080532Z.dump"
    assert jobs["M0"].report["baseline"]["contacts"]["expected"] == 6967 and jobs["M0"].report["baseline"]["contacts"]["found"] == jobs["M0"].counts["contacts"]
    with pytest.raises(Conflict, match="already"):
        await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Again"), NOW)


async def test_only_rakesh_starts_the_studio_runs(db_session):
    rakesh = await actor_of(db_session)
    other = await actor_of(db_session, email="annie@beacon.li")
    await service.confirm_snapshot(db_session, rakesh, SnapshotConfirm(note="Backup"), NOW)
    assert not any(button.can_click for button in (await service.overview(db_session, other)).starts)
    with pytest.raises(Forbidden, match="Rakesh"):
        await service.start_run(db_session, other, "intent", NOW)
    view = await service.start_run(db_session, rakesh, "intent", NOW)
    assert view.starts[0].started_at is not None and not view.starts[0].can_click


async def test_only_admins_see_or_touch_it(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = Actor(user_id=rep_id, email="r@beacon.li", name="R", role="sdr")
    with pytest.raises(Forbidden):
        await service.overview(db_session, rep)
    assert (await api.get("/api/v2/migration", headers=bearer(token_for(rep_id, "sdr")))).status_code == 403
    assert (await api.post("/api/v2/migration/snapshot", json={"note": "Nope"}, headers=bearer(token_for(rep_id, "sdr")))).status_code == 403


async def test_a_job_stops_and_resumes(db_session):
    admin = await actor_of(db_session)
    job = await db_session.get(MigrationJobRecord, "M3")
    with pytest.raises(Conflict, match="isn't running"):
        await service.stop(db_session, admin, "M3", NOW)
    job.status, job.started_at = "running", NOW
    await db_session.flush()
    view = await service.stop(db_session, admin, "M3", NOW)
    assert next(item for item in view.jobs if item.key == "M3").can_resume and job.stop_reason == "Stopped by Rakesh V."
    await service.resume(db_session, admin, "M3", NOW)
    assert job.status == "running" and job.stop_reason is None


async def test_stop_all_stops_everything_still_to_come_and_tells_rakesh_and_dk(db_session):
    admin = await actor_of(db_session)
    await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Backup"), NOW)
    view = await service.stop_all(db_session, admin, NOW)
    jobs = {job.key: job for job in view.jobs}
    assert (jobs["M0"].status, jobs["M1"].status) == ("done", "done")
    assert {key for key, job in jobs.items() if job.status == "stopped"} == {"M2", "M2b", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10"}
    assert jobs["M3"].stop_reason == "Rakesh V stopped all jobs." and jobs["M3"].can_resume
    sends = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "migration.stopped"))).all()
    assert {person for send in sends for person in send.recipients} == {"rakesh@beacon.li", "dk@beacon.li"}


def test_the_baseline_is_the_verified_dump():
    assert baseline.DUMP_BYTES == 50643866 and baseline.DUMP_ALEMBIC == "155" and len(baseline.EXPECTED) == 10
    assert baseline.compare({"contacts": 7000})["contacts"] == {"expected": 6967, "found": 7000, "difference": 33}
    assert "contact_ownership_backup_121" in baseline.KEPT_BACKUP_TABLES


async def test_the_stop_lines_can_be_changed(db_session):
    admin = await actor_of(db_session)
    view = await service.change_settings(db_session, admin, MigrationSettingsChange(merge_stop_percent=45), NOW)
    assert view.merge_stop_percent == 45 and view.merge_stop_group == 5


# Silent mode


def alert_event(domain: str) -> dict:
    return {"event": "intent.high_trigger", "idempotency_key": f"high:{domain}", "domain": domain, "intent_score": 9, "trend": "rising", "triggers": [{"type": "new_vp", "title": "New VP"}], "alert": {"title": "New VP", "kind": "buying_signal", "why_now": "Started this week"}}


async def test_silent_mode_is_on_stores_the_alert_and_tells_nobody(db_session):
    company = await make_account(db_session, name="Acme", domain="acme-silent.com")
    deal = await make_deal(db_session, company, name="Acme - Beacon")
    await db_session.execute(text("UPDATE notification_settings SET paused = false, fallback_emails = '[\"annie@beacon.li\"]'::jsonb"))
    settings = await notification_settings.load(db_session)
    assert settings.intent_silent_mode is True
    event = {**alert_event("acme-silent.com"), "deal_id": str(deal)}
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="intent.tracking", status="running", is_test=False, queued_at=NOW, started_at=NOW, counts={}, skipped=[], request={})
    db_session.add(run)
    await db_session.flush()
    await intent_results.apply(db_session, run, {"events": [event]}, NOW)
    await db_session.commit()
    alert = await db_session.scalar(select(IntentAlertRecord).where(IntentAlertRecord.domain == "acme-silent.com"))
    assert alert is not None and alert.silent is True and alerts.view(alert, "Acme - Beacon").silent is True
    assert (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "intent.high_trigger"))).all() == []

    # Off: the next one goes the usual way, and the silent one isn't sent later.
    settings.intent_silent_mode = False
    await db_session.flush()
    second = {**alert_event("acme-silent.com"), "idempotency_key": "high:second", "deal_id": str(deal), "triggers": [{"type": "funding", "title": "Raised"}], "alert": {"title": "Raised money", "kind": "buying_signal", "why_now": "Announced this week"}}
    run2 = StudioRunRecord(id=uuid.uuid4(), job_slot="intent.tracking", status="running", is_test=False, queued_at=NOW, started_at=NOW, counts={}, skipped=[], request={})
    db_session.add(run2)
    await db_session.flush()
    await intent_results.apply(db_session, run2, {"events": [second]}, NOW)
    await db_session.commit()
    sent = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "intent.high_trigger"))).all()
    assert sent and all("New VP" not in f"{row.subject} {row.body}" for row in sent)


async def test_changing_silent_mode_is_logged(db_session):
    admin = await actor_of(db_session)
    await notification_rules.save_settings(db_session, SettingsBody(intent_silent_mode=False), NOW, actor_id=admin.user_id)
    event = await db_session.scalar(select(AccessEventRecord).where(AccessEventRecord.action == "intent_silent_mode").order_by(AccessEventRecord.occurred_at.desc()))
    assert event is not None and event.actor_id == admin.user_id and "off" in event.summary
    assert (await notification_settings.load(db_session)).intent_silent_mode is False


async def test_the_intent_payload_says_whether_its_silent(db_session):
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="intent.tracking", status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "scan", "domains": []})
    built = await intent_payload.build(db_session, run, NOW)
    assert json.loads(built["data"])["silent"] is True


# The summary


async def test_a_summary_goes_on_weekend_mornings_and_evenings_once_it_has_started(db_session):
    admin = await actor_of(db_session)
    await db_session.execute(text("UPDATE notification_settings SET paused = false"))
    settings = await notification_settings.load(db_session)
    saturday_morning = datetime(2026, 10, 31, 15, 0)  # 08:00 in Los Angeles.
    assert await schedule._migration_summary(db_session, settings, saturday_morning) == 0  # It hasn't started.
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "migration_summary_am"))
    rule.last_run_on = None
    await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Backup"), saturday_morning)
    assert await schedule._migration_summary(db_session, settings, saturday_morning) == 1
    sent = await db_session.scalar(select(NotificationSendRecord).where(NotificationSendRecord.event == "migration.summary"))
    assert sent.recipients == ["rakesh@beacon.li"] and "M0 Snapshot: done" in sent.body
    assert await schedule._migration_summary(db_session, settings, saturday_morning) == 0
    rule.last_run_on = None
    assert await schedule._migration_summary(db_session, settings, datetime(2026, 11, 2, 16, 0)) == 0  # Monday.
