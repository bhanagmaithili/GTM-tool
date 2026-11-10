"""Which account and deal a meeting belongs to: one resolver for the calendar, tl;dv and the nightly relink."""
from __future__ import annotations

from sqlalchemy import text

from app.services import link_resolver
from tests.gtm.factories import make_account, make_deal, make_prospect


async def _setup(db_session):
    hub = await make_account(db_session, name="Hubspoke Systems", domain="hubspoke.example")
    await db_session.execute(text("UPDATE companies SET additional_domains = '[\"hubspoke-group.example\"]'::jsonb WHERE id = :id"), {"id": hub})
    other = await make_account(db_session, name="Otherwise Inc", domain="otherwise.example")
    return hub, other, await make_deal(db_session, hub, name="Hubspoke - Beacon"), await make_deal(db_session, other, name="Otherwise - Beacon")


async def test_the_account_the_outside_people_belong_to_is_linked_and_its_deal_if_it_has_exactly_one_open(db_session):
    hub, _, deal, _ = await _setup(db_session)

    assert await link_resolver.resolve(db_session, ["Ana@Hubspoke.example", "rae@beacon.li"]) == link_resolver.Link(hub, deal)
    assert await link_resolver.resolve(db_session, ["lee@eu.hubspoke-group.example"]) == link_resolver.Link(hub, deal)  # another of its domains
    assert await link_resolver.resolve(db_session, ["someone@unrelated.example", "rae@beacon.li"]) == link_resolver.Link()

    second = await make_deal(db_session, hub, name="Hubspoke - Services")
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example"]) == link_resolver.Link(hub, None)  # two open deals: the account alone
    await db_session.execute(text("UPDATE deals SET stage = 'closed_lost' WHERE id = :d"), {"d": second})
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example"]) == link_resolver.Link(hub, deal)  # only one is open now


async def test_a_teammate_a_contact_on_another_deal_or_a_recent_deal_cannot_steer_it(db_session):
    hub, other, deal, other_deal = await _setup(db_session)
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    await db_session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id) VALUES (:d, :c)"), {"d": other_deal, "c": teammate})
    await db_session.execute(text("UPDATE deals SET last_activity_at = now() WHERE id = :d"), {"d": other_deal})  # the other deal is the busier one

    # A call with the hub's buyer that the teammate is on goes to the hub, not to the deal the teammate sits on.
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example", "tom@beacon.li"]) == link_resolver.Link(hub, deal)
    assert await link_resolver.resolve(db_session, ["tom@beacon.li"]) == link_resolver.Link()  # the teammate alone is no account


async def test_people_filed_under_an_account_find_it_and_a_domain_that_is_another_accounts_does_not(db_session):
    hub, other, deal, other_deal = await _setup(db_session)
    await make_prospect(db_session, hub, email="a@renamed.example")
    await make_prospect(db_session, hub, email="b@renamed.example")  # two contacts: a domain in use
    await make_prospect(db_session, hub, email="sam@lone.example")  # one contact: still the account's
    await make_prospect(db_session, hub, email="vic@otherwise.example")  # filed here, but that is another account's domain

    assert await link_resolver.resolve(db_session, ["x@renamed.example"]) == link_resolver.Link(hub, deal)
    assert await link_resolver.resolve(db_session, ["sam@lone.example"]) == link_resolver.Link(hub, deal)
    assert await link_resolver.resolve(db_session, ["vic@otherwise.example"]) == link_resolver.Link(other, other_deal)
    # Two of the hub's contacts use the other account's domain: they belong to the hub on a screen, but a call with that domain is still the owner's.
    await make_prospect(db_session, hub, email="w1@otherwise.example")
    await make_prospect(db_session, hub, email="w2@otherwise.example")
    assert await link_resolver.resolve(db_session, ["new@otherwise.example"]) == link_resolver.Link(other, other_deal)


async def test_a_customer_with_an_advisor_links_but_an_event_of_three_companies_or_a_title_naming_another_does_not(db_session):
    hub, other, deal, _ = await _setup(db_session)
    third = await make_account(db_session, name="Thirdparty Ltd", domain="thirdparty.example")  # an account with no deal

    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example", "adviser@fund.example"]) == link_resolver.Link(hub, deal)  # customer plus an advisor
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example", "adviser@thirdparty.example"]) == link_resolver.Link(hub, deal)  # the advisor is an account without a deal
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example", "o@otherwise.example"]) == link_resolver.Link()  # two accounts with deals: nobody's
    assert await link_resolver.resolve(db_session, ["a@hubspoke.example", "b@fund.example", "c@bank.example"]) == link_resolver.Link()  # three companies
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example"], title="Otherwise Inc and Beacon | Demo") == link_resolver.Link()  # the title names another
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example"], title="Hubspoke Systems and Beacon") == link_resolver.Link(hub, deal)
    assert third != hub


async def test_a_vendor_or_advisor_on_the_invite_is_never_the_account_a_meeting_links_to(db_session):
    """A Beeline legal call with a lawyer from our legal firm was linked to that firm, the only account among the guests."""
    firm = await make_account(db_session, name="Lawfirm", domain="lawfirm.example")
    await db_session.commit()
    assert (await link_resolver.resolve(db_session, ["a@beeline.example", "counsel@lawfirm.example"])).company_id == firm  # until it is on the list
    await db_session.execute(text("UPDATE workspace_settings SET vendor_domains = '[\"Lawfirm.example\"]'::json WHERE id = 1"))
    assert await link_resolver.resolve(db_session, ["a@beeline.example", "counsel@lawfirm.example"]) == link_resolver.Link()
    hub, _, deal, _ = await _setup(db_session)
    assert await link_resolver.resolve(db_session, ["ana@hubspoke.example", "counsel@lawfirm.example"]) == link_resolver.Link(hub, deal)
