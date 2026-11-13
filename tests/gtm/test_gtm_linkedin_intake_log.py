"""The Watchtower intake log: every row posted, with the CRM's verdict; archived after 15 days; exported by admins (Rakesh, 12 Nov 2026). It never changes matching."""
from __future__ import annotations

import csv
import gzip
import io
from datetime import timedelta

import pytest
from sqlalchemy import event, func, select, text

from gtm.modules.linkedin_send import intake_archive, intake_log, watching
from gtm.modules.linkedin_send.models_log import LinkedInIntakeArchiveRecord, LinkedInIntakeLogRecord
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation, SweepBody, SweepInvite
from gtm.modules.outreach import tick
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_linkedin_suggestions import MEMBER, _dana
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import THREAD, _contact, _message_step

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
URL = "/api/v2/linkedin-send/intake-log/export"


async def _mixed(session, rep):
    omar = await _contact(session, await _campaign_step(session, rep, "Omar"))
    await _dana(session, rep)
    rows = [
        SweepInvite(linkedin_url=omar.linkedin_url, person_name="Omar X", headline="h", sent_days_ago=2),
        SweepInvite(linkedin_url=omar.linkedin_url, person_name="Omar X", headline="h", sent_days_ago=2),
        SweepInvite(linkedin_url="https://www.linkedin.com/in/zed-nobody", person_name="Zed Nobody", headline="Nowhere", sent_days_ago=3),
        SweepInvite(linkedin_url=MEMBER, person_name="Quin Unknown", headline="x"),
        SweepInvite(linkedin_url="https://www.linkedin.com/in/dana-lee-123", person_name="Dana Lee", headline="VP at Elsewhere Ltd", sent_days_ago=1),
    ]
    return omar, rows


def _sweep(session, rep, rows):
    return watching.sweep(session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), invites=rows), WORKING)


async def _log(session):
    return (await session.execute(select(LinkedInIntakeLogRecord).order_by(LinkedInIntakeLogRecord.row_index))).scalars().all()


async def test_a_sweep_logs_one_row_per_row_with_its_verdict(db_session):
    rep = await rep_actor(db_session)
    omar, rows = await _mixed(db_session, rep)
    done = await _sweep(db_session, rep, rows)
    logged = await _log(db_session)
    assert (done.received, len(logged)) == (5, 5) and len({row.request_id for row in logged}) == 1
    assert [(row.verdict, row.verdict_detail) for row in logged] == [
        ("matched", "address"), ("duplicate", "same_person_in_post"), ("dropped", "no_such_address"), ("dropped", "member_id_no_match"), ("suggested", "suggested"),
    ]
    assert logged[0].contact_id == omar.id and logged[0].endpoint == "sweep_sent" and logged[0].list_kind == "invite" and logged[0].payload["sent_days_ago"] == 2
    assert logged[2].payload["name"] == "Zed Nobody" and logged[2].payload["address"].endswith("/in/zed-nobody")


async def test_a_monitor_post_logs_metadata_only_never_message_text(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Omar")
    contact = await _contact(db_session, draft)
    secret = "TOPSECRET-MESSAGE-BODY"
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(
        thread_url=THREAD, person_url=contact.linkedin_url, person_name="Omar X", headline="h", new_sent=[secret],
        messages=[{"direction": "out", "text": secret, "sent_label": secret}, {"direction": "in", "text": secret}])]), WORKING)  # fmt: skip
    [row] = await _log(db_session)
    assert row.endpoint == "monitor" and row.list_kind == "conversation" and row.verdict == "matched"
    assert (row.payload["messages"], row.payload["new_sent"], row.payload["thread"]) == (2, True, "thread_url") and "2-ABC" not in str(row.payload)
    dump = (await db_session.execute(text("SELECT string_agg(t::text, ' ') FROM linkedin_intake_log t"))).scalar()
    assert secret not in dump and "ABCdef" not in dump


