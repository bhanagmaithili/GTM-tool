"""Re-enrich claims each person (no double spend) and the admins are told when people join a campaign with data missing (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from gtm.modules.enrichment import providers
from gtm.modules.prospect_runs import missing_notice, queueing, re_enrich, re_enrich_claims as claims
from gtm.modules.prospect_runs.re_enrich_models import ReEnrichClaimRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import now
from tests.gtm.test_gtm_re_enrich import _admin, _Background, _campaign

pytestmark = pytest.mark.asyncio


async def _ready(session, monkeypatch):
    await providers.save_settings(session, providers.DEFAULT_ORDER, 10, 1000, [], None, now(), apollo_fill_on=True)
    slot = await session.get(StudioJobSlotRecord, "prospecting")

    async def usable(_session):
        return slot

    monkeypatch.setattr(queueing, "usable_slot", usable)


async def test_a_second_admin_skips_people_already_claimed_and_is_charged_nothing_for_them(db_session, monkeypatch):
    rep, sequence, ids = await _campaign(db_session)
    await _ready(db_session, monkeypatch)
    first, second = await _admin(db_session), await _admin(db_session)
    started = await re_enrich.start(db_session, first, sequence, ["phone", "linkedin"], now(), _Background())
    assert started.asked == 3
    shown = await re_enrich.plan(db_session, second, sequence, ["phone", "linkedin"], now())
    assert (shown.asked, shown.running, shown.apollo_credits_worst_case) == (0, 3, 0) and shown.last_by == first.name
    assert any("being looked up now by Ann Admin" in line for line in shown.skipped)
    with pytest.raises(Unprocessable, match="already being looked up"):
        await re_enrich.start(db_session, second, sequence, ["phone", "linkedin"], now(), _Background())
    # Even forcing doesn't take someone who is being looked up right now.
    with pytest.raises(Unprocessable):
        await re_enrich.start(db_session, second, sequence, ["phone", "linkedin"], now(), _Background(), try_again=True)


async def test_nobody_is_held_back_for_a_recent_or_not_found_answer_only_for_a_lookup_running_now(db_session, monkeypatch):
    """R22 (14 Nov): an admin's click asks everyone selected again; the one hold left is someone being looked up right now."""
    rep, sequence, ids = await _campaign(db_session)
    await _ready(db_session, monkeypatch)
    admin = await _admin(db_session)
    task = _Background()
    await re_enrich.start(db_session, admin, sequence, ["phone", "linkedin"], now(), task)
    job = task.tasks[0][1][1]["job_id"]
    (await db_session.get(ProspectRecord, ids["no_linkedin"])).linkedin_url = "https://www.linkedin.com/in/found"
    await db_session.commit()
    assert await claims.finish(db_session, job, now()) == 3
    # An hour later: the one found is no longer missing; the two still missing something are asked again, with no "recent" or "tried, not found" hold.
    shown = await re_enrich.plan(db_session, admin, sequence, ["phone", "linkedin"], now() + timedelta(hours=1))
    assert (shown.people, shown.asked, shown.running, shown.recent, shown.not_found) == (2, 2, 0, 0, 0) and shown.skipped == []
    again = await re_enrich.start(db_session, admin, sequence, ["phone", "linkedin"], now() + timedelta(hours=1), _Background())
    assert again.asked == 2


async def test_a_claim_that_never_finishes_expires_so_nobody_stays_locked(db_session):
    contact = uuid.uuid4()
    await claims.claim(db_session, [contact], job_id="j1", sequence_id=None, by_id=uuid.uuid4(), by_name="Ann", fields=["phone"], forced=False, now=now())
    assert (await claims.standing(db_session, [contact], ["phone"], now() + timedelta(hours=1)))[contact].kind == "running"
    assert contact not in await claims.standing(db_session, [contact], ["phone"], now() + timedelta(hours=7))
    again = await claims.claim(db_session, [contact], job_id="j2", sequence_id=None, by_id=uuid.uuid4(), by_name="Bo", fields=["phone"], forced=False, now=now() + timedelta(hours=7))
    assert again == [contact]


async def test_a_stale_claim_whose_studio_run_is_still_running_is_not_released(db_session):
    from gtm.modules.sourcing.models import StudioRunRecord

    contact = uuid.uuid4()
    await claims.claim(db_session, [contact], job_id="live-job", sequence_id=None, by_id=uuid.uuid4(), by_name="Ann", fields=["phone"], forced=False, now=now())
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", status="running", is_test=False, queued_at=now(), counts={}, skipped=[], request={"job_id": "live-job"})
    db_session.add(run)
    await db_session.commit()
    assert (await claims.standing(db_session, [contact], ["phone"], now() + timedelta(hours=9)))[contact].kind == "running"
    run.status = "succeeded"
    await db_session.commit()
    assert contact not in await claims.standing(db_session, [contact], ["phone"], now() + timedelta(hours=9))


