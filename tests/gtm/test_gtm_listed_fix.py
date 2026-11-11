"""What batch 1 of the stuck list showed (10 Nov): phone-only people never reached Apollo, an initial surname was refused, a bounced email was not replaced, and a 0 token count came from a run that never asked MoltSets."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from gtm.modules.enrichment import hooks, identity, providers
from gtm.modules.enrichment.models import PhoneRevealRecord, ProviderCallRecord
from gtm.modules.migration import guards
from gtm.modules.prospect_runs import batches
from gtm.modules.prospects.commands import PersonFacts
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.tools import enrich_listed_contacts as tool
from tests.gtm.factories import make_account, make_prospect

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 10, 23, 52)


async def director(session, company, **columns: Any) -> uuid.UUID:
    values = {"first_name": "Dana", "last_name": "Lee", "title": "Chief Operating Officer", "email": None, "linkedin_url": "https://www.linkedin.com/in/x", "phone": None, "prospect_status": "ready", "do_not_contact": False, **columns}
    return await make_prospect(session, company, **values)


async def calls(session) -> list[tuple[str, str, str | None]]:
    return sorted((c.field, c.outcome, c.reason) for c in (await session.scalars(select(ProviderCallRecord))).all())


async def test_a_phone_only_person_is_in_the_apollo_fill_even_when_studio_was_asked_nothing_for_them(db_session):
    company = await make_account(db_session, name="Coupa", domain="coupa.com")
    phone_only = await director(db_session, company, email="x@coupa.com", first_name="Pia", last_name="Phone")
    with_email = await director(db_session, company, email=None, first_name="Eve", last_name="Mail")
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, tokens_now=0, apollo_fill_on=True)
    entries = [tool.Entry(phone_only, ["phone"]), tool.Entry(with_email, ["email"])]
    rows = await tool.plan(db_session, entries, NOW + timedelta(minutes=1), phone_for_listed=True, phone_budget=0)
    phone_row = rows[0]
    # MoltSets' tokens are at the floor: nothing for Studio, and the plan says the phone goes to Apollo alone.
    assert phone_row.studio == [] and phone_row.no_studio_phone and phone_row.apollo == ["phone"]
    assert rows[1].studio == ["email"] and not rows[1].no_studio_phone

    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    run = batches.queue(db_session, slot, [(company, batches.ENRICH)], NOW, job="listed_enrich", only_contacts=[str(phone_only), str(with_email)], wanted={str(r.entry.contact_id): r.wanted for r in rows}, no_studio_phone=[str(phone_only)])
    await db_session.commit()
    sent = {item["contact_id"]: item["missing"] for item in (await batches.build(db_session, run, NOW + timedelta(minutes=1)))["accounts"][0]["contacts"]}
    assert str(phone_only) not in sent and sent[str(with_email)] == ["email"]  # Studio is asked only for the second
    run.status, run.ended_at = "succeeded", NOW + timedelta(minutes=3)
    await hooks.after_run(db_session, run, NOW + timedelta(minutes=3))
    assert run.counts[hooks.KEY]["people"] == {str(phone_only): ["phone"], str(with_email): ["email"]}  # the phone-only person is not lost


async def test_people_with_nothing_for_studio_are_asked_of_apollo_directly_one_at_a_time(db_session, monkeypatch):
    company = await make_account(db_session, name="Coupa", domain="coupa.com")
    person = await director(db_session, company, email="x@coupa.com")
    await db_session.commit()
    row = (await tool.plan(db_session, [tool.Entry(person, ["phone"])], NOW, phone_budget=0))[0]

    class Phoneless:
        name = "apollo"
        is_demo = False

        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            self.calls.append(kwargs)
            return PersonFacts(first_name="Dana", last_name="Lee", provider_id="ap-1")

    source = Phoneless()
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: source)
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")

    class Factory:
        def __call__(self):
            class Context:
                async def __aenter__(self_c):
                    return db_session

                async def __aexit__(self_c, *exc):
                    return None

            return Context()

    monkeypatch.setattr(tool, "get_session_factory", lambda: Factory())
    async def no_wait(seconds: float) -> None:
        return None

    monkeypatch.setattr(tool.asyncio, "sleep", no_wait)
    await tool._ask_apollo_directly([row], uuid.uuid4(), 1, None)
    assert [call["phone_webhook_url"] is None for call in source.calls] == [True, False]  # the match first, then the phone reveal once it is this person
    assert (await db_session.scalar(select(PhoneRevealRecord.status).where(PhoneRevealRecord.contact_id == person))) == "pending"


@pytest.mark.parametrize(
    ("ours", "theirs", "expected"),
    [
        (("Stephanie", "L."), ("Stephanie", "Lewis"), identity.WEAK),
        (("Stephanie", "L"), ("Stephanie", "Lewis"), identity.WEAK),
        (("Stephanie", "Lewis"), ("Stephanie", "L."), identity.WEAK),
        (("Stephanie", "L."), ("Stephanie", "Wong"), identity.MISMATCH),
        (("Stephanie", "L."), ("Stella", "Lewis"), identity.MISMATCH),  # the first name must still match
        (("Steph", "L."), ("Stephanie", "Lewis"), identity.WEAK),  # a nickname does
        (("S.", "L."), ("Stephanie", "Lewis"), identity.WEAK),
    ],
)
def test_a_surname_that_is_only_an_initial_is_a_weak_match_when_it_starts_the_other(ours, theirs, expected):
    assert identity.assess(*ours, *theirs) == expected


async def test_a_weak_initial_match_writes_phone_and_linkedin_but_an_email_only_at_the_accounts_domain(db_session):
    company = await make_account(db_session, name="Coupa", domain="coupa.com")
    contact = await director(db_session, company, first_name="Stephanie", last_name="L.", email=None, linkedin_url=None)
    await db_session.commit()

    class Apollo:
        name = "apollo"
        is_demo = False

        def __init__(self, email: str) -> None:
            self.email = email

        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            return PersonFacts(first_name="Stephanie", last_name="Lewis", email=self.email, linkedin_url="https://www.linkedin.com/in/slewis", provider_id="ap")

    assert await providers.apollo_fill(db_session, contact, {"email", "linkedin_url"}, NOW, source=Apollo("stephanie.lewis@elsewhere.com")) == ["linkedin_url"]
    assert any(f == "email" and o == "mismatch" and "weak name match" in (r or "") for f, o, r in await calls(db_session))
    other = await director(db_session, company, first_name="Stephanie", last_name="L.", email=None, linkedin_url="https://www.linkedin.com/in/other", phone=None)
    await db_session.commit()
    assert await providers.apollo_fill(db_session, other, {"email"}, NOW, source=Apollo("stephanie.lewis@coupa.com")) == ["email"]


async def test_a_bounced_email_is_replaced_by_a_different_one_and_the_old_one_is_kept(db_session):
    company = await make_account(db_session, name="Coupa", domain="coupa.com")
    contact = await director(db_session, company, first_name="Stephen", last_name="Knipe", email="old.address@coupa.com", email_status="bounced")
    same = await director(db_session, company, first_name="Sam", last_name="Same", email="same@coupa.com", email_status="bounced")
    mine = await director(db_session, company, first_name="Mia", last_name="Mine", email="mine@coupa.com")
    await db_session.commit()

    class Apollo:
        name = "apollo"
        is_demo = False

        def __init__(self, email: str, first: str, last: str) -> None:
            self.facts = PersonFacts(first_name=first, last_name=last, email=email, provider_id="x")

        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            return self.facts

    assert await providers.apollo_fill(db_session, contact, {"email"}, NOW, source=Apollo("stephen.knipe@coupa.com", "Stephen", "Knipe")) == ["email"]
    await db_session.commit()
    row = await db_session.get(ProspectRecord, contact)
    await db_session.refresh(row)
    assert (row.email, row.email_status) == ("stephen.knipe@coupa.com", "unknown") and row.enrichment_data["previous_emails"] == ["old.address@coupa.com"]

    # The same address that bounced is not a find, and costs nothing.
    assert await providers.apollo_fill(db_session, same, {"email"}, NOW, source=Apollo("same@coupa.com", "Sam", "Same")) == []
    # A person's own working address is kept, and the credit Apollo spent is recorded as kept, with why.
    assert await providers.apollo_fill(db_session, mine, {"email"}, NOW, source=Apollo("mia.mine@coupa.com", "Mia", "Mine")) == []
    seen = await calls(db_session)
    assert ("email", "found", None) in seen or any(f == "email" and o == "found" for f, o, _ in seen)
    assert any(o == "none" and "same address" in (r or "") for _, o, r in seen)
    assert any(o == "kept" and "already have" in (r or "") for _, o, r in seen)
    await db_session.commit()
    kept = (await db_session.scalars(select(ProviderCallRecord).where(ProviderCallRecord.contact_id == mine))).one()
    assert kept.credits == 1


async def report(session, tokens: int, calls_made: int | None, ended: datetime) -> None:
    usage: dict[str, Any] = {"moltsets_tokens_left": tokens}
    if calls_made is not None:
        usage["moltsets_calls"] = calls_made
    session.add(StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", workflow_id="wf", status="succeeded", section="sales", is_test=False, queued_at=ended, started_at=ended, ended_at=ended, counts={}, skipped=[], usage=usage))
    await session.commit()


async def test_a_zero_count_from_a_run_that_never_called_moltsets_is_not_a_count(db_session):
    await report(db_session, 92, 6, NOW - timedelta(hours=3))
    await report(db_session, 0, 0, NOW)  # the run that ended before asking: its usage starts at 0
    assert (await guards.reported_tokens(db_session))[0] == 92
    await report(db_session, 0, 4, NOW + timedelta(minutes=1))  # a real 0 after real calls does count
    assert (await guards.reported_tokens(db_session))[0] == 0
    await report(db_session, 7, None, NOW + timedelta(minutes=2))  # an older workflow that doesn't say how many calls: trusted as before
    assert (await guards.reported_tokens(db_session))[0] == 7


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("http://linkedin.com/in/jane-doe", "https://www.linkedin.com/in/jane-doe", True),
        ("https://www.linkedin.com/in/jane-doe/", "linkedin.com/in/jane-doe", True),
        ("https://uk.linkedin.com/in/Jane-Doe?trk=x", "https://www.linkedin.com/in/jane-doe", True),
        ("https://www.linkedin.com/in/jane-doe", "https://www.linkedin.com/in/jane-doe-2", False),
        ("", "https://www.linkedin.com/in/jane-doe", False),
        (None, None, False),
    ],
)
def test_a_linkedin_address_written_another_way_is_the_same_profile(one, other, same):
    from gtm.modules.prospects.commands import same_linkedin

    assert same_linkedin(one, other) is same


async def test_a_phone_apollo_already_had_is_written_with_its_source_and_type(db_session):
    from gtm.modules.prospecting.people_sources import facts_from_apollo

    assert facts_from_apollo({"id": "x", "phone_numbers": [{"sanitized_number": "+15125550111", "type_cd": "mobile"}]}).phone_type == "mobile"
    assert facts_from_apollo({"id": "x", "phone_numbers": [{"raw_number": "5125550111", "type_cd": "work_hq"}]}).phone_type == "hq"
    assert facts_from_apollo({"id": "x", "phone_numbers": []}).phone_type is None

    company = await make_account(db_session, name="Coupa", domain="coupa.com")
    contact = await director(db_session, company, first_name="Stephen", last_name="Knipe", email="s@coupa.com")
    await db_session.commit()

    class Apollo:
        name = "apollo"
        is_demo = False

        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            return PersonFacts(first_name="Stephen", last_name="Knipe", phone="+15125550123", phone_type="mobile", provider_id="x")

    assert await providers.apollo_fill(db_session, contact, {"phone"}, NOW, source=Apollo()) == ["phone"]
    await db_session.commit()
    row = await db_session.get(ProspectRecord, contact)
    await db_session.refresh(row)
    assert (row.phone, row.phone_source, row.phone_type) == ("+15125550123", "apollo", "mobile")


async def test_the_same_profile_written_another_way_is_never_rewritten_by_apollo_or_studio(db_session):
    from gtm.modules.prospect_runs.results import _Fields

    company = await make_account(db_session, name="Coupa", domain="coupa.com")
    contact = await director(db_session, company, first_name="Stephen", last_name="Knipe", email="s@coupa.com", linkedin_url="http://linkedin.com/in/stephen-knipe", phone="+15125550123")
    await db_session.commit()

    class Apollo:
        name = "apollo"
        is_demo = False

        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            return PersonFacts(first_name="Stephen", last_name="Knipe", linkedin_url="https://www.linkedin.com/in/stephen-knipe/", provider_id="x")

    assert await providers.apollo_fill(db_session, contact, {"linkedin_url"}, NOW, source=Apollo(), force=True) == []
    row = await db_session.get(ProspectRecord, contact)
    fields = _Fields(row, uuid.uuid4(), NOW)
    assert fields.take("linkedin_url", "https://www.linkedin.com/in/stephen-knipe") is True
    assert row.linkedin_url == "http://linkedin.com/in/stephen-knipe" and not fields.changed and "linkedin_url" not in fields.conflicts
    # A different profile is still handled as before: it never replaces a value somebody chose, and is kept beside it.
    assert fields.take("linkedin_url", "https://www.linkedin.com/in/someone-else") is False
    assert row.linkedin_url == "http://linkedin.com/in/stephen-knipe" and "linkedin_url" in fields.conflicts


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        ({"moltsets_tokens_left": -1, "phone_tokens_left": 92, "moltsets_calls": 3}, 92),  # the Contact Fixer: -1 is "unknown", the phone count is 92
        ({"moltsets_tokens_left": 92, "phone_tokens_left": -1}, None),  # the reverse: the phone count says unknown, and the other key is not a stand-in
        ({"moltsets_tokens_left": 92, "phone_tokens_left": 92}, 92),  # the batch's own run
        ({"moltsets_tokens_left": 0, "phone_tokens_left": 0, "moltsets_calls": 4}, 0),  # a real 0 after real calls
        ({"moltsets_tokens_left": -1, "phone_tokens_left": -1}, None),
        ({"exa_searches": 0, "moltsets_records": 0}, None),  # neither key
        ({"moltsets_tokens_left": 41}, 41),  # an older workflow that only has the one key
        ({"moltsets_tokens_left": -1}, None),
        ({"phone_tokens_left": None, "moltsets_tokens_left": 92}, None),  # the phone key is there with nothing in it: says nothing
        ({"phone_tokens_left": "92"}, 92),
        ({"phone_tokens_left": "many"}, None),
    ],
)
def test_the_phone_token_count_is_read_from_phone_tokens_left_and_minus_one_is_never_a_count(usage, expected):
    assert guards.count_in(usage) == expected


async def test_the_newest_run_with_a_real_phone_count_is_the_one_the_crm_goes_by(db_session):
    async def run(usage: dict[str, Any], minutes: int, **counts: Any) -> None:
        when = NOW + timedelta(minutes=minutes)
        db_session.add(StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting.fix", workflow_id="wf", status="succeeded", section="sales", is_test=False, queued_at=when, started_at=when, ended_at=when, counts=counts, skipped=[], usage=usage))
        await db_session.commit()

    assert await guards.reported_tokens(db_session) == (None, None)
    await run({"moltsets_tokens_left": 92, "phone_tokens_left": 92, "moltsets_calls": 6}, 0)  # the batch
    await run({"moltsets_tokens_left": -1, "phone_tokens_left": 92, "moltsets_calls": 3}, 5)  # a Fixer run after it: -1 and 92
    assert (await guards.reported_tokens(db_session))[0] == 92
    await run({"moltsets_tokens_left": -1, "phone_tokens_left": -1}, 6)  # nothing known: the run before it still stands
    await run({"exa_searches": 0}, 7)  # a run that never asked MoltSets reports neither
    assert (await guards.reported_tokens(db_session))[0] == 92
    await run({"moltsets_tokens_left": 92, "phone_tokens_left": -1}, 8)  # the reverse is not a count either
    assert (await guards.reported_tokens(db_session))[0] == 92
    await run({"moltsets_tokens_left": 0, "phone_tokens_left": 0, "moltsets_calls": 5}, 9)  # a real 0 after real calls is the count
    assert (await guards.reported_tokens(db_session))[0] == 0
    # Per account, the lowest real figure of the newest run that has any.
    await run({}, 10, account_usage={"a": {"phone_tokens_left": 40, "moltsets_tokens_left": -1}, "b": {"phone_tokens_left": -1}, "c": {"moltsets_tokens_left": 30}})
    assert (await guards.reported_tokens(db_session))[0] == 30
