"""Prospecting: finding companies, adding them as accounts, and enriching accounts."""
from __future__ import annotations

from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy import text

from gtm.integrations.apollo import ApolloClient, ApolloError
from gtm.modules.prospecting import service
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospecting.sources import CompanyFacts, DemoSource, get_source
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from tests.gtm.factories import bearer, make_account, make_user, token_for


async def test_search_marks_companies_already_in_the_crm(api, db_session):
    admin = await make_user(db_session, role="admin")
    first_page, _ = await DemoSource().search(service.CompanyCriteria(keywords=("payroll",)))
    existing = await make_account(db_session, name="Existing", domain=first_page[0].domain)

    response = await api.post(
        "/api/v2/prospecting/companies/search", json={"keywords": ["payroll"]}, headers=bearer(token_for(admin, "admin"))
    )

    body = response.json()
    assert response.status_code == 200
    assert body["source"] == {"name": "demo", "is_demo": True}
    assert body["items"][0]["account_id"] == str(existing)
    assert all(item["account_id"] is None for item in body["items"][1:])


async def test_finding_and_adding_companies_is_for_admins(api, db_session):
    rep = await make_user(db_session, role="ae")

    response = await api.post("/api/v2/prospecting/companies/search", json={}, headers=bearer(token_for(rep)))

    assert response.status_code == 403


async def test_adding_companies_creates_accounts_once_and_enriches_them(api, db_session):
    admin = await make_user(db_session, role="admin")
    await make_account(db_session, name="Taken", domain="taken.example")
    payload = {
        "companies": [
            {"name": "Fresh Co", "domain": "https://www.Fresh.example/about"},
            {"name": "Fresh Co again", "domain": "fresh.example"},
            {"name": "Taken", "domain": "taken.example"},
        ]
    }

    response = await api.post("/api/v2/prospecting/companies", json=payload, headers=bearer(token_for(admin, "admin")))

    body = response.json()
    assert response.status_code == 201
    assert body["created"] == 1 and body["skipped_existing"] == 2
    account = (await db_session.execute(
        text("SELECT name, domain, sourcing_batch_id, industry, icp_tier FROM companies WHERE id = :id"),
        {"id": body["account_ids"][0]},
    )).one()  # fmt: skip
    assert (account.name, account.domain) == ("Fresh Co", "fresh.example")
    assert account.sourcing_batch_id is not None
    # The demo enrichment ran after the response and scored the account.
    assert account.industry and account.icp_tier
    run = (await api.get(f"/api/v2/prospecting/enrichment-runs/{body['enrichment_run_ids'][0]}", headers=bearer(token_for(admin, "admin")))).json()
    assert run["status"] == "succeeded" and "industry" in run["fields_updated"]


class FixedSource:
    name = "apollo"
    is_demo = False

    def __init__(self, facts: CompanyFacts | None):
        self.facts = facts

    async def search(self, criteria):
        return [], 0

    async def enrich(self, domain):
        return self.facts


async def _run(db_session, run_id, source):
    @asynccontextmanager
    async def same():
        yield db_session

    await service.run_enrichment(same, run_id, source)


async def test_enrichment_fills_blanks_and_never_overwrites_manual_or_imported_values(api, db_session):
    admin = await make_user(db_session, role="admin")
    token = token_for(admin, "admin")
    account = await make_account(db_session, headquarters="Pune, India", employee_count=None)
    await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "industry": "Payroll software"}, headers=bearer(token))
    source = FixedSource(CompanyFacts(industry="Software", employee_count=320, headquarters="Austin, United States", technologies=("Workday",)))
    actor = (await api.get("/api/v2/me", headers=bearer(token))).json()

    run = await service.queue_enrichment(db_session, Actor(user_id=admin, email=actor["email"], name=actor["name"], role="admin"), account, source)
    await _run(db_session, run.id, source)

    body = (await api.get(f"/api/v2/accounts/{account}", headers=bearer(token))).json()
    assert body["industry"] == "Payroll software"  # manual edit wins
    assert body["headquarters"] == "Pune, India"  # imported value kept
    assert body["employee_count"] == 320 and body["tech_stack"] == ["Workday"]  # blanks filled
    assert body["provenance"]["employee_count"]["source"] == "apollo" and body["provenance"]["employee_count"]["at"]
    assert body["icp_score"] is not None and body["enriched_at"] is not None

    history = (await api.get(f"/api/v2/accounts/{account}/history", headers=bearer(token))).json()
    enriched = next(entry for entry in history if "employee_count" in entry["changes"])
    assert "enriched_at" not in enriched["changes"]  # the enrichment card shows when, not history


