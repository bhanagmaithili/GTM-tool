"""Company lookups are retired on the API; what stays is the old run code and the Apollo client people search still uses."""
from __future__ import annotations

from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy import text

from gtm.integrations.apollo import ApolloClient, ApolloError
from gtm.modules.prospecting import service
from gtm.modules.prospecting.sources import CompanyFacts, get_source
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from tests.gtm.factories import bearer, make_account, make_user, token_for


async def test_finding_and_enriching_companies_is_refused_and_spends_nothing(api, db_session, monkeypatch):
    """Sourcing 1 and Prospecting 1 do this now, so a tab left open can't start a lookup or spend a credit."""
    def no_provider():
        raise AssertionError("No route may reach a provider.")

    monkeypatch.setattr("gtm.modules.prospecting.sources.get_source", no_provider)
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Moved Co")
    token = bearer(token_for(admin, "admin"))

    for path, body in (
        ("companies/search", {"keywords": ["payroll"]}),
        ("companies", {"companies": [{"name": "Fresh Co", "domain": "fresh.example"}]}),
        (f"accounts/{account}/enrichment-runs", None),
        ("enrichment-runs", {"account_ids": [str(account)]}),
    ):
        response = await api.post(f"/api/v2/prospecting/{path}", json=body, headers=token)
        assert response.status_code == 410, path
        assert "agents" in response.json()["detail"]

    assert await db_session.scalar(text("SELECT count(*) FROM enrichment_runs WHERE account_id = :a"), {"a": account}) == 0
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'fresh.example'")) == 0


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
