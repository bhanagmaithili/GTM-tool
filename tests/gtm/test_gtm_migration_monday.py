"""M9, M10 and "done means" (spec 31.12 to 31.14). HeyReach is a fake here, as its API hasn't been confirmed with a real key."""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text

from gtm.integrations.heyreach import HeyReach, HeyReachError
from gtm.modules.context import service as context_service
from gtm.modules.migration import done_means, journal, linkedin, monday_drafts, runner, service
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationJobRecord
from gtm.modules.migration.schemas import LinkedInSetup, MigrationSettingsChange, SnapshotConfirm
from gtm.modules.migration.vocabulary import DRAFTS_AT
from gtm.modules.outreach import actions, linkedin_rules, sender
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.sequences import service as sequence_service
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.modules.sequences.schemas import StepIn
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from tests.gtm.migration_helpers import everything_started
from tests.gtm.factories import insert_row, make_account, make_prospect, make_user
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor, sends_through_watchtower

NOW = DRAFTS_AT + timedelta(minutes=1)
_d = OutreachDraftRecord
_l = ContactLinkedInLinkRecord


class FakeLinkedIn:
    def __init__(self, connections: list[str] | None = None, conversations: list[dict[str, Any]] | None = None, per_page: int = 2) -> None:
        self.all_connections, self.all_conversations, self.per_page = connections or [], conversations or [], per_page
        self.fail: Exception | None = None
        self.calls = 0

    async def connections(self, sender_id: str, page: int) -> tuple[list[dict[str, Any]], bool]:
        self.calls += 1
        if self.fail:
            raise self.fail
        start = page * self.per_page
        return [{"profileUrl": url} for url in self.all_connections[start : start + self.per_page]], start + self.per_page < len(self.all_connections)

    async def conversations(self, sender_id: str, offset: int) -> tuple[list[dict[str, Any]], bool]:
        self.calls += 1
        items = self.all_conversations[offset : offset + self.per_page]
        return items, offset + self.per_page < len(self.all_conversations)


def talk(url: str, who: str, at: str = "2026-09-01T10:00:00Z") -> dict[str, Any]:
    return {"correspondentProfile": {"profileUrl": url}, "lastMessageSender": who, "lastMessageAt": at}


def sessions_of(session):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