async def test_a_failure_in_the_log_never_fails_the_intake_or_changes_matching(db_session, monkeypatch):
    rep = await rep_actor(db_session)
    omar, rows = await _mixed(db_session, rep)
    plain = await _sweep(db_session, rep, rows[:3])
    await db_session.execute(text("DELETE FROM linkedin_intake_log"))

    async def boom(*args, **kwargs):
        raise RuntimeError("log is down")

    monkeypatch.setattr(intake_log, "_L", None)  # the insert itself fails inside record()
    broken = await _sweep(db_session, rep, rows[:3])
    assert (broken.received, broken.matched, broken.dropped) == (plain.received, plain.matched, plain.dropped) and await db_session.scalar(select(func.count()).select_from(LinkedInIntakeLogRecord)) == 0
    monkeypatch.undo()
    monkeypatch.setattr(watching.intake_log, "record", boom)
    with pytest.raises(RuntimeError):  # a raise in record() itself is swallowed inside it, so a patched one is the caller's to see: proves the real one is what protects the intake
        await _sweep(db_session, rep, rows[:3])


async def test_a_sweep_post_costs_at_most_one_insert_more(db_session):
    rep = await rep_actor(db_session)
    omar, rows = await _mixed(db_session, rep)
    statements: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
    await _sweep(db_session, rep, rows)
    mine = [s for s in statements if "linkedin_intake_log" in s]
    assert len(mine) == 1 and mine[0].lstrip().upper().startswith("INSERT")
    assert len([s for s in statements if s.upper().startswith("INSERT INTO LINKEDIN_INTAKE")]) == 1


async def _old(session, rep_id, days, count=2, name="Old Name"):
    now = WORKING.replace(tzinfo=None)
    await intake_log.record(session, rep_id, "0.3.9", "sweep_sent", [intake_log.Row({"name": f"{name} {n}", "address": "https://x/in/a", "headline": "h", "sent_days_ago": 1}, "dropped", "no_such_address", None, "invite") for n in range(count)], at=now - timedelta(days=days))


async def test_archive_old_moves_old_rows_into_one_gz_per_rep_and_keeps_new_ones(db_session):
    now = WORKING.replace(tzinfo=None)
    one, two = await make_user(db_session, role="sdr", name="One"), await make_user(db_session, role="sdr", name="Two")
    await _old(db_session, one, 20, 3)
    await _old(db_session, one, 16, 2)
    await _old(db_session, two, 18, 2)
    await _old(db_session, one, 3, 4)
    assert await intake_archive.archive_old(db_session, now) == 5  # one rep, one batch
    assert await intake_archive.archive_old(db_session, now) == 2
    assert await intake_archive.archive_old(db_session, now) == 0
    archives = (await db_session.execute(select(LinkedInIntakeArchiveRecord).order_by(LinkedInIntakeArchiveRecord.row_count))).scalars().all()
    assert sorted((a.rep_user_id, a.row_count) for a in archives) == sorted([(one, 5), (two, 2)])
    first = next(a for a in archives if a.rep_user_id == one)
    assert first.period_start == (now - timedelta(days=20)).date() and first.period_end == (now - timedelta(days=16)).date()
    assert len(list(csv.DictReader(io.StringIO(gzip.decompress(first.data).decode())))) == 5
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeLogRecord)) == 4  # the newer ones stay


async def test_a_backlog_drains_in_batches_and_archives_older_than_90_days_go(db_session, monkeypatch):
    now = WORKING.replace(tzinfo=None)
    rep = await make_user(db_session, role="sdr", name="One")
    monkeypatch.setattr(intake_archive, "BATCH", 3)
    monkeypatch.setattr(intake_archive, "_last_purge", None)
    await _old(db_session, rep, 20, 7)
    assert [await intake_archive.archive_old(db_session, now) for _ in range(4)] == [3, 3, 1, 0]
    db_session.add(LinkedInIntakeArchiveRecord(rep_user_id=rep, period_start=(now - timedelta(days=100)).date(), period_end=(now - timedelta(days=99)).date(), row_count=1, data=b"", created_at=now - timedelta(days=91)))
    await db_session.flush()
    await intake_archive.archive_old(db_session, now + timedelta(minutes=61))  # the purge is hourly
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeArchiveRecord)) == 3


