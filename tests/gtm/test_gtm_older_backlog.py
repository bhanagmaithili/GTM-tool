"""Approving an older account (Rakesh, 4 Nov): it waits in the Account Backlog as "Prospecting underway", Annie picks its AE
and SDR there, and when prospecting finishes it goes to them, who are told. Her Nudge tells its current owners without changing them."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility, older_backlog, older_review
from gtm.modules.migration.older_backlog import OwnersAfterProspecting
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import backlog
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import bearer, make_prospect, make_user, token_for
from tests.gtm.test_gtm_migration_older_review import _older, _ready, automatic  # noqa: F401
from tests.gtm.test_gtm_migration_studio import NOW, plan_of, queued_runs, slots_wired, tick  # noqa: F401


async def _bells(session, user_id) -> list[str]:
    return [row[0] for row in await session.execute(text("SELECT title FROM notifications WHERE user_id = :u AND type = 'account_nudge' ORDER BY created_at"), {"u": user_id})]


async def _backlog_row(session, company) -> SourcingAccountRecord:
    return await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.company_id == company).execution_options(populate_existing=True))


@pytest.mark.usefixtures("automatic")
async def test_approve_keeps_it_in_the_backlog_and_it_goes_to_the_picked_owners_when_prospecting_finishes(db_session):
    admin = await _ready(db_session)
    company, sdr = await _older(db_session, "Older Co")
    person = await make_prospect(db_session, company, sdr_id=sdr)
    ae = await make_user(db_session, role="ae", name="Picked Ae")
    await db_session.commit()
    await tick(db_session)

    await older_review.approve(db_session, admin, [company], NOW)
    row = await _backlog_row(db_session, company)
    assert row.status == "backlog" and row.routing_notes[-1]["reason"] == older_backlog.NOTE
    items, _ = await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 50, 0, NOW.date())
    [listed] = [item for item in items if item.company_id == company]
    assert listed.prospecting_underway is not None and listed.prospecting_underway.suggested_sdr.id == sdr

    # Assigning it the usual way waits: it goes to whoever's picked when prospecting finishes.
    outcome = await backlog.assign(db_session, admin, {"sales"}, [row.id], ae, NOW, anyway=True)
    assert outcome.changed == 0 and "Prospecting is underway" in outcome.skipped[0]["reason"]
    chosen = await older_backlog.choose(db_session, admin, row.id, OwnersAfterProspecting(ae_id=ae, sdr_id=sdr), NOW)
    assert (chosen.chosen_ae.name, chosen.chosen_sdr.id) == ("Picked Ae", sdr)
    assert (await db_session.get(AccountRecord, company, populate_existing=True)).assigned_to_id is None

    await tick(db_session)
    plan = await plan_of(db_session, company)
    assert plan.status == eligibility.QUEUED, (plan.status, plan.detail)
    run = (await queued_runs(db_session))[0]
    run.status, run.ended_at, run.usage, run.counts = "succeeded", NOW, {}, {"accounts_done": [str(company)]}
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, company)).status == eligibility.DONE
    account = await db_session.get(AccountRecord, company, populate_existing=True)
    assert (account.assigned_to_id, account.sdr_id) == (ae, sdr)
    assert (await db_session.get(ProspectRecord, person, populate_existing=True)).assigned_to_id == ae
    assert (await _backlog_row(db_session, company)).status == "assigned"
    assert await _bells(db_session, ae) == [older_backlog.ASSIGNED_TITLE] and await _bells(db_session, sdr) == [older_backlog.ASSIGNED_TITLE]
    with pytest.raises(Exception, match="Prospecting has finished"):
        await older_backlog.choose(db_session, admin, row.id, OwnersAfterProspecting(ae_id=ae), NOW)


async def test_nudge_tells_the_current_owners_and_names_one_who_has_left(db_session, api):
    admin = await _ready(db_session)
    company, sdr = await _older(db_session, "Nudge Co")
    await db_session.commit()
    await tick(db_session)
    # After it was planned for Annie, an AE takes it and its SDR leaves.
    ae = await make_user(db_session, role="ae", name="Now Ae")
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae WHERE id = :c"), {"ae": ae, "c": company})
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :s"), {"s": sdr})
    await db_session.commit()

    listing = await older_review.listing(db_session, admin, NOW.date())
    assert [(item.ae, item.sdr) for item in listing.items if item.company_id == company] == [("Now Ae", "Nudge Co rep (left)")]
    done = await older_review.nudge(db_session, admin, company, NOW)
    assert (done.told, done.left) == (["Now Ae"], ["Nudge Co rep"])
    assert len(await _bells(db_session, ae)) == 1 and await _bells(db_session, sdr) == []
    # Twice the same day doesn't double up.
    assert (await older_review.nudge(db_session, admin, company, NOW)).told == []
    routed = await api.post(f"/api/v2/migration/older-accounts/{company}/nudge", headers=bearer(token_for(admin.user_id, "admin")))
    assert routed.status_code == 200, routed.text
    assert (await db_session.get(AccountRecord, company, populate_existing=True)).assigned_to_id == ae


@pytest.mark.usefixtures("automatic")
async def test_an_approved_account_dismissed_from_the_backlog_doesnt_run(db_session):
    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Dismissed Co")
    await db_session.commit()
    await tick(db_session)
    await older_review.approve(db_session, admin, [company], NOW)
    row = await _backlog_row(db_session, company)
    outcome = await backlog.dismiss(db_session, {"sales"}, [row.id], "Not now after all", NOW)
    assert outcome.changed == 1
    await tick(db_session)
    assert await queued_runs(db_session) == [] and (await plan_of(db_session, company)).status == eligibility.APPROVED


@pytest.mark.usefixtures("automatic")
async def test_the_backlog_planner_doesnt_start_a_second_run_for_an_approved_account(db_session):
    from gtm.modules.prospect_runs import planning

    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Once Co")
    await db_session.commit()
    await tick(db_session)
    await older_review.approve(db_session, admin, [company], NOW)
    assert (await _backlog_row(db_session, company)).prospect_requested_at is not None
    assert await planning.plan_backlogged(db_session, NOW, allowed=True) == 0
    await tick(db_session)
    assert len(await queued_runs(db_session)) == 1