class NoInstantly:
    async def campaigns(self) -> list[dict[str, Any]]:
        return []

    async def leads(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        return [], None

    async def emails(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        return [], None


async def tick(session, when: datetime = NOW) -> dict[str, Any]:
    return await runner.tick(sessions_of(session), NoInstantly(), when)


async def rakesh(session) -> Actor:
    user = await make_user(session, role="admin", name="Rakesh V", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    return Actor(user_id=user, email="rakesh@beacon.li", name="Rakesh V", role="admin")


async def started(session, *, go: bool = True) -> Actor:
    admin = await rakesh(session)
    await service.confirm_snapshot(session, admin, SnapshotConfirm(note="Backup"), NOW - timedelta(hours=30))
    await service.change_settings(session, admin, MigrationSettingsChange(merge_stop_percent=100), NOW)
    if go:
        await everything_started(session, admin, NOW)
    return admin


async def job(session, key: str) -> MigrationJobRecord:
    return await session.get(MigrationJobRecord, key, populate_existing=True)


async def batch_for(session) -> Any:
    return await journal.open_batch(session, "M9", "Test", None, NOW)


async def link_of(session, contact: uuid.UUID, user: uuid.UUID) -> ContactLinkedInLinkRecord | None:
    return await session.scalar(select(_l).where(_l.contact_id == contact, _l.user_id == user).execution_options(populate_existing=True))


async def with_sender(session, user: uuid.UUID, sender_id: str = "101") -> None:
    await session.execute(text("UPDATE users SET heyreach_sender_id = :sender WHERE id = :id"), {"sender": sender_id, "id": user})
    await sends_through_watchtower(session, user)


# Reading HeyReach


async def test_a_senders_connections_and_conversations_become_links(db_session):
    admin = await started(db_session)
    rep = await make_user(db_session, role="sdr", name="Sam")
    await with_sender(db_session, rep)
    company = await make_account(db_session, name="Acme", domain="acme-m9.com", sdr_id=rep)
    plain = await make_prospect(db_session, company, first_name="Con", linkedin_url="https://linkedin.com/in/con-m9")
    wrote = await make_prospect(db_session, company, first_name="Wrote", linkedin_url="https://www.linkedin.com/in/wrote-m9/")
    answered = await make_prospect(db_session, company, first_name="Ans", linkedin_url="https://linkedin.com/in/ans-m9")
    await db_session.commit()
    source = FakeLinkedIn(["https://linkedin.com/in/CON-m9", "https://linkedin.com/in/wrote-m9", "https://linkedin.com/in/ans-m9", "https://linkedin.com/in/stranger-m9"], [talk("https://linkedin.com/in/wrote-m9", "ME"), talk("https://linkedin.com/in/ans-m9", "CORRESPONDENT")])
    state = await service.settings_of(db_session)
    await linkedin.run_mapping(db_session, state, source, NOW, time.monotonic() + 60)
    assert (await link_of(db_session, plain, rep)).status == "connected"
    row = await link_of(db_session, wrote, rep)
    assert (row.status, row.source, row.last_message_at) == ("messaged", "heyreach", datetime(2026, 9, 1, 10))
    assert (await link_of(db_session, answered, rep)).status == "replied"
    state_job = await job(db_session, "M9")
    assert state_job.status == "done" and state_job.counts["not_in_crm"] == 1 and state_job.report["senders"] == 1

    # Running it again changes nothing, and Undo takes it all back.
    calls = source.calls
    await linkedin.run_mapping(db_session, state, source, NOW, time.monotonic() + 60)
    assert source.calls == calls
    batch = await db_session.scalar(text("SELECT id FROM migration_batch WHERE job_key = 'M9'"))
    await service.undo_batch(db_session, admin, batch, NOW)
    assert await link_of(db_session, plain, rep) is None


async def test_a_link_only_moves_forward(db_session):
    rep = await make_user(db_session, role="sdr")
    company = await make_account(db_session, name="Acme", domain="acme-forward.com")
    person = await make_prospect(db_session, company)
    batch = await batch_for(db_session)
    await linkedin.upsert(db_session, batch, person, rep, "replied", "heyreach", NOW)
    assert await linkedin.upsert(db_session, batch, person, rep, "connected", "manual_log", NOW) is False
    assert (await link_of(db_session, person, rep)).status == "replied"


async def test_it_picks_up_where_the_time_ran_out(db_session):
    await started(db_session)
    rep = await make_user(db_session, role="sdr")
    await with_sender(db_session, rep)
    await db_session.commit()
    source = FakeLinkedIn([f"https://linkedin.com/in/p{number}" for number in range(6)])
    state = await service.settings_of(db_session)
    await linkedin.run_mapping(db_session, state, source, NOW, time.monotonic() - 1)
    assert source.calls == 0
    await linkedin.run_mapping(db_session, state, source, NOW, time.monotonic() + 60)
    assert source.calls == 4  # Three pages of connections and one of conversations.


async def test_heyreach_failing_waits_rather_than_stopping(db_session):
    await started(db_session)
    rep = await make_user(db_session, role="sdr")
    await with_sender(db_session, rep)
    await db_session.commit()
    source = FakeLinkedIn()
    source.fail = HeyReachError("HeyReach answered 500")
    await linkedin.run_mapping(db_session, await service.settings_of(db_session), source, NOW, time.monotonic() + 60)
    state = await job(db_session, "M9")
    assert state.status == "running" and "500" in state.stop_reason


async def test_a_reps_own_logs_fill_in_where_heyreach_has_nothing(db_session):
    await started(db_session)
    rep = await make_user(db_session, role="sdr")
    company = await make_account(db_session, name="Acme", domain="acme-logs.com")
    asked = await make_prospect(db_session, company, first_name="Asked")
    wrote = await make_prospect(db_session, company, first_name="Wrote")
    replied = await make_prospect(db_session, company, first_name="Replied")
    for person, content in ((asked, "Sent a connection request"), (wrote, "Sent a message about Q1"), (replied, "They replied on LinkedIn")):
        await db_session.execute(text("INSERT INTO activities (id, type, contact_id, created_by_id, content, created_at) VALUES (:id, 'linkedin', :c, :u, :t, :at)"), {"id": uuid.uuid4(), "c": person, "u": rep, "t": content, "at": datetime(2026, 8, 1)})
    await db_session.commit()
    await linkedin.run_mapping(db_session, await service.settings_of(db_session), None, NOW, time.monotonic() + 60)
    assert [(await link_of(db_session, person, rep)).status for person in (asked, wrote, replied)] == ["pending", "messaged", "replied"]
    assert (await link_of(db_session, wrote, rep)).source == "manual_log"


def test_a_key_is_needed_to_read_heyreach():
    class State:
        heyreach_key_sealed = None

    assert linkedin.source_of(State()) is None


async def test_the_client_only_makes_the_two_reads(monkeypatch):
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [{"profileUrl": "x"}], "totalCount": 150})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs))
    client = HeyReach("secret-key", base="https://heyreach.test/api/public")
    assert await client.connections("42", 0) == ([{"profileUrl": "x"}], True)
    assert await client.connections("42", 1) == ([{"profileUrl": "x"}], False)
    assert (await client.conversations("42", 0))[1] is True
    assert [request.url.path for request in seen] == ["/api/public/MyNetwork/GetMyNetworkForSender", "/api/public/MyNetwork/GetMyNetworkForSender", "/api/public/inbox/GetConversationsV2"]
    assert seen[0].headers["X-API-KEY"] == "secret-key" and b'"senderId":42' in seen[0].content.replace(b" ", b"")
    assert {name for name in vars(HeyReach) if not name.startswith("_")} == {"connections", "conversations"}