async def test_the_tick_step_never_raises(db_session, monkeypatch):
    async def boom(*args):
        raise RuntimeError("no")

    monkeypatch.setattr(intake_archive, "_archive_batch", boom)
    assert await intake_archive.archive_old(db_session, WORKING.replace(tzinfo=None)) == 0
    monkeypatch.undo()
    assert "linkedin_intake_archived" in await tick.run(db_session, WORKING.replace(tzinfo=None), allowed=False)


async def test_the_export_gives_live_and_archived_rows_to_admins_only(db_session, api):
    now = WORKING.replace(tzinfo=None)
    admin, rep = await make_user(db_session, role="admin", name="Annie"), await make_user(db_session, role="sdr", name="Ada")
    await _old(db_session, rep, 20, 1, name="=HYPERLINK(x)")
    await _old(db_session, rep, 1, 1, name="Fresh")
    await intake_archive.archive_old(db_session, now)
    await db_session.commit()
    day = lambda n: (now - timedelta(days=n)).date().isoformat()  # noqa: E731
    asked = await api.get(f"{URL}?date_from={day(25)}&date_to={day(0)}", headers=bearer(token_for(admin, "admin")))
    assert asked.status_code == 200 and asked.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(asked.text)))
    assert list(rows[0]) == ["received_at", "rep", "client_version", "endpoint", "list_kind", "request_id", "row_index", "name", "address", "headline", "label", "sent_days_ago", "verdict", "verdict_detail", "contact_id"]
    assert [row["name"] for row in rows] == ["'=HYPERLINK(x) 0", "Fresh 0"] and rows[0]["rep"] == "Ada" and rows[0]["verdict"] == "dropped"
    narrow = await api.get(f"{URL}?date_from={day(2)}&date_to={day(0)}&rep_id={rep}", headers=bearer(token_for(admin, "admin")))
    assert [row["name"] for row in csv.DictReader(io.StringIO(narrow.text))] == ["Fresh 0"]
    assert (await api.get(f"{URL}?date_from={day(25)}&date_to={day(0)}", headers=bearer(token_for(rep, "sdr")))).status_code == 403


async def test_the_export_needs_a_range_of_at_most_62_days(db_session, api):
    admin = await make_user(db_session, role="admin", name="Annie")
    await db_session.commit()
    headers = bearer(token_for(admin, "admin"))
    assert (await api.get(URL, headers=headers)).status_code == 422
    assert (await api.get(f"{URL}?date_from=2026-01-01", headers=headers)).status_code == 422
    assert (await api.get(f"{URL}?date_from=2026-01-01&date_to=2026-03-05", headers=headers)).status_code == 422  # 64 days
    assert (await api.get(f"{URL}?date_from=2026-01-01&date_to=2026-03-03", headers=headers)).status_code == 200  # 62 days


async def test_the_purge_runs_when_an_hour_has_passed_whatever_the_minute_and_not_before(db_session, monkeypatch):
    now = WORKING.replace(tzinfo=None).replace(minute=37)
    rep = await make_user(db_session, role="sdr", name="One")
    monkeypatch.setattr(intake_archive, "_last_purge", None)
    db_session.add(LinkedInIntakeArchiveRecord(rep_user_id=rep, period_start=(now - timedelta(days=100)).date(), period_end=(now - timedelta(days=99)).date(), row_count=1, data=b"", created_at=now - timedelta(days=91)))
    await db_session.flush()
    await intake_archive.archive_old(db_session, now)  # minute 37, first run: purges
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeArchiveRecord)) == 0
    db_session.add(LinkedInIntakeArchiveRecord(rep_user_id=rep, period_start=(now - timedelta(days=100)).date(), period_end=(now - timedelta(days=99)).date(), row_count=1, data=b"", created_at=now - timedelta(days=91)))
    await db_session.flush()
    await intake_archive.archive_old(db_session, now + timedelta(minutes=30))  # under an hour: not again
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeArchiveRecord)) == 1
    await intake_archive.archive_old(db_session, now + timedelta(minutes=61))
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeArchiveRecord)) == 0


