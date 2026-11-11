"""Apollo phone reveal by webhook: asked once, answered later, taken once, and a re-enrich that waits for it (enrichment plan Stage B, 10 Nov)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from gtm.modules.enrichment import hooks, phone_reveals, providers
from gtm.modules.enrichment.models import PhoneRevealRecord, ProviderCallRecord
from gtm.modules.prospecting import people
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospects.commands import PersonFacts
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import make_account, make_prospect

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 10, 18, 0)


class PhonelessApollo:
    """Knows the person, has no phone yet: the number comes later by webhook."""

    name = "apollo"
    is_demo = False

    def __init__(self, person: str = "ap-9") -> None:
        self.calls: list[dict[str, Any]] = []
        self.person = person

    async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
        self.calls.append(kwargs)
        return PersonFacts(provider_id=self.person)


@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


def numbers(*items: tuple[str, str]) -> dict[str, Any]:
    return {"status": "success", "people": [{"id": "ap-9", "phone_numbers": [{"sanitized_number": number, "type_cd": kind} for number, kind in items]}]}


def url() -> str:
    return f"/api/v1/enrichment/apollo-phone/{providers.webhook_token()}"


async def waiting_person(session, *, phone: str | None = None, domain: str = "acme.com") -> tuple[uuid.UUID, uuid.UUID]:
    company = await make_account(session, name="Acme", domain=domain)
    contact = await make_prospect(session, company, email=f"a@{domain}.example", linkedin_url=f"https://www.linkedin.com/in/{domain}", phone=phone, prospect_status="ready", do_not_contact=False, title="VP of Implementation")
    return company, contact


async def spend(session) -> list[tuple[str, str, int]]:
    return [(c.field, c.outcome, c.credits) for c in (await session.scalars(select(ProviderCallRecord).order_by(ProviderCallRecord.at, ProviderCallRecord.outcome))).all()]


async def test_a_phone_is_asked_of_apollo_with_the_webhook_and_nothing_is_spent_until_it_answers(db_session):
    _, contact = await waiting_person(db_session)
    source = PhonelessApollo()
    await db_session.commit()

    assert await providers.apollo_fill(db_session, contact, {"phone"}, NOW, source=source) == []
    await db_session.commit()
    # The first look never asks for a phone; the second, once the match is known to be this person, does.
    assert source.calls[0]["phone_webhook_url"] is None and source.calls[1]["phone_webhook_url"].endswith(f"/api/v1/enrichment/apollo-phone/{providers.webhook_token()}")
    reveal = await providers.pending_reveal(db_session, contact)
    assert reveal is not None and reveal.apollo_person_id == "ap-9" and await spend(db_session) == []
    # Asked already: the same person isn't asked again for a month, unless a rep clicks.
    await providers.apollo_fill(db_session, contact, {"phone"}, NOW + timedelta(days=1), source=source)
    assert len(source.calls) == 2
    await providers.apollo_fill(db_session, contact, {"phone"}, NOW + timedelta(days=1), source=source, force=True)
    assert len(source.calls) == 4


async def test_the_webhook_needs_its_secret_and_takes_a_mobile_number_once(db_session, v1_api):
    _, contact = await waiting_person(db_session)
    await providers.apollo_fill(db_session, contact, {"phone"}, NOW, source=PhonelessApollo())
    await db_session.commit()

    assert (await v1_api.post("/api/v1/enrichment/apollo-phone/wrong", json=numbers(("+15125550111", "mobile")))).status_code == 401
    assert (await v1_api.post(f"/api/v1/enrichment/apollo-phone/{providers.webhook_token()[:-1]}x", json={})).status_code == 401
    assert await db_session.scalar(select(ProspectRecord.phone).where(ProspectRecord.id == contact)) is None

    answer = await v1_api.post(url(), json=numbers(("+15125550222", "work_hq"), ("+15125550111", "mobile")))
    assert answer.status_code == 200 and answer.json() == {"ok": True, "handled": 1}
    row = await db_session.get(ProspectRecord, contact)
    await db_session.refresh(row)
    assert (row.phone, row.phone_source, row.phone_type) == ("+15125550111", "apollo", "mobile")
    assert await spend(db_session) == [("phone", "found", 5)]

    # A repeat of the same callback does nothing more.
    again = await v1_api.post(url(), json=numbers(("+15125550999", "mobile")))
    assert again.json()["handled"] == 0
    await db_session.refresh(row)
    assert row.phone == "+15125550111" and await spend(db_session) == [("phone", "found", 5)]
    # Someone Apollo knows but nobody asked about, and a body with no people, are fine too.
    assert (await v1_api.post(url(), json={"people": [{"id": "nobody", "phone_numbers": []}]})).json()["handled"] == 0
    assert (await v1_api.post(url(), json={})).status_code == 200


async def test_no_number_found_is_recorded_as_not_found_and_a_persons_own_number_is_never_replaced(db_session, v1_api):
    _, none_contact = await waiting_person(db_session)
    await providers.apollo_fill(db_session, none_contact, {"phone"}, NOW, source=PhonelessApollo())
    await db_session.commit()
    assert (await v1_api.post(url(), json={"people": [{"id": "ap-9", "phone_numbers": []}]})).json()["handled"] == 1
    reveal = await db_session.scalar(select(PhoneRevealRecord).where(PhoneRevealRecord.contact_id == none_contact))
    assert reveal.status == "none" and await spend(db_session) == [("phone", "none", 0)]

    # The rep typed a number while Apollo was looking: Apollo's doesn't replace it, though what it spent is still recorded.
    _, typed = await waiting_person(db_session, domain="typed.com")
    await providers.apollo_fill(db_session, typed, {"phone"}, NOW, source=PhonelessApollo("ap-typed"))
    await db_session.execute(ProspectRecord.__table__.update().where(ProspectRecord.id == typed).values(phone="+15125550000", enrichment_data={"field_provenance": {"phone": {"source": "manual", "at": NOW.isoformat()}}}))
    await db_session.commit()
    await v1_api.post(url(), json={"people": [{"id": "ap-typed", "phone_numbers": [{"sanitized_number": "+15125550111", "type_cd": "mobile"}]}]})
    row = await db_session.get(ProspectRecord, typed)
    await db_session.refresh(row)
    assert row.phone == "+15125550000"


async def test_a_number_that_never_comes_expires_and_one_that_comes_late_is_still_taken(db_session, v1_api):
    _, contact = await waiting_person(db_session)
    await providers.apollo_fill(db_session, contact, {"phone"}, NOW, source=PhonelessApollo())
    await db_session.commit()
    assert await phone_reveals.expire_stale(db_session, NOW + timedelta(hours=1)) == 0
    assert await phone_reveals.expire_stale(db_session, NOW + timedelta(hours=3)) == 1
    await db_session.commit()
    assert await spend(db_session) == [("phone", "none", 0)]
    assert await phone_reveals.expire_stale(db_session, NOW + timedelta(hours=4)) == 0

    late = await v1_api.post(url(), json=numbers(("+15125550111", "mobile")))
    assert late.json()["handled"] == 1
    row = await db_session.get(ProspectRecord, contact)
    await db_session.refresh(row)
    assert row.phone == "+15125550111" and sorted(await spend(db_session)) == [("phone", "found", 5), ("phone", "none", 0)]


async def test_a_click_stays_looking_until_the_number_comes_and_then_it_is_done(db_session, v1_api):
    from gtm.modules.prospecting.phones import lookups

    _, contact = await waiting_person(db_session)
    run_id = uuid.uuid4()
    db_session.add(EnrichmentRun(id=run_id, prospect_id=contact, status="queued", source="apollo", fields_updated=[], created_at=datetime.now()))
    await db_session.commit()

    class Sessions:
        def __call__(self_inner):
            class Context:
                async def __aenter__(self_c) -> Any:
                    return db_session

                async def __aexit__(self_c, *exc: Any) -> None:
                    return None

            return Context()

    await people.run_prospect_enrichment(Sessions(), run_id, PhonelessApollo())
    run = await db_session.get(EnrichmentRun, run_id)
    await db_session.refresh(run)
    assert run.status == "running" and run.finished_at is None
    assert [item.state for item in await lookups(db_session, [contact])] == ["looking"]

    await v1_api.post(url(), json=numbers(("+15125550111", "mobile")))
    await db_session.refresh(run)
    assert run.status == "succeeded" and "phone" in run.fields_updated and run.finished_at is not None
    assert await lookups(db_session, [contact]) == []


async def test_a_click_that_asked_the_contact_fixer_stays_looking_until_its_run_ends_and_apollo_has_filled_the_rest(db_session, v1_api, monkeypatch):
    from gtm.modules.prospecting.phones import lookups

    company = await make_account(db_session, name="Acme", domain="acme.com")
    fix = await db_session.get(StudioJobSlotRecord, "prospecting.fix")
    fix.studio_id, fix.enabled, fix.webhook_sealed = "wf-fix", True, "https://external.beacon.li/api/v1/webhook/wf-fix/runWorkflow?apiKey=test"
    contact = await make_prospect(db_session, company, email="a@acme.example", linkedin_url="https://www.linkedin.com/in/a", phone=None, prospect_status="ready", do_not_contact=False, title="VP of Implementation")
    run_id = uuid.uuid4()
    db_session.add(EnrichmentRun(id=run_id, prospect_id=contact, status="queued", source="apollo", fields_updated=[], created_at=datetime.now()))
    await db_session.commit()

    class Sessions:
        def __call__(self_inner):
            class Context:
                async def __aenter__(self_c) -> Any:
                    return db_session

                async def __aexit__(self_c, *exc: Any) -> None:
                    return None

            return Context()

    await people.run_prospect_enrichment(Sessions(), run_id, PhonelessApollo())
    run = await db_session.get(EnrichmentRun, run_id)
    await db_session.refresh(run)
    fixer = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))).one()
    assert run.status == "running" and fixer.request["enrichment_run"] == str(run_id) and [i.state for i in await lookups(db_session, [contact])] == ["looking"]

    # MoltSets found nothing, so Apollo is asked for the phone: the click keeps waiting for the number.
    fixer.status, fixer.ended_at = "succeeded", NOW
    await hooks.after_run(db_session, fixer, NOW)
    monkeypatch.setattr(providers, "ApolloPeople", lambda api_key: PhonelessApollo())
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")
    assert await hooks.process_pending(db_session, NOW) == 1
    await db_session.refresh(run)
    assert run.status == "running"
    await v1_api.post(url(), json=numbers(("+15125550111", "mobile")))
    await db_session.refresh(run)
    assert run.status == "succeeded"