async def test_a_refused_key_says_so_without_saying_the_key(monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(lambda request: httpx.Response(401, text="bad secret-key")), **kwargs))
    with pytest.raises(HeyReachError) as raised:
        await HeyReach("secret-key", base="https://heyreach.test").connections("1", 0)
    assert "401" in str(raised.value) and "secret-key" not in str(raised.value)


# What a LinkedIn step does


class Step:
    def __init__(self, category: str) -> None:
        self.linkedin_category = category


@pytest.mark.parametrize(("category", "status", "expected"), [
    ("connection", None, "draft"), ("connection", "unknown", "draft"), ("connection", "none", "draft"), ("connection", "pending", "already_asked"), ("connection", "connected", "already_asked"),
    ("dm", None, "not_connected"), ("dm", "none", "not_connected"), ("dm", "pending", "waiting_accept"), ("dm", "connected", "draft"), ("dm", "messaged", "draft"), ("dm", "replied", "draft"),
])  # fmt: skip
async def test_what_a_step_does_for_someone_whose_owner_has_a_sender(db_session, category, status, expected):
    rep = await make_user(db_session, role="sdr")
    await sends_through_watchtower(db_session, rep)
    company = await make_account(db_session, name="Acme", domain=f"{uuid.uuid4().hex[:6]}.com")
    person = await make_prospect(db_session, company)
    if status:
        await linkedin.upsert(db_session, await batch_for(db_session), person, rep, status, "import", NOW)
    assert await linkedin_rules.decide(db_session, Step(category), person, rep) == expected


async def test_with_no_sender_every_linkedin_step_is_by_hand(db_session):
    rep = await make_user(db_session, role="sdr")
    company = await make_account(db_session, name="Acme", domain="acme-nosender.com")
    person = await make_prospect(db_session, company)
    assert await linkedin_rules.decide(db_session, Step("connection"), person, rep) == "manual"
    assert await linkedin_rules.decide(db_session, Step("dm"), person, rep) == "manual"
    assert await linkedin_rules.decide(db_session, Step("dm"), person, None) == "manual"


# M10


def email_step() -> StepIn:
    return StepIn(kind="email", wait_amount=0, wait_unit="business_days", ai_draft=True, send_via="gmail_api")


async def _eligible(session, *, people: int = 2, name: str = "Acme", **person: Any) -> tuple[uuid.UUID, list[uuid.UUID], uuid.UUID]:
    rep = await make_user(session, role="sdr", name=f"{name} rep")
    company = await make_account(session, name=name, domain=f"{name.lower()}-{uuid.uuid4().hex[:4]}.com", sdr_id=rep)
    ids = []
    for number in range(people):
        fields = {"email": f"p{number}.{uuid.uuid4().hex[:6]}@{name.lower()}.example", "email_grade": "A", "email_status": "valid", "prospect_status": "ready", "title": "VP Services", **person}
        ids.append(await make_prospect(session, company, first_name=f"P{number}", last_name=name, **fields))
    session.add(MigrationAccountPlanRecord(company_id=company, owner_id=rep, mode="new", detail={}, status="done", tries=0, updated_at=NOW))
    return rep, ids, company