async def test_a_failed_enrichment_is_recorded_on_the_run(api, db_session):
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session)

    class Broken(FixedSource):
        async def enrich(self, domain):
            raise RuntimeError("provider timed out")

    run = await service.queue_enrichment(db_session, Actor(user_id=admin, email="a@b.c", name="A", role="admin"), account, Broken(None))
    await _run(db_session, run.id, Broken(None))

    body = (await api.get(f"/api/v2/prospecting/enrichment-runs/{run.id}", headers=bearer(token_for(admin, "admin")))).json()
    assert body["status"] == "failed" and "timed out" in body["error"]


def test_production_without_an_apollo_key_refuses_prospecting(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused/unused")
    monkeypatch.delenv("APOLLO_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(Exception, match="Apollo API key"):
            get_source()
    finally:
        get_settings.cache_clear()


async def test_apollo_client_sends_search_filters_as_query_parameters():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-api-key"]
        return httpx.Response(200, json={"organizations": [], "pagination": {"total_entries": 0}})

    async with ApolloClient("k-123", transport=httpx.MockTransport(handler)) as client:
        await client.search_organizations(keywords=("payroll",), locations=("Germany",), employee_ranges=("51,200",))

    assert seen["key"] == "k-123"
    assert "mixed_companies/search" in seen["url"]
    assert "q_organization_keyword_tags%5B%5D=payroll" in seen["url"]
    assert "organization_num_employees_ranges%5B%5D=51%2C200" in seen["url"]


async def test_apollo_errors_become_readable_messages():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    async with ApolloClient("k", transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ApolloError, match="rate limit"):
            await client.enrich_organization("acme.com")


async def test_bulk_enrichment_queues_only_accounts_you_can_edit_once(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    mine = await make_account(db_session, name="Mine", sdr_id=sdr)
    theirs = await make_account(db_session, name="Theirs")
    token = token_for(sdr, "sdr")

    first = await api.post(
        "/api/v2/prospecting/enrichment-runs", json={"account_ids": [str(mine), str(theirs), str(mine)]}, headers=bearer(token)
    )

    assert first.status_code == 202
    assert first.json()["queued"] == 1 and first.json()["skipped"] == 1  # duplicates count once
    # The demo source ran in the background: the account is enriched and leaves the "not enriched" view.
    unenriched = (await api.get("/api/v2/accounts?enriched=false&origin=all&limit=200", headers=bearer(token))).json()
    assert str(mine) not in {item["id"] for item in unenriched["items"]}
    assert str(theirs) in {item["id"] for item in unenriched["items"]}


async def test_enriching_an_account_again_while_it_runs_spends_no_second_credit(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, sdr_id=sdr)
    under_way = EnrichmentRun(account_id=account, status="queued", source="demo", fields_updated=[])
    db_session.add(under_way)
    await db_session.flush()

    again = await api.post(f"/api/v2/prospecting/accounts/{account}/enrichment-runs", headers=bearer(token_for(sdr, "sdr")))

    assert again.status_code == 202 and again.json()["id"] == str(under_way.id)
    runs = await db_session.scalar(text("SELECT count(*) FROM enrichment_runs WHERE account_id = :a"), {"a": account})
    assert runs == 1


async def test_bulk_enrichment_skips_accounts_already_enriching(api, db_session):
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session)
    actor = Actor(user_id=admin, email="admin@beacon.li", name="Admin", role="admin")
    await service.queue_enrichment(db_session, actor, account, DemoSource())

    response = await api.post(
        "/api/v2/prospecting/enrichment-runs", json={"account_ids": [str(account)]}, headers=bearer(token_for(admin, "admin"))
    )

    assert response.json() == {"queued": 0, "skipped": 1, "run_ids": []}
