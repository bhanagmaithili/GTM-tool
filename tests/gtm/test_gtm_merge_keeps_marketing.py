"""A merge keeps the loser's marketing details when the winner has none (Rakesh, 5 Nov), as Coupa Software into Coupa."""
from __future__ import annotations

from datetime import datetime

from app.models.company import Company
from app.services.company_lifecycle import merge_companies
from tests.gtm.factories import make_account, make_user


async def test_a_marketing_only_loser_makes_the_winner_shared_with_its_pair_and_channel(db_session):
    ae = await make_user(db_session, role="ae", name="Mk Ae")
    sdr = await make_user(db_session, role="sdr", name="Mk Sdr")
    sales_ae = await make_user(db_session, role="ae", name="Sales Ae")
    winner = await make_account(db_session, name="Coupa", assigned_to_id=sales_ae)
    loser = await make_account(db_session, name="Coupa Software", lead_origin="marketing", marketing_channel="events", assigned_to_id=ae, sdr_id=sdr, sdr_name="Mk Sdr")
    await db_session.commit()

    await merge_companies(db_session, await db_session.get(Company, winner), await db_session.get(Company, loser))
    await db_session.commit()
    db_session.expire_all()
    kept = await db_session.get(Company, winner)
    assert (kept.marketing_channel, kept.marketing_ae_id, kept.marketing_sdr_id, kept.marketing_sdr_name) == ("events", ae, sdr, "Mk Sdr")
    assert kept.marketing_shared_at is not None and kept.lead_origin != "marketing" and kept.assigned_to_id == sales_ae


async def test_a_winner_keeps_its_own_marketing_details(db_session):
    mine = await make_user(db_session, role="ae", name="Winner Mk Ae")
    theirs = await make_user(db_session, role="ae", name="Loser Mk Ae")
    shared_at = datetime(2026, 10, 1)
    winner = await make_account(db_session, name="Keeps Co", marketing_channel="webinar", marketing_ae_id=mine, marketing_shared_at=shared_at)
    loser = await make_account(db_session, name="Keeps Co Inc", marketing_channel="events", marketing_ae_id=theirs, marketing_shared_at=datetime(2026, 11, 1))
    await db_session.commit()

    await merge_companies(db_session, await db_session.get(Company, winner), await db_session.get(Company, loser))
    await db_session.commit()
    db_session.expire_all()
    kept = await db_session.get(Company, winner)
    assert (kept.marketing_channel, kept.marketing_ae_id, kept.marketing_shared_at) == ("webinar", mine, shared_at)