async def _ready_jobs(session) -> None:
    await session.execute(text("UPDATE migration_job SET status = 'done' WHERE key IN ('M3', 'M4', 'M5', 'M6', 'M7', 'M8', 'M9')"))
    await session.commit()


async def _enrolled(session, contact: uuid.UUID) -> EnrollmentRecord | None:
    return await session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact))


async def test_drafts_wait_for_the_click_and_sunday_night(db_session):
    admin = await started(db_session, go=False)
    _, ids, _ = await _eligible(db_session)
    await _ready_jobs(db_session)
    await db_session.execute(text("UPDATE migration_job SET status = 'running' WHERE key = 'M7'"))
    await db_session.commit()
    state = await service.settings_of(db_session)
    await monday_drafts.run_drafts(db_session, state, NOW)
    assert (await job(db_session, "M10")).status == "dry_run_done" and (await job(db_session, "M10")).report["would_enroll"] == 2 and await _enrolled(db_session, ids[0]) is None
    await everything_started(db_session, admin, NOW)
    state = await service.settings_of(db_session)
    early = DRAFTS_AT - timedelta(hours=1)
    await monday_drafts.run_drafts(db_session, state, early)
    assert await _enrolled(db_session, ids[0]) is None  # Prospecting's still going, and it isn't Sunday night.
    await monday_drafts.run_drafts(db_session, state, NOW)
    # Sunday night: what's ready goes, and it stays open for the accounts prospecting hasn't reached yet.
    assert (await _enrolled(db_session, ids[0])) is not None and (await job(db_session, "M10")).status == "running"
    await db_session.execute(text("UPDATE migration_job SET status = 'done' WHERE key = 'M7'"))
    await monday_drafts.run_drafts(db_session, state, NOW)
    assert (await job(db_session, "M10")).status == "done"


async def test_it_can_go_early_once_prospecting_and_linkedin_are_done(db_session):
    await started(db_session)
    _, ids, _ = await _eligible(db_session)
    await _ready_jobs(db_session)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), DRAFTS_AT - timedelta(hours=4))
    assert await _enrolled(db_session, ids[0]) is not None


async def test_drafts_can_be_held_until_someone_says_go(db_session):
    actor = await started(db_session)
    _, ids, _ = await _eligible(db_session)
    await _ready_jobs(db_session)
    await service.stop(db_session, actor, "M10", NOW)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert await _enrolled(db_session, ids[0]) is None and (await job(db_session, "M10")).status == "stopped"
    await service.resume(db_session, actor, "M10", NOW)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert await _enrolled(db_session, ids[0]) is not None


async def test_someone_contacted_lately_on_any_channel_waits(db_session):
    await started(db_session)
    rep, ids, _ = await _eligible(db_session)
    await _ready_jobs(db_session)
    await insert_row(db_session, "activities", contact_id=ids[0], type="call", source="aircall", created_by_id=rep, created_at=NOW - timedelta(days=5))
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert await _enrolled(db_session, ids[0]) is None and await _enrolled(db_session, ids[1]) is not None
    assert (await job(db_session, "M10")).report["skipped_reasons"]["Contacted in the last 30 days."] == 1


async def test_a_manual_linkedin_task_comes_due_in_working_hours(db_session):
    await started(db_session)
    rep, ids, _ = await _eligible(db_session, people=1)
    await _ready_jobs(db_session)
    sunday = DRAFTS_AT + timedelta(minutes=5)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), sunday)
    due = (await db_session.execute(text("SELECT due_at FROM tasks WHERE entity_id = :id AND title LIKE 'LinkedIn (manual):%'"), {"id": ids[0]})).scalars().all()
    assert due and all(when > sunday and when.weekday() == 0 for when in due)


