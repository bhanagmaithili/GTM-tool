"""The one answer to "does this belong to this deal's account": people, meetings and mail."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.platform import account_check
from gtm.platform.account_check import Account
from tests.gtm.factories import link_stakeholder, make_account, make_deal, make_prospect, make_user

@pytest.fixture(autouse=True)
def settings(monkeypatch):
    """The ``is_ours`` rule reads the shared-inbox setting; the settings need a database URL to load, which these checks never use."""
    from gtm.platform.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused/unused")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


ACME, OTHER = uuid.uuid4(), uuid.uuid4()
acme = Account(company_id=ACME, domains=frozenset({"acme.example", "acme-group.example"}), learned=frozenset({"oldname.example"}),
               owners={"acme.example": ACME, "acme-group.example": ACME, "partner.example": OTHER, "elsewhere.example": OTHER})  # fmt: skip


class TestPeople:
    def test_the_account_s_domains_aliases_and_learned_aliases_belong_wherever_the_contact_is_filed(self):
        assert acme.person_belongs("ana@acme.example", OTHER)  # the right person filed under the wrong account
        assert acme.person_belongs("lee@eu.acme-group.example", None)  # another of its domains, and a subdomain
        assert acme.person_belongs("old@oldname.example", OTHER)  # a domain its own contacts use

    def test_the_same_name_on_another_ending_is_the_accounts_too_when_it_is_distinctive(self):
        widget = Account(company_id=ACME, domains=frozenset({"widgetworks.example"}), owners={"widgetworks.example": ACME})
        assert widget.person_belongs("ann@widgetworks.io", OTHER) and widget.person_belongs("ann@widgetworks.com.au", OTHER)
        assert not widget.person_belongs("ann@widget.io", OTHER)  # a different name
        assert not Account(ACME, frozenset({"acme.example"})).person_belongs("ann@acme.io", OTHER)  # too short a name to tell

    def test_another_accounts_domain_or_a_contact_filed_under_another_account_does_not(self):
        assert not acme.person_belongs("tess@partner.example", ACME)  # a partner that is an account itself, though filed here
        assert not acme.person_belongs("tess@elsewhere.example", None)
        assert not acme.person_belongs("sam@stranger.example", OTHER)  # nothing known of the domain, filed under another account

    def test_anyone_else_belongs_a_lone_address_filed_under_the_account_or_nothing_to_judge_them_by(self):
        assert acme.person_belongs("sam@subsidiary.example", ACME) and acme.person_belongs("sam@subsidiary.example", None)
        assert acme.person_belongs("ana@gmail.com", ACME) and acme.person_belongs(None, ACME) and acme.person_belongs("ana@gmail.com", None)
        assert not acme.person_belongs("ana@gmail.com", OTHER) and not acme.person_belongs(None, OTHER)

    def test_a_teammate_never_belongs_though_a_person_added_anyone_else_by_hand(self):
        advisor, teammate = uuid.uuid4(), uuid.uuid4()
        added = Account(ACME, acme.domains, acme.learned, by_person=frozenset({advisor, teammate}), owners=acme.owners)
        assert added.person_belongs("adviser@partner.example", OTHER, advisor)  # even another account's, because a person said so
        assert not added.person_belongs("tom@beacon.li", None, teammate)
        assert not added.person_belongs("rae@beaconli.com", None)
        assert added.person_belongs("rae+tp1@beacon.li", None, advisor)  # someone playing a buyer is an outside address added by hand

    def test_a_deal_with_no_account_judges_nobody_but_teammates(self):
        assert Account().person_belongs("ana@anywhere.example", OTHER) and not Account().person_belongs("tom@beacon.li", None)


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


async def test_load_learns_aliases_reads_who_was_added_by_hand_and_knows_every_accounts_domain(db_session):
    acct = await make_account(db_session, name="Acme Co", domain="acme.example")
    await db_session.execute(text("UPDATE companies SET additional_domains = '[\"acme-group.example\"]'::jsonb WHERE id = :id"), {"id": acct})
    partner = await make_account(db_session, name="Partner Co", domain="partner.example")
    deal, empty = await make_deal(db_session, acct, name="Acme - Beacon"), await make_deal(db_session, None, name="No account")
    user = await make_user(db_session, name="Rae Rep", email="rae@beacon.li")
    own = await make_prospect(db_session, acct, email="ana@acme.example")
    renamed = [await make_prospect(db_session, acct, email=f"p{n}@oldname.example") for n in (1, 2)]
    lone = await make_prospect(db_session, acct, email="sam@once.example")  # filed under the account, on a domain nobody else uses
    partners = [await make_prospect(db_session, acct, email=f"q{n}@partner.example") for n in (1, 2)]  # two of them: in use, though it is another account's domain
    stray = await make_prospect(db_session, acct, email="z@elsewhere.example")  # one of them, on another account's domain
    await make_account(db_session, name="Elsewhere Co", domain="elsewhere.example")
    advisor = await make_prospect(db_session, None, email="adviser@consulting.example")
    chosen = await make_prospect(db_session, None, email="kim@chosen.example")
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    for person in (own, *renamed, lone, *partners, stray, teammate):
        await link_stakeholder(db_session, deal, person)
    await link_stakeholder(db_session, deal, advisor, added_by=user)  # a person said so
    await link_stakeholder(db_session, deal, chosen, role="champion")  # a role only a person chooses

    accounts = await account_check.load(db_session, [deal, empty])

    mine = accounts[deal]
    assert mine.domains == {"acme.example", "acme-group.example"} and mine.learned == {"oldname.example", "partner.example"}
    assert mine.owners["partner.example"] == partner and mine.by_person == {advisor, chosen}
    assert set(mine.stakeholders) == {own, *renamed, lone, *partners, advisor, chosen}  # not the teammate, not the lone address on another account's domain
    assert mine.filed == {"ana@acme.example", "p1@oldname.example", "p2@oldname.example", "sam@once.example", "q1@partner.example", "q2@partner.example"}  # not the stray
    assert mine.mail_belongs(None, "rae@beacon.li", "sam@once.example") and not mine.mail_belongs(None, "rae@beacon.li", "z@elsewhere.example")
    assert mine.meeting_belongs([{"email": "SAM@once.example"}]) and not mine.meeting_belongs([{"email": "z@elsewhere.example"}])
    assert accounts[empty].company_id is None and await account_check.load(db_session, []) == {}
