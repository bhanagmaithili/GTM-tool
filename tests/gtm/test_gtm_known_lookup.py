"""Studio asks the CRM which companies it already knows (10 Nov): the same answers as the skip list and the gate, through the service token."""
from __future__ import annotations

import uuid
from datetime import date, datetime

import httpx
import pytest

from gtm.modules.context import known_lookup
from gtm.modules.sourcing import connection, known
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingOtherRecord, StudioRunRecord
from gtm.platform.auth import Actor
from tests.gtm.factories import make_account, make_deal, make_user

pytestmark = pytest.mark.asyncio
TODAY = date(2026, 10, 30)
NOW = datetime(2026, 10, 30, 17, 0)


@pytest.fixture(autouse=True)
def fresh_throttle():
    known_lookup.forget_calls()
    yield
    known_lookup.forget_calls()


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


async def token(session) -> dict[str, str]:
    admin = Actor(user_id=await make_user(session, role="admin"), email="a@beacon.li", name="A", role="admin")
    return {"X-Beacon-Service-Token": (await connection.generate_token(session, admin, NOW)).token}


async def ask(client, headers, *items: tuple[str, str], **extra):
    return await client.post("/api/v1/context/known-companies", json={"candidates": [{"domain": d, "name": n} for d, n in items], **extra}, headers=headers)


async def test_a_company_in_the_crm_is_known_and_one_that_isnt_is_not(db_session, v1_api):
    company = await make_account(db_session, name="Acme Inc", domain="acme.com")
    await make_deal(db_session, company, name="Acme - Beacon", stage="demo_done")
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="queued.io", company_name="Queued", status="pending_review", research={}, research_history=[], routing_notes=[], review_loop_state="none"))
    db_session.add(SourcingOtherRecord(domain="ruled.io", company_name="Ruled Out", reason="Too small", verdict="No"))
    await db_session.commit()
    headers = await token(db_session)

    response = await ask(v1_api, headers, ("https://www.acme.com/about", ""), ("", "ACME, Inc."), ("queued.io", ""), ("ruled.io", ""), ("", "Ruled Out"), ("fresh.ai", "Fresh"), ("", ""))
    assert response.status_code == 200
    first, by_name, queued, ruled, ruled_by_name, fresh, empty = response.json()["results"]
    assert (first["known"], first["match"], first["status"], first["company_id"] == str(company)) == (True, "domain", "demo_done", True)
    assert (by_name["known"], by_name["match"]) == (True, "name")
    assert (queued["known"], queued["reason"]) == (True, "Already in a sourcing queue")
    assert (ruled["known"], ruled["status"]) == (True, "other") and ruled_by_name["known"] is True
    assert (fresh["known"], fresh["returning"], fresh["match"]) == (False, False, None)
    assert empty["invalid"] is True and empty["known"] is False


async def test_a_company_whose_holds_have_expired_is_returning_not_known(db_session, v1_api):
    from sqlalchemy import update

    from gtm.modules.deals.models import DealRecord

    company = await make_account(db_session, name="Oldco", domain="oldco.com")
    deal = await make_deal(db_session, company, name="Oldco - Beacon", stage="not_a_fit")
    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(stage_entered_at=datetime(2025, 1, 1)))
    await db_session.commit()

    answer = (await ask(v1_api, await token(db_session), ("oldco.com", "Oldco"))).json()["results"][0]
    assert (answer["known"], answer["returning"], answer["status"], answer["company_id"]) == (False, True, "returning", str(company))