async def test_who_gets_a_draft_and_who_doesnt(db_session):
    await started(db_session)
    rep, ok, company = await _eligible(db_session, people=1)
    extras = {
        "dnc": {"do_not_contact": True}, "bounced": {"email_status": "bounced"}, "elsewhere": {"email_status": "elsewhere"}, "grade_c": {"email_grade": "C"}, "junior": {"title": "Consultant"}, "not_ready": {"prospect_status": "pending_review"}, "no_email": {"email": None},
        "cooling": {"cooldown_until": (datetime.utcnow() + timedelta(days=9)).date()}, "warm": {"history_outcome": "replied_positive", "last_touched_at": NOW - timedelta(days=10)},
    }  # fmt: skip
    others = {}
    for name, fields in extras.items():
        others[name] = await make_prospect(db_session, company, first_name=name, last_name="X", **{"email": f"{name}@x-m10.example", "email_grade": "A", "email_status": "valid", "prospect_status": "ready", "title": "VP Services", **fields})
    # An email from before grades has none, and counts as B.
    ungraded = await make_prospect(db_session, company, first_name="Ungraded", last_name="X", email="ungraded@x-m10.example", email_status="valid", prospect_status="ready", title="VP Services")
    no_plan = await make_account(db_session, name="Unplanned", domain="unplanned.com", sdr_id=rep)
    outside = await make_prospect(db_session, no_plan, first_name="Out", email="out@x-m10.example", email_grade="A", email_status="valid", prospect_status="ready")
    await _ready_jobs(db_session)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert (await _enrolled(db_session, ok[0])).sender_id == rep
    assert (await _enrolled(db_session, ungraded)).sender_id == rep
    for name, person in others.items():
        assert await _enrolled(db_session, person) is None, name
    assert await _enrolled(db_session, outside) is None
    reasons = (await job(db_session, "M10")).report["skipped_reasons"]
    assert any("cool-down" in reason for reason in reasons) and any("follow up personally" in reason for reason in reasons)


async def test_no_finance_title_no_deleted_account_and_an_ended_campaign_stays_ended(db_session):
    """Rakesh, 5 Nov 2026: CFOs were put back in a campaign minutes after theirs were ended."""
    await started(db_session)
    rep, ids, company = await _eligible(db_session)
    cfo = await make_prospect(db_session, company, first_name="Chris", email="chris@x-m10.example", email_grade="A", email_status="valid", prospect_status="ready", title="Chief Financial Officer")
    _, deleted, deleted_account = await _eligible(db_session, people=1, name="Deleted")
    _, merged, merged_account = await _eligible(db_session, people=1, name="Merged")
    await db_session.execute(text("UPDATE companies SET deleted_at = :at WHERE id = :id"), {"at": NOW, "id": deleted_account})
    await db_session.execute(text("UPDATE companies SET merged_into_id = :into WHERE id = :id"), {"into": company, "id": merged_account})
    await _ready_jobs(db_session)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert all([await _enrolled(db_session, person) for person in ids])
    for person in (cfo, *deleted, *merged):
        assert await _enrolled(db_session, person) is None
    # A rep, an admin or a clean-up ends one: the next run doesn't start them again.
    await db_session.execute(text("UPDATE enrollments SET status = 'stopped' WHERE contact_id = :id"), {"id": ids[1]})
    await db_session.commit()
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW + timedelta(days=1))
    assert await db_session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id == ids[1])) == 1


async def test_each_rep_gets_their_day_and_the_rest_come_tomorrow(db_session):
    admin = await started(db_session)
    await service.change_settings(db_session, admin, MigrationSettingsChange(drafts_per_rep_per_day=2), NOW)
    _, ids, _ = await _eligible(db_session, people=5)
    await _ready_jobs(db_session)
    state = await service.settings_of(db_session)
    await monday_drafts.run_drafts(db_session, state, NOW)
    assert await db_session.scalar(select(text("count(*)")).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id.in_(ids))) == 2
    current = await job(db_session, "M10")
    assert current.status == "running" and current.counts["waiting_for_tomorrow"] == 3
    await monday_drafts.run_drafts(db_session, state, NOW + timedelta(minutes=2))
    assert await db_session.scalar(select(text("count(*)")).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id.in_(ids))) == 2  # Still today.
    await monday_drafts.run_drafts(db_session, state, NOW + timedelta(days=1))
    assert await db_session.scalar(select(text("count(*)")).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id.in_(ids))) == 4
    await monday_drafts.run_drafts(db_session, state, NOW + timedelta(days=2))
    assert (await job(db_session, "M10")).status == "done"


