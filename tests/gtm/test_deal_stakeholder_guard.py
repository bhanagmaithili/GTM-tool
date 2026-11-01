"""The syncs that follow a meeting or a thread to its deal don't put a teammate or another account's contact on it, and the
nightly relink doesn't let a teammate pick the deal."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.models.meeting import Meeting
from app.services import calendar_sync, personal_email_sync, tldv_sync
from app.services.deal_linker import contact_fits_deal
from app.services.meeting_relink import _resolve_link
from tests.gtm.factories import link_stakeholder, make_account, make_deal, make_prospect


async def _on_deal(db_session, deal_id, contact_id) -> bool:
    return bool(await db_session.scalar(text("SELECT count(*) FROM deal_contacts WHERE deal_id = :d AND contact_id = :c"), {"d": deal_id, "c": contact_id}))


async def test_only_the_accounts_own_people_fit_a_deal(db_session):
    hub, other = await make_account(db_session, name="Hub Co", domain="hub.example"), await make_account(db_session, name="Other Co", domain="other.example")
    deal, loose = await make_deal(db_session, hub), await make_deal(db_session, None, name="No account")
    own = await make_prospect(db_session, hub, email="ana@hub.example")
    unplaced = await make_prospect(db_session, None, email="kim@hub.example")
    elsewhere = await make_prospect(db_session, other, email="tess@other.example")
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    outreach = await make_prospect(db_session, hub, email="rae@beaconli.com")
    playing_a_buyer = await make_prospect(db_session, hub, email="rae+tp1@beacon.li")

    assert [await contact_fits_deal(db_session, deal, c) for c in (own, unplaced, elsewhere, teammate, outreach, playing_a_buyer)] == [True, True, False, False, False, True]
    assert [await contact_fits_deal(db_session, loose, c) for c in (elsewhere, teammate)] == [True, False]


@pytest.mark.parametrize("module", [tldv_sync, calendar_sync, personal_email_sync], ids=lambda m: m.__name__.rsplit(".", 1)[-1])
async def test_each_sync_links_the_accounts_people_and_refuses_the_rest(db_session, module):
    hub, other = await make_account(db_session, name="Hub Co", domain="hub.example"), await make_account(db_session, name="Other Co", domain="other.example")
    deal = await make_deal(db_session, hub)
    own = await make_prospect(db_session, hub, email="ana@hub.example")
    elsewhere = await make_prospect(db_session, other, email="tess@other.example")
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")

    for person in (own, elsewhere, teammate):
        await module._ensure_deal_contact(db_session, deal, person)
    await db_session.flush()

    assert [await _on_deal(db_session, deal, person) for person in (own, elsewhere, teammate)] == [True, False, False]


async def test_a_teammate_on_a_deal_does_not_pull_another_accounts_meeting_to_it(db_session):
    hub = await make_account(db_session, name="Hub Co", domain="hub.example")
    deal = await make_deal(db_session, hub)
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    buyer = await make_prospect(db_session, hub, email="ana@hub.example")
    await link_stakeholder(db_session, deal, teammate)
    await link_stakeholder(db_session, deal, buyer)
    await db_session.flush()

    # A call with another company that the teammate was on: nobody on it is the account's.
    elsewhere = Meeting(title="Shiseido x Beacon", attendees=[{"email": "venkat@shiseido.example"}, {"email": "tom@beacon.li"}])
    assert await _resolve_link(db_session, elsewhere) == (None, None, [])

    # A call with the account's own buyer still finds its deal, the teammate beside them or not.
    with_buyer = Meeting(title="Hub demo", attendees=[{"email": "ana@hub.example"}, {"email": "tom@beacon.li"}])
    company, found, contacts = await _resolve_link(db_session, with_buyer)
    assert (company.id, found.id, contacts) == (hub, deal, [buyer])
