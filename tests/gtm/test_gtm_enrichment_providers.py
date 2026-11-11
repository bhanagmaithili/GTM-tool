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
        self.facts = facts if facts is not None else PersonFacts(email="found@acme.com", email_verified=True, linkedin_url="https://www.linkedin.com/in/found", phone="+1 512 555 0100", title="VP Delivery", provider_id="ap-1")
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


async def fill_on(session, **more: Any) -> None:
    await providers.save_settings(session, providers.DEFAULT_ORDER, 10, 1000, more.pop("alert_emails", []), None, NOW, apollo_fill_on=True, **more)


async def stamp(session, run: StudioRunRecord, *ids: uuid.UUID) -> None:
    """The people a run reported on carry its id."""
    await session.commit()
    await session.execute(ProspectRecord.__table__.update().where(ProspectRecord.id.in_(list(ids))).values(prospect_run_id=run.id))
    await session.commit()


async def calls(session) -> list[ProviderCallRecord]:
    return list((await session.scalars(select(ProviderCallRecord).order_by(ProviderCallRecord.at, ProviderCallRecord.field))).all())


async def test_one_order_for_all_three_fields_with_numbers_an_admin_can_change(db_session):
    got = await providers.load_settings(db_session)
    assert got.order == {"phone": ["moltsets", "apollo"], "email": ["moltsets", "apollo"], "linkedin_url": ["moltsets", "apollo"]}
    assert (got.phone_token_floor, got.records_per_hour, got.alert_emails) == (10, 1000, [])
    saved = await providers.save_settings(db_session, {"phone": ["apollo"], "email": ["moltsets", "apollo"], "linkedin_url": ["moltsets", "apollo"]}, 25, 500, ["Rakesh@Beacon.li", " "], None, NOW)
    assert saved.order["phone"] == ["apollo"] and (saved.phone_token_floor, saved.records_per_hour, saved.alert_emails) == (25, 500, ["rakesh@beacon.li"])
    for bad in ({"phone": ["fullenrich"]}, {"phone": []}, {"phone": ["apollo", "apollo"]}):
        with pytest.raises(Unprocessable):
            await providers.save_settings(db_session, {"email": ["apollo"], "linkedin_url": ["apollo"], **bad}, 10, 1000, [], None, NOW)
    with pytest.raises(Unprocessable):
        await providers.save_settings(db_session, saved.order, -1, 1000, [], None, NOW)


async def report(session, *, tokens: int | None = None, records: int = 0, ended: datetime = NOW) -> None:
    usage: dict[str, Any] = {"moltsets_records": records}
    if tokens is not None:
        usage["moltsets_tokens_left"] = tokens
    session.add(StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", workflow_id="wf", status="succeeded", section="sales", is_test=False, queued_at=ended, started_at=ended, ended_at=ended, counts={}, skipped=[], usage=usage))
    await session.commit()


async def test_studio_is_asked_for_a_field_only_while_moltsets_can_serve_it(db_session):
    assert await providers.availability(db_session, NOW) == {"phone": True, "email": True, "linkedin_url": True}
    await report(db_session, tokens=11, records=999)
    assert await providers.availability(db_session, NOW) == {"phone": True, "email": True, "linkedin_url": True}
    await report(db_session, tokens=10, records=1, ended=NOW + timedelta(minutes=1))
    assert await providers.availability(db_session, NOW + timedelta(minutes=2)) == {"phone": False, "email": False, "linkedin_url": False}
    # An hour on the records have aged out; the tokens are still at the floor.
    assert await providers.availability(db_session, NOW + timedelta(hours=1, minutes=2)) == {"phone": False, "email": True, "linkedin_url": True}
    # Raising or lowering the floor is the admin's.
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 5, 1000, [], None, NOW)
    assert (await providers.availability(db_session, NOW + timedelta(hours=1, minutes=2)))["phone"] is True


async def test_a_phone_token_count_older_than_a_day_is_unknown_and_phone_is_served(db_session):
    await report(db_session, tokens=0, ended=NOW - timedelta(days=5))
    shown = await providers.phone_tokens(db_session, NOW)
    assert (shown.value, shown.last, shown.stale, shown.source) == (None, 0, True, "studio")
    assert (await providers.availability(db_session, NOW))["phone"] is True
    # A fresh report of none left does switch phone off.
    await report(db_session, tokens=0, ended=NOW - timedelta(minutes=30))
    assert (await providers.availability(db_session, NOW))["phone"] is False
    # And the trust window is the admin's.
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, tokens_stale_hours=1)
    assert (await providers.phone_tokens(db_session, NOW)).value == 0
    assert (await providers.phone_tokens(db_session, NOW + timedelta(hours=2))).value is None