async def test_two_admins_pressing_at_the_same_moment_never_claim_the_same_person(gtm_database_url):
    engine = create_async_engine(gtm_database_url, poolclass=NullPool)
    people = [uuid.uuid4() for _ in range(40)]
    try:
        async def press(by: str) -> list[uuid.UUID]:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                won = await claims.claim(session, list(people), job_id=by, sequence_id=None, by_id=uuid.uuid4(), by_name=by, fields=["phone"], forced=False, now=now())
                await session.commit()
                return won

        one, two = await asyncio.gather(press("a" + uuid.uuid4().hex[:8]), press("b" + uuid.uuid4().hex[:8]))
        assert set(one).isdisjoint(two) and set(one) | set(two) == set(people)
    finally:
        async with AsyncSession(engine) as session:
            await session.execute(delete(ReEnrichClaimRecord).where(ReEnrichClaimRecord.contact_id.in_(people)))
            await session.commit()
        await engine.dispose()


async def _tasks(session, sequence, admin):
    return (await session.execute(text("SELECT status, title FROM tasks WHERE system_key = :key"), {"key": f"missing_data:{sequence}:{admin.user_id}"})).all()


async def test_people_joining_with_data_missing_raise_one_notice_for_each_admin_that_updates_and_never_when_nothing_is_missing(db_session):
    rep, sequence, ids = await _campaign(db_session)
    admin = await _admin(db_session)
    assert await missing_notice.missing(db_session, sequence) == {"phone": 2, "linkedin": 2, "email": 0}
    await missing_notice.after_enroll(db_session, sequence, now())
    [(state, title)] = await _tasks(db_session, sequence, admin)
    assert state == "open" and "2 missing a phone, 2 missing LinkedIn" in title and "missing an email" not in title
    sent = (await db_session.execute(text("SELECT count(*) FROM notification_sends WHERE event = 'campaign.missing_data' AND payload->>'owner_email' = :e"), {"e": admin.email})).scalar()
    # A second enrolment the same day: the same open notice with the new counts, and no second email.
    (await db_session.get(ProspectRecord, ids["both"])).linkedin_url = None
    await db_session.commit()
    await missing_notice.after_enroll(db_session, sequence, now() + timedelta(hours=2))
    [(state, title)] = await _tasks(db_session, sequence, admin)
    assert "3 missing LinkedIn" in title
    assert (await db_session.execute(text("SELECT count(*) FROM notification_sends WHERE event = 'campaign.missing_data' AND payload->>'owner_email' = :e"), {"e": admin.email})).scalar() == sent
    # Everything filled: the notice closes, and nothing new is raised.
    for one in ids.values():
        person = await db_session.get(ProspectRecord, one)
        person.phone, person.linkedin_url = "+15550123", "https://www.linkedin.com/in/x"
    await db_session.commit()
    await missing_notice.after_enroll(db_session, sequence, now() + timedelta(days=1))
    assert [state for state, _ in await _tasks(db_session, sequence, admin)] == ["completed"]


async def test_an_admin_starting_a_re_enrich_closes_the_notices_for_that_campaign(db_session, monkeypatch):
    rep, sequence, ids = await _campaign(db_session)
    await _ready(db_session, monkeypatch)
    admin = await _admin(db_session)
    await missing_notice.after_enroll(db_session, sequence, now())
    assert [state for state, _ in await _tasks(db_session, sequence, admin)] == ["open"]
    await re_enrich.start(db_session, admin, sequence, ["phone", "linkedin"], now(), _Background())
    assert [state for state, _ in await _tasks(db_session, sequence, admin)] == ["completed"]


async def test_the_notice_shows_on_the_admins_my_day_as_a_task_for_the_campaign(db_session):
    from gtm.modules.tasks import repo

    rep, sequence, ids = await _campaign(db_session)
    admin = await _admin(db_session)
    await missing_notice.after_enroll(db_session, sequence, now())
    rows = (await db_session.execute(repo.base_query().where(repo.tasks.c.system_key == f"missing_data:{sequence}:{admin.user_id}"))).all()
    [item] = await repo.to_items(db_session, admin, rows)
    assert (item.kind, item.recommended_action, item.record.type, item.record.id) == ("task", "missing_data", "sequence", sequence)
    _ = select
