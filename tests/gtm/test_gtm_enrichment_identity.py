"""Is Apollo's match this person, and may its email be written (Rakesh, 10 Nov): the identity, nickname, address-pattern and domain rules."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import select

from gtm.modules.enrichment import identity, providers
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.prospects.commands import PersonFacts
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.factories import make_account, make_prospect

NOW = datetime(2026, 11, 10, 18, 0)


@pytest.mark.parametrize(
    ("ours", "theirs", "expected"),
    [
        (("Rachelle", "Johnston"), ("Rachelle", "Johnston"), identity.STRONG),
        (("Rachelle", "Johnston"), ("rachelle", "JOHNSTON"), identity.STRONG),
        (("José", "Núñez"), ("Jose", "Nunez"), identity.STRONG),  # accents
        (("Ana", "Smith-Jones"), ("Ana", "Smith Jones"), identity.STRONG),  # hyphen and space
        (("Ana", "Smith-Jones"), ("Ana", "Smith"), identity.STRONG),  # one has more of the name
        (("Ron", "Davis Jr."), ("Ron", "Davis"), identity.STRONG),  # suffix
        (("Robert", "Lee"), ("Bob", "Lee"), identity.STRONG),
        (("Mike", "Lee"), ("Michael", "Lee"), identity.STRONG),
        (("Elizabeth", "Lee"), ("Liz", "Lee"), identity.STRONG),
        (("Liz", "Lee"), ("Beth", "Lee"), identity.STRONG),
        (("Chris", "Lee"), ("Christina", "Lee"), identity.STRONG),
        (("R", "Lee"), ("Robert", "Lee"), identity.WEAK),  # only an initial
        (("Robert", "Lee"), ("R.", "Lee"), identity.WEAK),
        (("Robert", ""), ("Robert", "Lee"), identity.WEAK),  # no surname on our side
        (("Robert", "Lee"), (None, None), identity.WEAK),  # nothing to check
        (("Rachelle", "Johnston"), ("Rachelle", "Johnson"), identity.MISMATCH),  # right first name, other surname
        (("Rachelle", "Johnston"), ("Rachel", "Johnston"), identity.STRONG),
        (("Robert", "Lee"), ("Roger", "Lee"), identity.MISMATCH),
        (("Robert", "Lee"), ("Q", "Lee"), identity.MISMATCH),  # an initial that doesn't match
        (("Ana", "Smith"), ("Ana", "Jones"), identity.MISMATCH),
        (("Ana", "Li"), ("Ana", "Lim"), identity.MISMATCH),  # short surnames don't half-match
    ],
)
def test_identity(ours, theirs, expected):
    assert identity.assess(*ours, *theirs) == expected


@pytest.mark.parametrize(
    "local",
    [
        "rachelle.johnston", "rachellejohnston", "r.johnston", "rjohnston", "rachelle.j", "rachellej", "rachelle", "johnston", "johnston.rachelle", "jrachelle", "r_johnston", "rachelle-johnston",
        "rachelle_johnston", "rachelle.m.johnston", "rachellemjohnston", "r.m.johnston", "johnston.r", "johnstonr", "j.rachelle", "Rachelle.Johnston", "rachelle.johnston+sales", "rachelle.johnston2",
        "rach.johnston", "liz.johnston",
    ],
)
def test_the_usual_address_patterns_fit(local):
    names = [("Rachelle", "Johnston")] if "rach." not in local and "liz" not in local else [("Rachelle", "Johnston"), ("Elizabeth", "Johnston"), ("Rach", "Johnston")]
    assert identity.email_kind(f"{local}@varian.com", *names) == "pattern"


@pytest.mark.parametrize("local", ["info", "sales", "careers", "hello", "contact", "support", "hr", "jobs", "no-reply", "noreply", "Info", "sales2", "customer.service"])
def test_role_addresses_are_never_written(local):
    assert identity.email_kind(f"{local}@varian.com", ("Rachelle", "Johnston")) == "role"


def test_an_address_that_fits_no_pattern_is_unusual():
    assert identity.email_kind("rj77x@varian.com", ("Rachelle", "Johnston")) == "unusual"
    assert identity.email_kind("someoneelse@varian.com", ("Rachelle", "Johnston")) == "unusual"
    assert identity.email_kind("rachelle.johnston@varian.com", ("", "")) == "unusual"


class Apollo:
    name = "apollo"
    is_demo = False

    def __init__(self, facts: PersonFacts) -> None:
        self.facts, self.calls = facts, []

    async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
        self.calls.append(kwargs)
        return self.facts


async def varian(session, **columns: Any) -> tuple[uuid.UUID, uuid.UUID]:
    company = await make_account(session, name="Varian", domain="varian.com")
    contact = await make_prospect(session, company, first_name="Rachelle", last_name="Johnston", email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False, **columns)
    await session.commit()
    return company, contact


async def outcomes(session) -> list[tuple[str, str, str | None]]:
    return sorted((c.field, c.outcome, c.reason) for c in (await session.scalars(select(ProviderCallRecord))).all())


async def stored(session, contact: uuid.UUID) -> ProspectRecord:
    await session.commit()
    row = await session.get(ProspectRecord, contact)
    await session.refresh(row)
    return row


async def test_rachelle_johnston_style_right_first_name_other_surname_is_a_mismatch_and_nothing_is_written(db_session):
    _, contact = await varian(db_session)
    wrong = Apollo(PersonFacts(first_name="Rachelle", last_name="Johnson", email="rachelle.johnson@siemens-healthineers.com", linkedin_url="https://www.linkedin.com/in/other", phone="+15125550100", provider_id="x"))
    assert await providers.apollo_fill(db_session, contact, {"email", "linkedin_url", "phone"}, NOW, source=wrong) == []
    row = await stored(db_session, contact)
    assert (row.email, row.linkedin_url, row.phone) == (None, None, None)
    assert {outcome for _, outcome, _ in await outcomes(db_session)} == {"mismatch"}
    assert len(wrong.calls) == 1  # and no phone reveal was asked for the wrong person


async def test_trimble_style_a_sister_domain_with_a_strong_name_match_is_written_and_flagged_for_review(db_session):
    company, contact = await varian(db_session)
    sister = Apollo(PersonFacts(first_name="Rachelle", last_name="Johnston", email="rachelle.johnston@trimble.com", linkedin_url="https://www.linkedin.com/in/rachelle", provider_id="x"))
    changed = await providers.apollo_fill(db_session, contact, {"email", "linkedin_url"}, NOW, source=sister)
    row = await stored(db_session, contact)
    assert sorted(changed) == ["email", "linkedin_url"] and row.email == "rachelle.johnston@trimble.com"
    assert row.enrichment_data["review_flags"] == {"email": ["other-domain"]}
    assert ("email", "found", "other-domain") in await outcomes(db_session)
    # Nothing was added to the account's own domains.
    from gtm.modules.accounts.models import AccountRecord

    assert not (await db_session.get(AccountRecord, company)).additional_domains


async def test_a_weak_match_needs_the_accounts_own_domain_for_the_email_but_phone_and_linkedin_follow_the_identity_alone(db_session):
    _, contact = await varian(db_session)
    weak = Apollo(PersonFacts(first_name="R", last_name="Johnston", email="r.johnston@trimble.com", linkedin_url="https://www.linkedin.com/in/rj", provider_id="x"))
    changed = await providers.apollo_fill(db_session, contact, {"email", "linkedin_url"}, NOW, source=weak)
    row = await stored(db_session, contact)
    assert changed == ["linkedin_url"] and row.email is None and row.linkedin_url == "https://www.linkedin.com/in/rj"
    assert any(f == "email" and o == "mismatch" and "weak name match" in (r or "") for f, o, r in await outcomes(db_session))
    # The same weak match at the account's own domain is written.
    _, other = await varian_two(db_session)
    home = Apollo(PersonFacts(first_name="R", last_name="Johnston", email="r.johnston@varian.com", provider_id="y"))
    assert await providers.apollo_fill(db_session, other, {"email"}, NOW, source=home) == ["email"]


async def varian_two(session) -> tuple[uuid.UUID, uuid.UUID]:
    from gtm.modules.accounts.models import AccountRecord

    account = (await session.scalars(select(AccountRecord).where(AccountRecord.domain == "varian.com"))).one()
    contact = await make_prospect(session, account.id, first_name="Rachelle", last_name="Johnston", email=None, linkedin_url=None, prospect_status="ready", do_not_contact=False)
    await session.commit()
    return account.id, contact


async def test_a_role_address_is_never_written_and_an_unusual_one_is_written_and_flagged(db_session):
    _, contact = await varian(db_session)
    role = Apollo(PersonFacts(first_name="Rachelle", last_name="Johnston", email="info@varian.com", provider_id="x"))
    assert await providers.apollo_fill(db_session, contact, {"email"}, NOW, source=role) == []
    assert (await stored(db_session, contact)).email is None
    _, second = await varian_two(db_session)
    odd = Apollo(PersonFacts(first_name="Rachelle", last_name="Johnston", email="rj77x@varian.com", provider_id="y"))
    assert await providers.apollo_fill(db_session, second, {"email"}, NOW, source=odd) == ["email"]
    row = await stored(db_session, second)
    assert row.email == "rj77x@varian.com" and row.enrichment_data["review_flags"] == {"email": ["unusual-address"]}
    assert ("email", "found", "unusual-address") in await outcomes(db_session)


async def test_a_nickname_matches_and_a_persons_own_email_is_still_never_replaced(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    contact = await make_prospect(db_session, company, first_name="Robert", last_name="Lee", email="typed@acme.com", linkedin_url=None, prospect_status="ready", do_not_contact=False)
    await db_session.commit()
    bob = Apollo(PersonFacts(first_name="Bob", last_name="Lee", email="bob.lee@acme.com", linkedin_url="https://www.linkedin.com/in/boblee", provider_id="x"))
    assert await providers.apollo_fill(db_session, contact, {"email", "linkedin_url"}, NOW, source=bob) == ["linkedin_url"]
    assert (await stored(db_session, contact)).email == "typed@acme.com"