async def test_a_batch_another_tick_already_moved_is_not_archived_twice(db_session, monkeypatch):
    now = WORKING.replace(tzinfo=None)
    rep = await make_user(db_session, role="sdr", name="One")
    monkeypatch.setattr(intake_archive, "_last_purge", now)
    await _old(db_session, rep, 20, 3)
    real = intake_archive.delete
    # The rows are already gone when this tick deletes them (another tick got there first): its delete affects 0 rows.
    monkeypatch.setattr(intake_archive, "delete", lambda table: real(table).where(table.id.in_([])) if table is LinkedInIntakeLogRecord else real(table))
    assert await intake_archive.archive_old(db_session, now) == 0
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeArchiveRecord)) == 0  # no duplicate archive
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeLogRecord)) == 3  # and the rows are still there for the tick that holds them


async def test_the_export_refuses_more_than_the_row_cap(db_session, api, monkeypatch):
    from gtm.modules.linkedin_send import intake_export

    admin, rep = await make_user(db_session, role="admin", name="Annie"), await make_user(db_session, role="sdr", name="Ada")
    await _old(db_session, rep, 1, 5)
    await db_session.commit()
    monkeypatch.setattr(intake_export, "MAX_ROWS", 3)
    now = WORKING.replace(tzinfo=None)
    asked = await api.get(f"{URL}?date_from={(now - timedelta(days=3)).date()}&date_to={now.date()}", headers=bearer(token_for(admin, "admin")))
    assert asked.status_code == 422


async def test_an_export_for_one_rep_never_includes_another_reps_archived_rows(db_session, api):
    now = WORKING.replace(tzinfo=None)
    admin = await make_user(db_session, role="admin", name="Annie")
    ada, bob = await make_user(db_session, role="sdr", name="Ada"), await make_user(db_session, role="sdr", name="Bob")
    await _old(db_session, ada, 20, 1, name="AdaRow")
    await _old(db_session, bob, 20, 1, name="BobRow")
    await intake_archive.archive_old(db_session, now)
    await intake_archive.archive_old(db_session, now)  # one rep per call: both reps are archived now
    await db_session.commit()
    assert await db_session.scalar(select(func.count()).select_from(LinkedInIntakeArchiveRecord)) == 2
    day = lambda n: (now - timedelta(days=n)).date().isoformat()  # noqa: E731
    one = await api.get(f"{URL}?date_from={day(25)}&date_to={day(0)}&rep_id={ada}", headers=bearer(token_for(admin, "admin")))
    assert [row["name"] for row in csv.DictReader(io.StringIO(one.text))] == ["AdaRow 0"]
    both = await api.get(f"{URL}?date_from={day(25)}&date_to={day(0)}", headers=bearer(token_for(admin, "admin")))
    assert sorted(row["name"] for row in csv.DictReader(io.StringIO(both.text))) == ["AdaRow 0", "BobRow 0"]


async def test_a_monitor_row_logs_what_kind_of_row_it_was_source_day_label_and_from_me(db_session):
    """13 Nov: Data could not see what a monitor row was; metadata only, never text."""
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Omar")
    contact = await _contact(db_session, draft)
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(
        person_url=contact.linkedin_url, person_name="Omar X", new_sent=["(sent)"], source="inbox_list", day_label="Today")]), WORKING)  # fmt: skip
    [row] = await _log(db_session)
    assert (row.payload["source"], row.payload["day_label"], row.payload["from_me"]) == ("inbox_list", "Today", True)