async def test_a_count_an_admin_types_stands_until_studio_reports_a_newer_one(db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    await report(db_session, tokens=0, ended=NOW - timedelta(hours=3))
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], admin, NOW, tokens_now=364)
    typed = await providers.phone_tokens(db_session, NOW + timedelta(minutes=5))
    assert (typed.value, typed.source, typed.by_id, typed.at) == (364, "admin", admin, NOW)
    assert (await providers.availability(db_session, NOW + timedelta(minutes=5)))["phone"] is True
    # Saving the same number again doesn't make it look newer; a different one does.
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], admin, NOW + timedelta(hours=1), tokens_now=364)
    assert (await providers.phone_tokens(db_session, NOW + timedelta(hours=1))).at == NOW
    # A newer Studio report takes over.
    await report(db_session, tokens=2, ended=NOW + timedelta(hours=2))
    later = await providers.phone_tokens(db_session, NOW + timedelta(hours=3))
    assert (later.value, later.source) == (2, "studio")
    assert (await providers.availability(db_session, NOW + timedelta(hours=3)))["phone"] is False


async def test_a_limit_error_on_a_run_keeps_studio_from_being_asked_for_that_field_for_a_while(db_session):
    assert await providers.note_moltsets_error(db_session, "Some other failure", NOW) == []
    assert await providers.note_moltsets_error(db_session, "MoltSets: out of phone tokens", NOW) == ["phone"]
    assert (await providers.availability(db_session, NOW + timedelta(hours=1)))["phone"] is False
    assert (await providers.availability(db_session, NOW + timedelta(hours=7)))["phone"] is True
    assert await providers.note_moltsets_error(db_session, "429 rate limit reached", NOW) == ["email", "linkedin_url"]
    assert (await providers.availability(db_session, NOW + timedelta(minutes=30)))["email"] is False
    assert (await providers.availability(db_session, NOW + timedelta(hours=2)))["email"] is True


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
    assert sorted(changed) == ["email", "linkedin_url"] and row.email == "found@acme.com" and not row.phone and row.title != "VP Delivery"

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
    await fill_on(db_session, alert_emails=["rakesh@beacon.li"])
    company = await make_account(db_session, name="Acme", domain="acme.com")
    people_ids = [await person(db_session, company) for _ in range(3)]
    done = await make_prospect(db_session, company, email="has@acme.example", linkedin_url="https://www.linkedin.com/in/has", prospect_status="ready", do_not_contact=False)
    run = finished_run(request={"mode": "new", "company_id": str(company)}, error="MoltSets is out of tokens")
    again = finished_run(request={"mode": "new", "company_id": str(company)}, error="MoltSets is out of tokens")
    db_session.add_all([run, again])
    await db_session.commit()
    again.counts = {"asked_contacts": [str(p) for p in people_ids]}
    await stamp(db_session, run, *people_ids, done)

    await hooks.after_run(db_session, run, NOW)
    state = run.counts[hooks.KEY]
    assert state["state"] == "pending" and sorted(state["people"]) == sorted(str(p) for p in people_ids) and str(done) not in state["people"]
    await hooks.after_run(db_session, run, NOW)  # once per run
    sent = list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem", NotificationSendRecord.status != "deduped"))).all())
    # One email each, to the reviewer and to the person Settings names (whatever the rule's exclude list says).
    assert sorted(row.recipients[0] for row in sent) == ["annie@beacon.li", "rakesh@beacon.li"] and all("Apollo is filling" in row.body and "3 people" in row.body for row in sent)
    assert (await providers.availability(db_session, NOW))["phone"] is False  # "out of tokens": Studio isn't asked for phones for a while
    await hooks.after_run(db_session, again, NOW + timedelta(hours=1))  # the same job, the same day: the rule's dedupe key says nothing more
    assert len(list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem", NotificationSendRecord.status != "deduped"))).all())) == 2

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


async def test_apollo_fills_a_phone_for_director_and_above_or_for_the_person_a_rep_clicked(db_session):
    await fill_on(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    director = await make_prospect(db_session, company, title="VP of Implementation", email="v@acme.example", linkedin_url="https://www.linkedin.com/in/v", phone=None, prospect_status="ready", do_not_contact=False)
    junior = await make_prospect(db_session, company, title="Analyst", email="j@acme.example", linkedin_url="https://www.linkedin.com/in/j", phone=None, prospect_status="ready", do_not_contact=False)
    group = finished_run(status="succeeded", request={"mode": "reverify", "company_id": str(company)})
    clicked = finished_run("prospecting.fix", status="succeeded", request={"mode": "fix_contact", "company_id": str(company), "contact_id": str(junior), "origin": "click"})
    quiet = finished_run("prospecting.fix", status="succeeded", request={"mode": "fix_contact", "company_id": str(company), "contact_id": str(junior)})
    db_session.add_all([group, clicked, quiet])
    await stamp(db_session, group, director, junior)
    for run in (group, clicked, quiet):
        await hooks.after_run(db_session, run, NOW)
    assert group.counts[hooks.KEY]["people"] == {str(director): ["phone"]}
    assert clicked.counts[hooks.KEY]["people"] == {str(junior): ["phone"]}
    assert quiet.counts[hooks.KEY]["state"] == "none_needed"


async def test_when_moltsets_cant_serve_a_field_the_run_says_so_and_the_people_are_told_once(db_session):
    await fill_on(db_session)
    settings = await notification_settings.load(db_session)
    settings.sales_reviewers = ["annie@beacon.li"]
    company = await make_account(db_session, name="Acme", domain="acme.com")
    blank = await person(db_session, company)
    run = finished_run(status="succeeded", request={"mode": "new", "company_id": str(company)})
    run.counts = {"moltsets_unavailable": ["phone"]}
    db_session.add(run)
    await stamp(db_session, run, blank)
    await hooks.after_run(db_session, run, NOW)
    sent = list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem", NotificationSendRecord.status != "deduped"))).all())
    assert len(sent) == 1 and sent[0].recipients == ["annie@beacon.li"] and "can't serve phone" in sent[0].body


async def test_a_run_that_left_nothing_blank_a_test_run_and_an_email_check_need_no_fallback(db_session):
    await fill_on(db_session)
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


async def test_the_payload_carries_a_phone_while_moltsets_can_serve_it_and_drops_it_at_the_floor(db_session):
    from gtm.modules.prospect_runs import batches

    company = await make_account(db_session, name="Acme", domain="acme.com")
    director = await make_prospect(db_session, company, title="VP of Implementation", email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    junior = await make_prospect(db_session, company, title="Analyst", email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    run = batches.queue(db_session, slot, [(company, batches.ENRICH)], NOW, job="test")
    await db_session.commit()

    def missing_of(sent: dict[str, Any]) -> dict[str, set[str]]:
        return {item["contact_id"]: set(item["missing"]) for account in sent["accounts"] for item in account["contacts"]}

    sent = await batches.build(db_session, run, NOW)
    assert missing_of(sent) == {str(director): {"email", "phone", "linkedin_url"}, str(junior): {"email", "linkedin_url"}}
    assert sent["accounts"][0]["skip_phone_lookup"] is False and run.counts["moltsets_unavailable"] == []

    await report(db_session, tokens=10)
    run.request = {**run.request}
    again = await batches.build(db_session, run, NOW)
    assert missing_of(again) == {str(director): {"email", "linkedin_url"}, str(junior): {"email", "linkedin_url"}}
    assert again["accounts"][0]["skip_phone_lookup"] is True and run.counts["moltsets_unavailable"] == ["phone"]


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


async def test_a_rep_click_asks_moltsets_first_for_everything_it_can_serve_and_a_bulk_one_never_for_a_phone(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    fix = await db_session.get(StudioJobSlotRecord, "prospecting.fix")
    fix.studio_id, fix.enabled, fix.webhook_sealed = "wf-fix", True, "https://external.beacon.li/api/v1/webhook/wf-fix/runWorkflow?apiKey=test"
    clicked, first, second = await person(db_session, company), await person(db_session, company), await person(db_session, company)
    source = FakeApollo()
    await db_session.commit()

    await people.run_prospect_enrichment(Sessions(db_session), await seed_run(db_session, clicked), source)
    await db_session.commit()
    fixer = list((await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))).all())
    assert [(run.request["contact_id"], run.request["origin"]) for run in fixer] == [(str(clicked), "click")]
    # Everything was asked of MoltSets, so Apollo has nothing to fill yet: it fills what the run leaves blank, when the run ends.
    row = await db_session.get(ProspectRecord, clicked)
    await db_session.refresh(row)
    assert not row.phone and not row.email and not [c for c in await calls(db_session) if c.contact_id == clicked]

    # Two people at once are a bulk selection: MoltSets is asked, and no phone is looked for.
    runs = [await seed_run(db_session, first), await seed_run(db_session, second)]
    for run_id in runs:
        await people.run_prospect_enrichment(Sessions(db_session), run_id, source, bulk=True)
    assert not [c for c in await calls(db_session) if c.field == "phone"]


async def test_with_phone_tokens_at_the_floor_a_click_asks_apollo_for_the_phone_straight_away(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    fix = await db_session.get(StudioJobSlotRecord, "prospecting.fix")
    fix.studio_id, fix.enabled, fix.webhook_sealed = "wf-fix", True, "https://external.beacon.li/api/v1/webhook/wf-fix/runWorkflow?apiKey=test"
    clicked = await make_prospect(db_session, company, email="has@acme.example", linkedin_url="https://www.linkedin.com/in/has", phone=None, prospect_status="ready", do_not_contact=False)
    source = FakeApollo()
    await db_session.commit()
    await report(db_session, tokens=3, ended=datetime.utcnow())  # the code under test reads the real clock, so a fixed date goes stale (it did at 18:00 UTC on 11 Nov 2026)

    await people.run_prospect_enrichment(Sessions(db_session), await seed_run(db_session, clicked), source)
    await db_session.commit()
    row = await db_session.get(ProspectRecord, clicked)
    await db_session.refresh(row)
    assert row.phone == "+15125550100"
    assert [(c.field, c.reason) for c in await calls(db_session) if c.contact_id == clicked] == [("phone", "MoltSets can't serve phone right now")]
    assert not list((await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))).all())


async def test_with_the_contact_fixer_off_a_click_goes_straight_to_apollo_and_says_why(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    clicked = await person(db_session, company)
    source = FakeApollo()
    await db_session.commit()

    await people.run_prospect_enrichment(Sessions(db_session), await seed_run(db_session, clicked), source)
    row = await db_session.get(ProspectRecord, clicked)
    await db_session.refresh(row)
    assert row.email == "found@acme.com" and row.phone == "+15125550100"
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


async def test_spend_and_the_settings_are_for_admins_and_the_spend_adds_up_per_provider(db_session):
    from gtm.modules.enrichment import api as enrichment_api
    from gtm.platform.auth import Actor
    from gtm.platform.errors import Forbidden

    admin = Actor(user_id=await make_user(db_session, role="admin", name="A"), email="a@beacon.li", name="A", role="admin")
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
        await enrichment_api.get_enrichment_settings(db_session, rep)
    shown = await enrichment_api.get_enrichment_settings(db_session, admin)
    assert shown.tokens_stale_hours == 24 and shown.phone_tokens_left is None and shown.phone_tokens_source is None
    assert shown.serving == {"phone": True, "email": True, "linkedin_url": True} and (shown.phone_token_floor, shown.records_per_hour) == (10, 1000)
    change = enrichment_api.EnrichmentSettingsChange(order=shown.order, phone_token_floor=20, records_per_hour=800, alert_emails=["john@beacon.li"])
    saved = await enrichment_api.put_enrichment_settings(change, db_session, admin)
    assert (saved.phone_token_floor, saved.records_per_hour, saved.alert_emails) == (20, 800, ["john@beacon.li"])
    typed = await enrichment_api.put_enrichment_settings(enrichment_api.EnrichmentSettingsChange(order=shown.order, phone_token_floor=20, records_per_hour=800, alert_emails=[], tokens_stale_hours=12, phone_tokens_now=364), db_session, admin)
    assert (typed.phone_tokens_left, typed.phone_tokens_source, typed.phone_tokens_set_by, typed.tokens_stale_hours) == (364, "admin", "A", 12)


async def test_with_the_fill_off_nothing_is_noted_the_waiting_backlog_is_dropped_and_a_click_still_gets_its_fill(db_session, monkeypatch):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    blank = await person(db_session, company)
    off = finished_run(status="succeeded", request={"mode": "new", "company_id": str(company)})
    waiting = finished_run(status="succeeded", request={"mode": "new", "company_id": str(company)})
    waiting.counts = {hooks.KEY: {"state": "pending", "people": {str(blank): ["email"]}, "done": 0, "found": 0, "after_failure": False}}
    clicked = finished_run("prospecting.fix", status="succeeded", request={"mode": "fix_contact", "company_id": str(company), "contact_id": str(blank), "origin": "click"})
    db_session.add_all([off, waiting, clicked])
    await stamp(db_session, off, blank)
    source = FakeApollo()
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: source)
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")

    assert (await providers.load_settings(db_session)).apollo_fill_on is False  # off until an admin turns it on
    await hooks.after_run(db_session, off, NOW)
    assert off.counts[hooks.KEY]["state"] == "off"
    assert await hooks.process_pending(db_session, NOW) == 0 and source.calls == []
    assert waiting.counts[hooks.KEY]["state"] == "cancelled"
    # A rep's own click is still filled.
    await hooks.after_run(db_session, clicked, NOW)
    assert clicked.counts[hooks.KEY]["state"] == "pending"
    # Turning it on later does not dig the dropped backlog up.
    await fill_on(db_session)
    await hooks.process_pending(db_session, NOW)
    assert [c for c in source.calls if True] and waiting.counts[hooks.KEY]["state"] == "cancelled"


async def test_the_fill_only_covers_the_people_the_run_was_about_and_the_fields_the_order_lets_apollo_fill(db_session):
    await providers.save_settings(db_session, {"phone": ["moltsets", "apollo"], "email": ["moltsets"], "linkedin_url": ["moltsets", "apollo"]}, 10, 1000, [], None, NOW, apollo_fill_on=True)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    touched, asked, elsewhere = await person(db_session, company), await person(db_session, company), await person(db_session, company)
    run = finished_run(status="succeeded", request={"mode": "new", "company_id": str(company)})
    run.counts = {"asked_contacts": [str(asked)]}
    db_session.add(run)
    await stamp(db_session, run, touched)
    await hooks.after_run(db_session, run, NOW)
    # The person nobody asked about isn't in it, and the order says Apollo doesn't fill email, so only LinkedIn.
    assert run.counts[hooks.KEY]["people"] == {str(touched): ["linkedin_url"], str(asked): ["linkedin_url"]}
    assert str(elsewhere) not in run.counts[hooks.KEY]["people"]


async def test_apollos_match_is_used_only_if_it_is_this_person(db_session):
    company = await make_account(db_session, name="Varian", domain="varian.com")
    contact = await make_prospect(db_session, company, first_name="Rachelle", last_name="Johnston", email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    await db_session.commit()

    other = FakeApollo(PersonFacts(first_name="Rachelle", last_name="Johnson", email="rachelle.johnson@siemens-healthineers.com", linkedin_url="https://www.linkedin.com/in/other", provider_id="ap-x"))
    assert await providers.apollo_fill(db_session, contact, {"email", "linkedin_url", "phone"}, NOW, source=other) == []
    await db_session.commit()
    row = await db_session.get(ProspectRecord, contact)
    await db_session.refresh(row)
    assert (row.email, row.linkedin_url, row.phone) == (None, None, None)
    assert sorted((c.field, c.outcome, c.credits) for c in await calls(db_session)) == [("email", "mismatch", 0), ("linkedin_url", "mismatch", 0), ("phone", "mismatch", 0)]
    assert len(other.calls) == 1 and other.calls[0]["phone_webhook_url"] is None  # no phone reveal was asked for the wrong person

    # The right person at a sister company: the identity is strong, so the email is written (flagged other-domain; see test_gtm_enrichment_identity).
    same = FakeApollo(PersonFacts(first_name="Rachelle", last_name="Johnston", email="rachelle@siemens-healthineers.com", linkedin_url="https://www.linkedin.com/in/rachelle", provider_id="ap-y"))
    assert sorted(await providers.apollo_fill(db_session, contact, {"email", "linkedin_url"}, NOW + timedelta(days=40), source=same)) == ["email", "linkedin_url"]


async def test_the_settings_view_shows_the_apollo_fill_as_saved_and_a_save_that_leaves_it_out_keeps_it(db_session):
    from gtm.modules.enrichment import api as enrichment_api
    from gtm.platform.auth import Actor

    admin = Actor(user_id=await make_user(db_session, role="admin"), email="a@beacon.li", name="A", role="admin")
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_fill_on=True)
    await providers.note_moltsets_error(db_session, "MoltSets: out of phone tokens", NOW)  # rewrites the same row's blocked map
    await db_session.commit()
    shown = await enrichment_api.get_enrichment_settings(db_session, admin)
    assert shown.apollo_fill_on is True
    change = enrichment_api.EnrichmentSettingsChange(order=shown.order, phone_token_floor=10, records_per_hour=1000, alert_emails=["john@beacon.li"])  # the fill left out
    saved = await enrichment_api.put_enrichment_settings(change, db_session, admin)
    assert saved.apollo_fill_on is True and saved.alert_emails == ["john@beacon.li"]
    off = await enrichment_api.put_enrichment_settings(enrichment_api.EnrichmentSettingsChange(order=shown.order, phone_token_floor=10, records_per_hour=1000, apollo_fill_on=False), db_session, admin)
    assert off.apollo_fill_on is False
