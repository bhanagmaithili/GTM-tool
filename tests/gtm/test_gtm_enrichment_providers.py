"""One provider order per contact field, Apollo filling what MoltSets left blank, and every re-enrich going through it (enrichment plan, 10 Nov)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from gtm.modules.enrichment import hooks, providers
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.prospecting import people
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospects.commands import PersonFacts
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import make_account, make_prospect, make_user

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 10, 18, 0)


class FakeApollo:
    name = "apollo"
    is_demo = False

    def __init__(self, facts: PersonFacts | None = None) -> None:
        self.facts = facts if facts is not None else PersonFacts(email="found@acme.example", email_verified=True, linkedin_url="https://www.linkedin.com/in/found", phone="+1 512 555 0100", title="VP Delivery", provider_id="ap-1")
        self.calls: list[dict[str, Any]] = []

    async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
        self.calls.append(kwargs)
        return self.facts


def finished_run(slot: str = "prospecting", *, status: str = "failed", request: dict[str, Any] | None = None, **columns: Any) -> StudioRunRecord:
    return StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot, workflow_id="wf", status=status, section="sales", queued_at=NOW - timedelta(minutes=10), started_at=NOW - timedelta(minutes=9), ended_at=NOW,
        counts={}, skipped=[], request=request or {}, **{"is_test": False, **columns},
    )  # fmt: skip


async def person(session, company, **columns: Any) -> uuid.UUID:
    return await make_prospect(session, company, email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False, **columns)


async def calls(session) -> list[ProviderCallRecord]:
    return list((await session.scalars(select(ProviderCallRecord).order_by(ProviderCallRecord.at, ProviderCallRecord.field))).all())


async def test_the_order_defaults_to_the_agreed_one_and_phone_stays_with_apollo(db_session):
    assert await providers.load_order(db_session) == {"phone": ["apollo"], "email": ["moltsets", "apollo"], "linkedin_url": ["moltsets", "apollo"]}
    saved = await providers.save_order(db_session, {"phone": ["apollo"], "email": ["apollo"], "linkedin_url": ["moltsets", "apollo"]}, None, NOW)
    assert (await providers.load_order(db_session))["email"] == ["apollo"] and saved["email"] == ["apollo"]
    for bad in ({"phone": ["moltsets", "apollo"], "email": ["apollo"], "linkedin_url": ["apollo"]}, {"phone": ["apollo"], "email": ["fullenrich"], "linkedin_url": ["apollo"]}, {"phone": ["apollo"], "email": [], "linkedin_url": ["apollo"]}):
        with pytest.raises(Unprocessable):
            await providers.save_order(db_session, bad, None, NOW)


async def test_apollo_fills_only_the_asked_fields_by_the_usual_rule_and_records_what_it_spent(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    blank = await person(db_session, company)
    edited = await make_prospect(db_session, company, email="typed@acme.example", linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    source = FakeApollo()
    await db_session.commit()

    changed = await providers.apollo_fill(db_session, blank, {"email", "linkedin_url"}, NOW, source=source)
    await db_session.commit()
    row = await db_session.get(ProspectRecord, blank)
    await db_session.refresh(row)
    assert sorted(changed) == ["email", "linkedin_url"] and row.email == "found@acme.example" and not row.phone and row.title != "VP Delivery"

    # A person's own address is never replaced by a provider's.
    await providers.apollo_fill(db_session, edited, {"email"}, NOW, source=source)
    await db_session.commit()
    mine = await db_session.get(ProspectRecord, edited)
    await db_session.refresh(mine)
    assert mine.email == "typed@acme.example"

    spent = [(c.provider, c.field, c.outcome, c.credits) for c in await calls(db_session) if c.contact_id == blank]
    assert spent == [("apollo", "email", "found", 1), ("apollo", "linkedin_url", "found", 0)]


async def test_a_person_apollo_already_looked_up_is_not_asked_again_inside_a_month(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    blank = await person(db_session, company)
    source = FakeApollo(PersonFacts(provider_id="ap-1"))
    await db_session.commit()

    await providers.apollo_fill(db_session, blank, {"email"}, NOW, source=source)
    await providers.apollo_fill(db_session, blank, {"email"}, NOW + timedelta(days=3), source=source)
    assert len(source.calls) == 1
    await providers.apollo_fill(db_session, blank, {"email"}, NOW + timedelta(days=31), source=source)
    assert len(source.calls) == 2 and [c.outcome for c in await calls(db_session)] == ["none", "none"]


async def test_a_failed_run_tells_admins_once_a_day_and_apollo_fills_the_people_a_few_a_minute(db_session, monkeypatch):
    settings = await notification_settings.load(db_session)
    settings.sales_reviewers = ["annie@beacon.li"]
    company = await make_account(db_session, name="Acme", domain="acme.com")
    people_ids = [await person(db_session, company) for _ in range(3)]
    done = await make_prospect(db_session, company, email="has@acme.example", linkedin_url="https://www.linkedin.com/in/has", prospect_status="ready", do_not_contact=False)
    run = finished_run(request={"mode": "new", "company_id": str(company)}, error="MoltSets is out of tokens")
    again = finished_run(request={"mode": "new", "company_id": str(company)}, error="MoltSets is out of tokens")
    db_session.add_all([run, again])
    await db_session.commit()

    await hooks.after_run(db_session, run, NOW)
    state = run.counts[hooks.KEY]
    assert state["state"] == "pending" and sorted(state["people"]) == sorted(str(p) for p in people_ids) and str(done) not in state["people"]
    await hooks.after_run(db_session, run, NOW)  # once per run
    sent = list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem", NotificationSendRecord.status != "deduped"))).all())
    assert len(sent) == 1 and "Apollo is filling" in sent[0].body and "3 people" in sent[0].body
    await hooks.after_run(db_session, again, NOW + timedelta(hours=1))  # the same job, the same day: the rule's dedupe key says nothing more
    assert len(list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem", NotificationSendRecord.status != "deduped"))).all())) == 1

    again.counts = {hooks.KEY: {**again.counts[hooks.KEY], "state": "done"}}  # only the first run's people are followed below
    source = FakeApollo()
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: source)
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")
    monkeypatch.setattr(hooks, "PER_TICK", 2)
    assert await hooks.process_pending(db_session, NOW) == 2
    await db_session.refresh(run)
    assert run.counts[hooks.KEY]["state"] == "pending" and run.counts[hooks.KEY]["done"] == 2
    assert await hooks.process_pending(db_session, NOW) == 1
    await db_session.refresh(run)
    assert run.counts[hooks.KEY]["state"] == "done" and len(source.calls) == 3
    assert await hooks.process_pending(db_session, NOW) == 0


async def test_a_run_that_left_nothing_blank_a_test_run_and_an_email_check_need_no_fallback(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await make_prospect(db_session, company, email="has@acme.example", linkedin_url="https://www.linkedin.com/in/has", prospect_status="ready", do_not_contact=False)
    await person(db_session, company)
    full = finished_run(status="succeeded", request={"mode": "new", "company_id": str(uuid.uuid4())})
    test = finished_run(request={"mode": "new", "company_id": str(company)}, is_test=True)
    check = finished_run(request={"mode": "verify_email", "company_id": str(company)})
    db_session.add_all([full, test, check])
    await db_session.commit()
    for run in (full, test, check):
        await hooks.after_run(db_session, run, NOW)
    assert hooks.KEY in full.counts and full.counts[hooks.KEY]["state"] == "none_needed"
    assert hooks.KEY not in test.counts and hooks.KEY not in check.counts


async def test_the_payload_to_studio_never_asks_for_a_phone(db_session):
    from gtm.modules.prospect_runs import batches

    company = await make_account(db_session, name="Acme", domain="acme.com")
    director = await make_prospect(db_session, company, title="VP of Implementation", email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    run = batches.queue(db_session, slot, [(company, batches.ENRICH)], NOW, job="test")
    await db_session.commit()
    sent = await batches.build(db_session, run, NOW)
    contact = next(item for account in sent["accounts"] for item in account["contacts"] if item["contact_id"] == str(director))
    assert "phone" not in contact["missing"] and set(contact["missing"]) == {"email", "linkedin_url"}
    assert sent["accounts"][0]["skip_phone_lookup"] is True


async def seed_run(session, prospect: uuid.UUID) -> uuid.UUID:
    run = EnrichmentRun(id=uuid.uuid4(), prospect_id=prospect, status="queued", source="apollo", fields_updated=[], created_at=datetime.now())
    session.add(run)
    await session.commit()
    return run.id


class Sessions:
    def __init__(self, session) -> None:
        self.session = session

    def __call__(self):
        outer = self

        class Context:
            async def __aenter__(self_inner) -> Any:
                return outer.session

            async def __aexit__(self_inner, *exc: Any) -> None:
                return None

        return Context()


async def test_a_rep_click_asks_moltsets_first_for_the_email_and_apollo_for_the_phone_and_a_bulk_one_never_for_a_phone(db_session, monkeypatch):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    fix = await db_session.get(StudioJobSlotRecord, "prospecting.fix")
    fix.studio_id, fix.enabled, fix.webhook_sealed = "wf-fix", True, "https://external.beacon.li/api/v1/webhook/wf-fix/runWorkflow?apiKey=test"
    clicked, bulk = await person(db_session, company), await person(db_session, company)
    source = FakeApollo()
    await db_session.commit()

    await people.run_prospect_enrichment(Sessions(db_session), await seed_run(db_session, clicked), source)
    await db_session.commit()
    fixer = list((await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))).all())
    assert [run.request["contact_id"] for run in fixer] == [str(clicked)]
    # The click asked Apollo for the phone (and a refresh), not for the email it had just asked MoltSets for.
    row = await db_session.get(ProspectRecord, clicked)
    await db_session.refresh(row)
    assert row.phone and not row.email
    assert {(c.field) for c in await calls(db_session) if c.contact_id == clicked} == {"phone"}

    await people.run_prospect_enrichment(Sessions(db_session), await seed_run(db_session, bulk), source, bulk=True)
    assert not [c for c in await calls(db_session) if c.contact_id == bulk and c.field == "phone"]


async def test_with_the_contact_fixer_off_a_click_goes_straight_to_apollo_and_says_why(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    clicked = await person(db_session, company)
    source = FakeApollo()
    await db_session.commit()

    await people.run_prospect_enrichment(Sessions(db_session), await seed_run(db_session, clicked), source)
    row = await db_session.get(ProspectRecord, clicked)
    await db_session.refresh(row)
    assert row.email == "found@acme.example" and row.phone == "+15125550100"
    reasons = {c.field: c.reason for c in await calls(db_session)}
    assert "isn't available" in (reasons["email"] or "")


async def test_the_old_contact_re_enrich_task_goes_through_the_shared_path(monkeypatch):
    from app.tasks import enrichment as legacy

    seen: list[uuid.UUID] = []

    async def shared(sessions: Any, prospect_id: uuid.UUID, source: Any) -> None:
        seen.append(prospect_id)

    monkeypatch.setattr(people, "reenrich_in_background", shared)
    one = uuid.uuid4()
    await legacy._async_re_enrich_contact(one)
    assert seen == [one]
    assert not hasattr(__import__("app.services.account_sourcing", fromlist=["x"]), "re_enrich_contact_service")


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


async def test_spend_and_the_order_are_for_admins_and_the_spend_adds_up_per_provider(db_session):
    from gtm.modules.enrichment import api as enrichment_api
    from gtm.platform.auth import Actor
    from gtm.platform.errors import Forbidden

    admin = Actor(user_id=await make_user(db_session, role="admin"), email="a@beacon.li", name="A", role="admin")
    rep = Actor(user_id=await make_user(db_session, role="ae"), email="r@beacon.li", name="R", role="ae")
    contact = uuid.uuid4()
    for field, outcome, credits in (("email", "found", 1), ("phone", "found", 5), ("email", "none", 0), ("linkedin_url", "error", 0)):
        providers.record(db_session, "apollo", field, contact, outcome, datetime.utcnow(), credits=credits)
    await db_session.commit()

    spend = await enrichment_api.get_provider_spend(db_session, admin)
    assert spend.totals == {"apollo": 6} and sum(row.calls for row in spend.rows) == 4 and sum(row.errors for row in spend.rows) == 1
    with pytest.raises(Forbidden):
        await enrichment_api.get_provider_spend(db_session, rep)
    with pytest.raises(Forbidden):
        await enrichment_api.get_provider_order(db_session, rep)
    saved = await enrichment_api.put_provider_order(enrichment_api.ProviderOrder(phone=["apollo"], email=["apollo"], linkedin_url=["apollo"]), db_session, admin)
    assert saved.email == ["apollo"]