async def test_the_lookup_agrees_with_the_full_skip_list_on_every_company(db_session):
    one = await make_account(db_session, name="One", domain="one.com")
    await make_deal(db_session, one, name="One - Beacon", stage="closed_won")
    await make_account(db_session, name="Two Labs", domain="two.io")
    await make_deal(db_session, None, name="Nameless - Beacon", stage="demo_done")
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="three.com", company_name="Three", status="assigned", research={}, research_history=[], routing_notes=[], review_loop_state="none"))
    await db_session.commit()
    full = await known.build(db_session, TODAY)
    asked = [("one.com", "One"), ("two.io", "Two Labs"), ("", "Nameless"), ("three.com", "Three"), ("nobody.dev", "Nobody")]
    scoped = await known.build(db_session, TODAY, known.candidates_from(asked))
    for domain, name in asked:
        assert known.verdict_for(scoped, domain, name) == known.verdict_for(full, domain, name), (domain, name)
    # And what it reads is only what was asked about.
    assert set(scoped.entries) <= {"one.com", "two.io", "three.com"}


async def test_a_wrong_missing_or_revoked_token_gets_nothing(db_session, v1_api):
    assert (await ask(v1_api, {}, ("acme.com", ""))).status_code == 401
    assert (await ask(v1_api, {"X-Beacon-Service-Token": "nope"}, ("acme.com", ""))).status_code == 401
    headers = await token(db_session)
    assert (await ask(v1_api, headers, ("acme.com", ""))).status_code == 200
    admin = Actor(user_id=await make_user(db_session, role="admin"), email="b@beacon.li", name="B", role="admin")
    await connection.revoke_token(db_session, admin, NOW)
    assert (await ask(v1_api, headers, ("acme.com", ""))).status_code == 401


async def test_two_hundred_are_answered_and_two_hundred_and_one_or_none_are_refused(db_session, v1_api):
    headers = await token(db_session)
    assert (await ask(v1_api, headers, *[(f"c{index}.com", "") for index in range(200)])).status_code == 200
    assert (await ask(v1_api, headers, *[(f"c{index}.com", "") for index in range(201)])).status_code == 422
    assert (await ask(v1_api, headers)).status_code == 422


async def test_a_token_that_asks_too_often_is_told_to_wait_and_one_minute_later_may_ask_again(db_session, v1_api):
    headers = await token(db_session)
    for _ in range(known_lookup.CALLS_PER_MINUTE):
        assert (await ask(v1_api, headers, ("a.com", ""))).status_code == 200
    refused = await ask(v1_api, headers, ("a.com", ""))
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) >= 1
    # The route's own window: a minute on, calls are counted afresh.
    assert known_lookup.too_many("t", 0.0) is None
    for _ in range(known_lookup.CALLS_PER_MINUTE - 1):
        known_lookup.too_many("t", 1.0)
    assert known_lookup.too_many("t", 2.0) is not None
    assert known_lookup.too_many("t", 61.5) is None


async def test_naming_the_run_counts_the_lookup_on_it_and_a_finished_run_is_left_alone(db_session, v1_api):
    live = StudioRunRecord(id=uuid.uuid4(), job_slot="sourcing.research", workflow_id="wf", status="running", section="sales", motion="M1", is_test=False, target_qualified=1, max_researched=1, max_rounds=1, queued_at=NOW, counts={"known_domains_sent": 5}, skipped=[])
    done = StudioRunRecord(id=uuid.uuid4(), job_slot="sourcing.research", workflow_id="wf", status="succeeded", section="sales", motion="M1", is_test=False, target_qualified=1, max_researched=1, max_rounds=1, queued_at=NOW, counts={}, skipped=[])
    db_session.add_all([live, done])
    await make_account(db_session, name="Acme", domain="acme.com")
    await db_session.commit()
    headers = await token(db_session)

    await ask(v1_api, headers, ("acme.com", ""), ("new.io", ""), crm_run_id=str(live.id))
    await ask(v1_api, headers, ("acme.com", ""), crm_run_id=str(live.id))
    await ask(v1_api, headers, ("acme.com", ""), crm_run_id=str(done.id))
    await ask(v1_api, headers, ("acme.com", ""), crm_run_id="not-a-run")
    await db_session.refresh(live)
    await db_session.refresh(done)
    assert live.counts == {"known_domains_sent": 5, "lookup_calls": 2, "lookup_asked": 3, "lookup_known": 2}
    assert done.counts == {}
