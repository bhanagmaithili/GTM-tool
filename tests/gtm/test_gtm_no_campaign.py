"""Accounts a rep owns with no campaign yet (Rakesh, 10 Nov 2026): My day's count and the Accounts list's idle filter agree."""
from __future__ import annotations

import uuid
from datetime import datetime

from gtm.modules.accounts import repo
from gtm.modules.myday import no_campaign
from gtm.modules.outreach import holds
from gtm.modules.outreach.schemas import PauseBody
from gtm.platform import workspace
from tests.gtm.factories import make_account, make_deal, make_prospect
from tests.gtm.test_gtm_outreach_sending import scene


async def _mine(session, rep, *, prospect: bool = False, **columns):
    account = await make_account(session, name=f"Co{uuid.uuid4().hex[:5]}", domain=f"c{uuid.uuid4().hex[:6]}.com", assigned_to_id=rep.user_id, **columns)
    if prospect:
        await make_prospect(session, account, prospect_status="ready")
    return account


async def _idle_ids(session, rep) -> set[uuid.UUID]:
    rows, _total = await repo.list_page(session, repo.AccountFilters(mine_for=rep.user_id, outreach="idle"), "recent", 200, 0)
    return {row.account.id for row in rows}


async def test_only_an_active_account_nobody_was_enrolled_at_counts_and_the_split_is_by_prospects(db_session):
    rep, contact, _ = await scene(db_session)  # an account of theirs with a campaign running
    bare, ready = await _mine(db_session, rep), await _mine(db_session, rep, prospect=True)
    parked, deal = await _mine(db_session, rep, account_status="not_a_fit"), await _mine(db_session, rep)
    await make_deal(db_session, deal, name="Open deal", stage="demo_done")
    held = await _mine(db_session, rep)
    await holds.place(db_session, rep, held, PauseBody(reason="other", comment="Holding it for the quarter."), datetime(2026, 11, 10, 12), review="approved", batch_id=uuid.uuid4())
    await db_session.flush()
    assert await _idle_ids(db_session, rep) == {bare, ready}
    counted = await no_campaign.for_rep(db_session, rep.user_id)
    assert (counted.workspace, counted.none_yet, counted.not_enrolled) == ("sales", 1, 1)
    assert contact and parked


async def test_someone_elses_accounts_dont_count_for_them(db_session):
    rep, *_ = await scene(db_session)
    other, *_ = await scene(db_session)
    await _mine(db_session, other)
    counted = await no_campaign.for_rep(db_session, rep.user_id)
    assert (counted.none_yet, counted.not_enrolled) == (0, 0)


async def test_a_partner_owner_counts_their_partner_accounts_with_no_partnerships_campaign(db_session):
    from sqlalchemy import text

    from gtm.modules.partner_accounts import reads
    from gtm.platform.types import utc_now_naive

    rep, *_ = await scene(db_session)

    async def partner_account(*, status=None, prospect=False, deal=False):
        company = await make_account(db_session, name=f"P{uuid.uuid4().hex[:5]}", domain=f"p{uuid.uuid4().hex[:6]}.com")
        await db_session.execute(
            text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, status, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, :status, :now, :now)"),
            {"id": uuid.uuid4(), "company": company, "ae": rep.user_id, "status": status, "now": utc_now_naive()},
        )
        if prospect:
            await make_prospect(db_session, company, prospect_status="ready")
        if deal:
            await make_deal(db_session, company, name="Partnership", stage="p_identified", workspace="partner")
        return company

    await partner_account()
    await partner_account(prospect=True)
    await partner_account(status="not_a_fit")
    await partner_account(deal=True)
    await db_session.flush()
    workspace.scope(db_session, workspace.PARTNER)
    assert await reads.no_campaign_count(db_session, rep.user_id, has_prospects=False) == 1
    assert await reads.no_campaign_count(db_session, rep.user_id, has_prospects=True) == 1
