"""The nightly relink logs every meeting it links, by ids only, so a run can be checked afterwards."""
from __future__ import annotations

import logging
from datetime import timedelta

from app.services.meeting_relink import relink_unlinked_meetings
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_deal, make_prospect


async def test_each_linked_meeting_is_logged_with_its_account_and_deal_and_nothing_else(db_session, caplog):
    hub = await make_account(db_session, name="Hubspoke Systems", domain="hubspoke.example")
    deal = await make_deal(db_session, hub, name="Hubspoke - Beacon")
    await make_prospect(db_session, hub, email="ana@hubspoke.example")
    when = utc_now_naive() - timedelta(days=2)
    linked = await insert_row(db_session, "meetings", title="Secret Title With Buyer", company_id=None, deal_id=None, scheduled_at=when, manually_linked=False, is_internal=False,
                              attendees=[{"email": "ana@hubspoke.example"}, {"email": "rae@beacon.li"}])  # fmt: skip
    stranger = await insert_row(db_session, "meetings", title="Nobody's call", company_id=None, deal_id=None, scheduled_at=when, manually_linked=False, is_internal=False,
                                attendees=[{"email": "someone@unrelated.example"}])  # fmt: skip

    with caplog.at_level(logging.INFO, logger="app.services.meeting_relink"):
        await relink_unlinked_meetings(db_session, dry_run=True)
    lines = [r.getMessage() for r in caplog.records if "meeting=" in r.getMessage()]
    assert lines == [f"meeting_relink: would link meeting={linked} company={hub} deal={deal}"]

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app.services.meeting_relink"):
        await relink_unlinked_meetings(db_session, dry_run=False)
    lines = [r.getMessage() for r in caplog.records if "meeting=" in r.getMessage()]
    assert lines == [f"meeting_relink: linked meeting={linked} company={hub} deal={deal}"]
    everything = " ".join(r.getMessage() for r in caplog.records)
    assert "Secret Title" not in everything and "ana@hubspoke" not in everything and str(stranger) not in everything
