"""The morning Day review email carries a Partnerships section over partner deals only (Partnerships batch 3, B5)."""
from __future__ import annotations

from datetime import datetime

from gtm.modules.dealcycle import dayreview
from gtm.platform import workspace
from tests.gtm.factories import make_account, make_deal

NOW = datetime(2026, 11, 9, 16, 0)


async def test_the_partnerships_digest_lists_partner_deals_only_and_leaves_the_session_on_sales(db_session):
    company = await make_account(db_session, name="Mako", domain="mako-e.example")
    await make_deal(db_session, company, name="Mako - Partnership", stage="p_identified", workspace="partner", assigned_to_id=None)
    await make_deal(db_session, company, name="Mako - Beacon", stage="demo_done", assigned_to_id=None)

    count, body = await dayreview.partnerships_digest(db_session, NOW)
    sales_count, sales_body = dayreview.digest(await dayreview.build(db_session, NOW))

    assert count >= 1 and "Mako - Partnership" in body and "Mako - Beacon" not in body
    assert "Mako - Beacon" in sales_body and "Mako - Partnership" not in sales_body and sales_count >= 1
    assert workspace.current(db_session) == workspace.SALES