async def test_no_inbox_doesnt_stop_the_drafts_and_nothing_is_sent(db_session):
    await started(db_session)
    _, ids, _ = await _eligible(db_session, people=1)
    await _ready_jobs(db_session)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    enrollment = await _enrolled(db_session, ids[0])
    assert enrollment.status == "active"  # Not queued for capacity, though this rep has no inbox at all.
    title = await db_session.scalar(text("SELECT title FROM tasks WHERE enrollment_id = :id AND title LIKE 'LinkedIn%' LIMIT 1"), {"id": enrollment.id})
    assert title.startswith("LinkedIn (manual): P0")
    # There's something on Review & send, though the campaign opens with a LinkedIn step they do by hand, whose note is written for them to copy.
    waiting = (await db_session.scalars(select(_d.channel).where(_d.contact_id == ids[0], _d.status == "draft"))).all()
    assert sorted(waiting) == ["email", "linkedin_connect"]
    assert (await db_session.scalars(select(_d).where(_d.contact_id == ids[0], _d.status.in_(("approved", "scheduled", "sent"))))).all() == []


async def test_a_rep_with_a_sender_gets_the_connection_as_a_draft(db_session):
    await started(db_session)
    rep, ids, _ = await _eligible(db_session, people=1)
    await with_sender(db_session, rep)
    await _ready_jobs(db_session)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert await db_session.scalar(select(_d).where(_d.contact_id == ids[0], _d.channel == "linkedin_connect")) is not None


async def test_someone_already_connected_skips_the_connection_step(db_session):
    await started(db_session)
    rep, ids, _ = await _eligible(db_session, people=1)
    await with_sender(db_session, rep)
    await linkedin.upsert(db_session, await batch_for(db_session), ids[0], rep, "connected", "heyreach", NOW)
    await _ready_jobs(db_session)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    enrollment = await _enrolled(db_session, ids[0])
    rows = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).all()
    assert [(row.kind, row.status, row.outcome) for row in rows][0] == ("linkedin", "skipped", "already_asked")
    assert rows[1].kind == "email"


# Warm-up


async def test_a_warming_inbox_can_send_by_hand_with_a_warning_and_the_crm_still_wont(db_session, monkeypatch):
    from tests.gtm.test_gtm_outreach_sending import FakeGmail

    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme-warm.com")
    rep = await rep_actor(db_session, "ae", inboxes=0)
    await make_inbox(db_session, rep, "warm@trybeacon.co", started=NOW - timedelta(days=3), created=NOW - timedelta(days=3))
    company = await make_account(db_session, name="Acme", domain="acme-warm.com", assigned_to_id=rep.user_id)
    contact = await make_prospect(db_session, company, first_name="Dana", email="dana@acme-warm.com", email_grade="A", email_status="valid", prospect_status="ready", timezone="UTC")
    sequence = await sequence_service.create(db_session, rep, name="Reviewed", template="blank", description=None, shared=True)
    await sequence_service.save_draft(db_session, rep, sequence.id, [email_step()])
    await sequence_service.publish(db_session, rep, sequence.id, None)
    await db_session.execute(text("UPDATE sequences SET reviewed = true WHERE id = :id"), {"id": sequence.id})
    version = await db_session.scalar(text("SELECT current_version_id FROM sequences WHERE id = :id"), {"id": sequence.id})
    enrollment = EnrollmentRecord(id=uuid.uuid4(), contact_id=contact, sequence_id=sequence.id, version_id=version, enrolled_by=rep.user_id, sender_id=rep.user_id, enrolled_at=NOW, current_step=0, status="active", timezone="UTC")
    db_session.add(enrollment)
    await db_session.flush()
    from gtm.modules.sequences import engine

    await engine.schedule_next(db_session, enrollment, after=0, base=NOW, conf=await engine.settings(db_session))
    draft = await db_session.scalar(select(_d).where(_d.contact_id == contact))
    draft.body, draft.subject, draft.status, draft.approved_by, draft.approved_at, draft.send_via = "Hi", "Hello", "approved", rep.user_id, NOW, "gmail_api"
    await db_session.commit()
    gmail = FakeGmail()

    @asynccontextmanager
    async def factory():
        yield db_session

    await sender.run_sends(factory, gmail, NOW + timedelta(minutes=1))
    await db_session.refresh(draft)
    assert gmail.sent == [] and draft.status == "approved" and draft.capacity_wait is True and "warming up" in draft.send_note
    opened = await actions.send_manually(db_session, rep, draft.id, NOW + timedelta(minutes=2))
    assert opened.inbox_email == "warm@trybeacon.co"


