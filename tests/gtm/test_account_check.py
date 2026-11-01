"""The one answer to "does this belong to this deal's account": people, meetings and mail."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.platform import account_check
from gtm.platform.account_check import Account
from tests.gtm.factories import link_stakeholder, make_account, make_deal, make_prospect

@pytest.fixture(autouse=True)
def settings(monkeypatch):
    """The ``is_ours`` rule reads the shared-inbox setting; the settings need a database URL to load, which these checks never use."""
    from gtm.platform.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused/unused")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


ACME, OTHER = uuid.uuid4(), uuid.uuid4()
acme = Account(company_id=ACME, domains=frozenset({"acme.example", "acme-group.example"}), learned=frozenset({"oldname.example"}))


class TestPeople:
    def test_the_address_decides_not_where_the_contact_is_filed(self):
        assert acme.person_belongs("ana@acme.example", OTHER)  # the right person filed under the wrong account
        assert acme.person_belongs("lee@eu.acme-group.example", None)  # another of its domains, and a subdomain
        assert acme.person_belongs("old@oldname.example", OTHER)  # a domain its own contacts use
        assert not acme.person_belongs("tess@elsewhere.example", OTHER)  # another account's contact
        assert not acme.person_belongs("tess@elsewhere.example", ACME)  # even filed under this one: a mistake in the data

    def test_a_teammate_never_belongs_though_a_person_added_anyone_else_by_hand(self):
        advisor, teammate = uuid.uuid4(), uuid.uuid4()
        added = Account(ACME, acme.domains, acme.learned, by_person=frozenset({advisor, teammate}))
        assert added.person_belongs("adviser@consulting.example", None, advisor)
        assert not added.person_belongs("tom@beacon.li", None, teammate)
        assert not added.person_belongs("rae@beaconli.com", None)
        assert added.person_belongs("rae+tp1@beacon.li", None, advisor)  # someone playing a buyer is an outside address added by hand

    def test_without_a_work_address_the_account_it_is_filed_under_decides(self):
        assert acme.person_belongs("ana@gmail.com", ACME) and acme.person_belongs(None, ACME) and acme.person_belongs("ana@gmail.com", None)
        assert not acme.person_belongs("ana@gmail.com", OTHER) and not acme.person_belongs(None, OTHER)

    def test_what_cannot_be_compared_stays(self):
        nothing = Account(company_id=ACME)
        assert nothing.person_belongs("ana@anywhere.example", ACME) and not nothing.person_belongs("ana@anywhere.example", OTHER)
        assert Account().person_belongs("ana@anywhere.example", OTHER)  # a deal with no account


class TestMeetings:
    def test_a_customer_with_an_advisor_belongs_but_the_advisor_alone_does_not(self):
        customer, advisor = {"email": "ana@acme.example"}, {"email": "adviser@fund.example"}
        assert acme.meeting_belongs([customer, advisor, {"email": "rae@beacon.li"}])
        assert not acme.meeting_belongs([advisor, {"email": "rae@beacon.li"}])

    def test_a_hand_link_a_stakeholder_or_nobody_outside_belongs(self):
        stakeholder = uuid.uuid4()
        known = Account(ACME, acme.domains, acme.learned, stakeholders={stakeholder: "kim@consulting.example"})
        assert acme.meeting_belongs([{"email": "x@elsewhere.example"}], manually_linked=True)
        assert known.meeting_belongs([{"email": "KIM@consulting.example"}]) and known.meeting_belongs([{"contact_id": str(stakeholder)}])
        assert acme.meeting_belongs([{"email": "rae@beacon.li"}]) and acme.meeting_belongs(None)
        assert not acme.meeting_belongs([{"email": "x@elsewhere.example"}])

    def test_an_account_with_nothing_to_compare_keeps_its_meetings(self):
        assert Account(company_id=ACME).meeting_belongs([{"email": "x@elsewhere.example"}])


class TestMail:
    def test_mail_belongs_by_contact_by_an_outside_address_or_when_nobody_outside_is_on_it(self):
        person = uuid.uuid4()
        known = Account(ACME, acme.domains, acme.learned, stakeholders={person: "kim@consulting.example"})
        assert known.mail_belongs(person, "rae@beacon.li") and known.mail_belongs(None, "Kim <kim@consulting.example>")
        assert acme.mail_belongs(None, "rae@beacon.li", "ana@acme.example") and acme.mail_belongs(None, "rae@beacon.li", "tom@beacon.li")
        assert not acme.mail_belongs(None, "reminder@tool.example", "tom@beacon.li")
        assert not acme.mail_belongs(uuid.uuid4(), "rae@beacon.li", "tess@elsewhere.example")


async def test_load_learns_aliases_from_contacts_filed_under_the_account_and_reads_who_was_added_by_hand(db_session):
    acct = await make_account(db_session, name="Acme Co", domain="acme.example")
    await db_session.execute(text("UPDATE companies SET additional_domains = '[\"acme-group.example\"]'::jsonb WHERE id = :id"), {"id": acct})
    deal, empty = await make_deal(db_session, acct, name="Acme - Beacon"), await make_deal(db_session, None, name="No account")
    own = await make_prospect(db_session, acct, email="ana@acme.example")
    renamed = [await make_prospect(db_session, acct, email=f"p{n}@oldname.example") for n in (1, 2)]
    lone = await make_prospect(db_session, acct, email="sam@once.example")
    advisor = await make_prospect(db_session, None, email="adviser@consulting.example")
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    for person in (own, *renamed, lone, advisor, teammate):
        await link_stakeholder(db_session, deal, person)
    await db_session.execute(text("UPDATE deal_contacts SET by_person = true WHERE contact_id IN (:a, :t)"), {"a": advisor, "t": teammate})

    accounts = await account_check.load(db_session, [deal, empty])

    mine = accounts[deal]
    assert mine.domains == {"acme.example", "acme-group.example"} and mine.learned == {"oldname.example"}
    assert set(mine.stakeholders) == {own, *renamed, advisor}  # the lone off-domain address and the teammate don't belong
    assert accounts[empty] == Account() and await account_check.load(db_session, []) == {}
