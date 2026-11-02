"""An account someone's said to leave alone stays out of prospecting: marked do not target, or ignored until a date that hasn't come."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility, older_review, set_aside
from gtm.modules.sourcing import known
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.errors import NotFound, Unprocessable
from tests.gtm.factories import make_deal, make_user
from tests.gtm.test_gtm_migration_older_review import _older, _plan_again, _ready, _sent_to_m7, automatic  # noqa: F401
from tests.gtm.test_gtm_migration_studio import NOW, job, plan_of, queued_runs, rep_account, slots_wired, start, tick  # noqa: F401

LATER = date(2027, 2, 1)


@pytest.fixture(autouse=True)
def _batches_of_ten(monkeypatch):
    monkeypatch.setattr("gtm.modules.migration.studio_jobs.PROSPECT_BATCH", 10)
    monkeypatch.setattr("gtm.modules.migration.older_review.PROSPECT_BATCH", 10)
    monkeypatch.setattr("gtm.modules.migration.studio_jobs.PROSPECT_RUNS_AT_ONCE", 3)
    monkeypatch.setattr("gtm.modules.migration.older_review.PROSPECT_RUNS_AT_ONCE", 3)


async def _row_of(session, company) -> SourcingAccountRecord | None:
    return await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.company_id == company).execution_options(populate_existing=True))


async def test_review_later_ignores_the_account_and_gives_annie_a_task_on_the_day(db_session):
    annie = await make_user(db_session, role="admin", name="The Reviewer", email="annie@beacon.li")
    rep = await make_user(db_session, role="ae", name="The Rep")
    company, _ = await rep_account(db_session, "Later Co")

    done, skipped = await set_aside.review_later(db_session, rep, [company], LATER, NOW)

    assert (done, skipped) == (["Later Co"], [])
    row = await _row_of(db_session, company)
    assert (row.status, row.ignore_reason, row.review_after, row.reviewed_by_id, row.domain) == ("ignored", "review_later", LATER, rep, "later-co.com")
    task = (await db_session.execute(text("SELECT title, status, due_at, assigned_to_id, entity_type, entity_id, recommended_action FROM tasks WHERE entity_id = :c"), {"c": company})).one()
    assert tuple(task) == ("Revisit Later Co", "open", datetime(2027, 2, 1), annie, "company", company, "revisit_agency_account")

    # Sourcing's own rule holds it too until the day, as with one ignored in the queue.
    skip = await known.build(db_session, NOW.date())
    assert "later-co.com" in skip.entries
    assert "later-co.com" not in (await known.build(db_session, LATER)).entries


async def test_review_later_wants_a_future_date_and_leaves_a_row_someone_is_working(db_session):
    rep = await make_user(db_session, role="ae", name="The Rep")
    company, _ = await rep_account(db_session, "Worked Co")
    with pytest.raises(Unprocessable):
        await set_aside.review_later(db_session, rep, [company], NOW.date(), NOW)

    assert (await set_aside.review_later(db_session, rep, [company], LATER, NOW))[0] == ["Worked Co"]
    row = await _row_of(db_session, company)
    row.status = "backlog"
    await db_session.flush()
    assert await set_aside.review_later(db_session, rep, [company], LATER, NOW) == ([], ["Worked Co: already backlog"])
    assert row.status == "backlog"

    row.status = "ignored"
    await db_session.flush()
    # Done twice it's still one task.
    assert (await set_aside.review_later(db_session, rep, [company], LATER, NOW))[1] == ["Worked Co: already ignored"]
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE entity_id = :c"), {"c": company}) == 1


async def test_do_not_target_marks_each_once_and_says_which(db_session):
    company, _ = await rep_account(db_session, "Marked Co")
    assert await set_aside.do_not_target(db_session, [company], NOW) == ["Marked Co"]
    assert await set_aside.do_not_target(db_session, [company], NOW) == []
    assert (await db_session.get(AccountRecord, company, populate_existing=True)).disposition == "do_not_target"


async def test_the_plan_leaves_them_out_even_with_a_live_deal_until_the_date_comes(db_session):
    await start(db_session)
    rep = await make_user(db_session, role="ae", name="The Rep")
    later, _ = await rep_account(db_session, "Later Co")
    await make_deal(db_session, later, name="Later", stage="demo_done")
    marked, _ = await rep_account(db_session, "Marked Co")
    await make_deal(db_session, marked, name="Marked", stage="demo_done")
    kept, _ = await rep_account(db_session, "Kept Co")
    await make_deal(db_session, kept, name="Kept", stage="demo_done")
    await set_aside.review_later(db_session, rep, [later], LATER, NOW)
    await set_aside.do_not_target(db_session, [marked], NOW)
    await db_session.commit()

    await tick(db_session)

    assert await plan_of(db_session, later) is None and await plan_of(db_session, marked) is None
    assert await plan_of(db_session, kept) is not None
    left_out = (await job(db_session, "M5")).report["left_out_by_reason"]
    assert left_out["review_later"] == 1 and left_out["do_not_target"] == 1

    # A date that's come frees it.
    (await _row_of(db_session, later)).review_after = NOW.date()
    await db_session.commit()
    await _plan_again(db_session)
    assert await plan_of(db_session, later) is not None


async def test_m7_skips_one_set_aside_after_it_was_planned_and_still_finishes(db_session):
    await start(db_session, go=False)
    planned, _ = await rep_account(db_session, "Planned Co")
    kept, _ = await rep_account(db_session, "Kept Co")
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, planned)).status == eligibility.PLANNED

    await set_aside.do_not_target(db_session, [planned], NOW)
    await db_session.commit()
    picked = eligibility.set_aside(NOW.date())
    assert planned in set((await db_session.scalars(picked)).all()) and kept not in set((await db_session.scalars(picked)).all())

    from tests.gtm.test_gtm_migration_studio import everything_started, rakesh

    await everything_started(db_session, await rakesh(db_session), NOW)
    await tick(db_session, NOW + timedelta(minutes=1))
    sent = _sent_to_m7(await queued_runs(db_session))
    assert str(kept) in sent and str(planned) not in sent
    assert (await plan_of(db_session, planned)).status == eligibility.PLANNED


async def test_annie_doesnt_see_or_approve_one_set_aside_and_whats_approved_doesnt_run(db_session, automatic):  # noqa: F811
    admin = await _ready(db_session)
    waiting, _ = await _older(db_session, "Waiting Co")
    approved, _ = await _older(db_session, "Approved Co")
    other, _ = await _older(db_session, "Other Co")
    await db_session.commit()
    await tick(db_session)
    await older_review.approve(db_session, admin, [approved], NOW)
    assert {item.company for item in (await older_review.listing(db_session, admin, NOW.date())).items} == {"Waiting Co", "Other Co"}

    await set_aside.review_later(db_session, admin.user_id, [waiting, approved], LATER, NOW)
    await db_session.commit()

    assert {item.company for item in (await older_review.listing(db_session, admin, NOW.date())).items} == {"Other Co"}
    assert {row.name for row in await older_review.waiting_accounts(db_session)} == {"Other Co"}
    with pytest.raises(NotFound):
        await older_review.approve(db_session, admin, [waiting], NOW)
    await tick(db_session, NOW + timedelta(minutes=1))
    assert await queued_runs(db_session) == []
    assert (await plan_of(db_session, other)).status == eligibility.OLDER