# What agents read


async def test_a_drafts_context_carries_the_history(db_session):
    company = await make_account(db_session, name="Acme", domain="acme-ctx.com")
    person = await make_prospect(db_session, company, first_name="Dana", touch_count=4, last_channel="email", history_outcome="no_reply", last_touched_at=datetime(2026, 9, 1))
    found = await context_service.for_contact(db_session, person, NOW)
    assert (found["contact"]["touch_count"], found["contact"]["last_channel"], found["contact"]["history_outcome"]) == (4, "email", "no_reply") and found["contact"]["last_touched_at"]


# Done means


async def test_done_means_reads_each_condition_from_the_data(db_session):
    await started(db_session)
    view = {check.key: check for check in await done_means.checks(db_session)}
    assert set(view) == {"jobs", "no_duplicates", "history", "prospecting", "agency", "silent", "credits", "linkedin", "drafts"}
    assert not view["jobs"].ok and "M3" in view["jobs"].detail
    assert view["silent"].ok and view["credits"].ok and view["prospecting"].ok
    assert not view["drafts"].ok

    # Each one that can go wrong, going wrong.
    company = await make_account(db_session, name="Deal Co", domain="deal-done.com")
    await db_session.execute(text("INSERT INTO deals (id, name, company_id, stage, email_cc_alias, created_at, updated_at) VALUES (:id, 'D', :c, 'qualified', :a, now(), now())"), {"id": uuid.uuid4(), "c": company, "a": uuid.uuid4().hex})
    db_session.add(MigrationAccountPlanRecord(company_id=company, owner_id=None, mode="new", detail={}, status="done", tries=0, updated_at=NOW))
    await make_prospect(db_session, company, linkedin_url="https://linkedin.com/in/same-done")
    await make_prospect(db_session, company, linkedin_url="https://www.linkedin.com/in/SAME-done/")
    lost = await make_prospect(db_session, company, first_name="Unsub")
    await db_session.execute(text("INSERT INTO activities (id, type, contact_id, metadata, created_at) VALUES (:id, 'email', :c, '{\"event\": \"unsubscribed\"}', now())"), {"id": uuid.uuid4(), "c": lost})
    agency_user = await make_user(db_session, role="agency")
    await make_account(db_session, name="Agency", domain="agency-done.com", assigned_to_id=agency_user)
    sender_user = await make_user(db_session, role="sdr")
    await with_sender(db_session, sender_user)
    await db_session.commit()
    view = {check.key: check for check in await done_means.checks(db_session)}
    assert not view["prospecting"].ok and not view["no_duplicates"].ok and "1 slugs" in view["no_duplicates"].detail
    assert not view["history"].ok and not view["agency"].ok and not view["linkedin"].ok


async def test_the_overview_carries_it(db_session):
    admin = await started(db_session)
    view = await service.overview(db_session, admin)
    assert len(view.done_means) == 9 and view.done_means[0].key == "jobs"


async def test_senders_and_the_key_are_set_on_the_page_and_the_key_never_comes_back(db_session):
    admin = await started(db_session, go=False)
    rep = await make_user(db_session, role="sdr", name="Sam")
    await db_session.commit()
    view = await service.save_linkedin(db_session, admin, LinkedInSetup(api_key="live-key", senders={rep: "4242"}), NOW)
    assert view.heyreach_key_set is True and "live-key" not in view.model_dump_json()
    assert next(item for item in view.reps if item.id == rep).heyreach_sender_id == "4242"
    assert (await db_session.get(UserRecord, rep, populate_existing=True)).heyreach_sender_id == "4242"
    state = await service.settings_of(db_session)
    assert state.heyreach_key_sealed
    assert linkedin.source_of(state) is not None
    view = await service.save_linkedin(db_session, admin, LinkedInSetup(senders={rep: ""}), NOW)
    assert next(item for item in view.reps if item.id == rep).heyreach_sender_id is None and view.heyreach_key_set is True
    with pytest.raises(Unprocessable, match="number"):
        await service.save_linkedin(db_session, admin, LinkedInSetup(senders={rep: "abc"}), NOW)
