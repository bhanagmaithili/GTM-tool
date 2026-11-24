"""Crustdata as a company source: the documented answer shape in, the CRM's account fields and the raw JSON out; a person's edit is never overwritten; credits are logged. MockTransport only."""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import crustdata_accounts, crustdata_fill, providers
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.prospecting.crustdata_company import FIELDS, CrustdataSource, facts_from_company, stage_text
from gtm.modules.prospecting.sources import ProviderUnavailable
from tests.gtm.factories import make_account

NOW = datetime(2026, 11, 24, 10, 0)
RETOOL = {
    "crustdata_company_id": 633593,
    "basic_info": {"name": "Retool", "primary_domain": "retool.com", "website": "https://retool.com/", "description": "Build internal software better with AI.", "year_founded": 2017, "employee_count_range": "201-500"},
    "headcount": {"total": 416, "growth_percent": {"mom": 0.0, "qoq": -3.48, "six_months": -7.76, "yoy": -10.54}},
    "funding": {"total_investment_usd": 141000000.0, "last_round_type": "series_c", "last_fundraise_date": "2022-07-27", "last_round_amount_usd": 45000000.0},
    "locations": {"country": "USA", "headquarters": "San Francisco, California, United States"},
    "taxonomy": {"professional_network_industry": "Software Development"},
    "revenue": {"estimated": {"lower_bound_usd": 20000000, "upper_bound_usd": 50000000}},
    "hiring": {"openings_count": 6, "openings_growth_percent": {"mom": -0.45, "qoq": 0.0, "yoy": -0.67}},
    "social_profiles": {"professional_network": {"url": "https://www.linkedin.com/company/retool"}},
}


def answer(domain: str, data: dict | None) -> dict:
    return {"matched_on": domain, "match_type": "domain", "matches": [{"confidence_score": 1.0, "company_data": data}] if data else []}


class Server:
    def __init__(self, rows=None, *, status=200, charged: str | None = None) -> None:
        self.seen: list[httpx.Request] = []
        self.rows, self.status, self.charged = rows, status, charged

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"type": "e", "message": "Buy credits KEY"}})
        rows = self.rows if self.rows is not None else [answer(d, RETOOL) for d in json.loads(request.content)["domains"]]
        return httpx.Response(200, json=rows, headers={"x-credits-used": self.charged} if self.charged else {})

    def source(self, **kw) -> CrustdataSource:
        return CrustdataSource(CrustdataClient("KEY", transport=httpx.MockTransport(self)), **kw)


def test_the_documented_company_answer_becomes_the_crms_facts_and_the_raw_json():
    facts = facts_from_company(RETOOL)
    assert (facts.industry, facts.employee_count, facts.headquarters, facts.funding_stage) == ("Software Development", 416, "San Francisco, California, United States", "Series C")
    assert facts.description.startswith("Build internal") and facts.technologies == ()
    assert facts.raw["linkedin_url"] == "https://www.linkedin.com/company/retool" and facts.raw["revenue_estimate_usd"] == {"low": 20000000, "high": 50000000}
    assert facts.raw["funding"]["total_investment_usd"] == 141000000.0 and facts.raw["hiring"]["openings_count"] == 6 and facts.raw["headcount_growth_percent"]["yoy"] == -10.54
    assert stage_text("series_c") == "Series C" and stage_text(None) is None


def test_with_only_a_headcount_range_the_lower_end_is_used_and_missing_parts_are_left_out():
    facts = facts_from_company({"basic_info": {"employee_count_range": "1,001-5,000"}})
    assert facts.employee_count == 1001 and facts.industry is None and facts.funding_stage is None and "revenue_estimate_usd" not in facts.raw
    assert facts_from_company({}).employee_count is None
    tech = facts_from_company({"technographics": {"top_technologies": ["AWS", "Cloudflare DNS"]}})
    assert tech.technologies == ("AWS", "Cloudflare DNS")


async def test_up_to_25_domains_go_in_one_request_and_an_unmatched_one_is_free():
    server = Server(rows=[answer("retool.com", RETOOL), answer("nobody.example", None)])
    source = server.source()
    got = await source.enrich_many(["https://www.Retool.com/", "nobody.example", "retool.com"])
    body = json.loads(server.seen[0].content)
    assert body == {"domains": ["retool.com", "nobody.example"], "fields": [*FIELDS, "technographics"], "exact_match": True}
    assert got["retool.com"].employee_count == 416 and got["nobody.example"] is None
    assert source.spent == 4.0 and source.reported is False  # one match at the documented 2 + 2 for technographics; the unmatched one costs nothing
    paid = Server(charged="3.5").source()
    await paid.enrich_many(["a.com"])
    assert paid.spent == 3.5  # what Crustdata said it charged beats the estimate
    cheap = Server()
    plain = cheap.source(technographics=False)
    await plain.enrich_many(["a.com"])
    assert "technographics" not in json.loads(cheap.seen[0].content)["fields"] and plain.spent == 2.0 and "news" in json.loads(cheap.seen[0].content)["fields"]


async def test_out_of_credits_is_a_plain_error_without_the_key_or_the_body():
    with pytest.raises(ProviderUnavailable) as caught:
        await Server(status=402).source().enrich("retool.com")
    assert "KEY" not in str(caught.value) and "Buy credits" not in str(caught.value) and "out of credits" in str(caught.value)


async def test_writing_a_company_fills_blanks_keeps_a_persons_edit_and_the_raw_json_and_the_score(db_session):
    account = await make_account(db_session, name="Retool", domain="retool.com", industry="Internal tools (typed by a rep)", employee_count=None)
    await db_session.commit()
    facts = facts_from_company(RETOOL)
    changed = await crustdata_accounts.write_company(db_session, account, facts, now=NOW, credits=2.0)
    await db_session.commit()
    row = await db_session.get(AccountRecord, account, populate_existing=True)
    assert row.industry == "Internal tools (typed by a rep)" and "industry" not in changed  # a person's value stays
    assert row.employee_count == 416 and row.headquarters.startswith("San Francisco") and row.funding_stage == "Series C" and row.description.startswith("Build internal")
    assert row.enrichment_sources["crustdata"]["linkedin_url"] == "https://www.linkedin.com/company/retool" and row.enrichment_sources["crustdata"]["fetched_at"]
    assert row.arr_estimate == Decimal("35000000") and "arr_estimate" in changed and row.icp_score is not None and row.enriched_at is not None
    log = (await db_session.scalars(select(ProviderCallRecord))).all()
    assert [(c.provider, c.field, c.outcome, c.credits, c.contact_id) for c in log] == [("crustdata", "company", "found", 2, None)]


async def test_a_revenue_figure_already_on_the_account_is_not_replaced(db_session):
    account = await make_account(db_session, name="Retool", domain="retool.com", arr_estimate=Decimal("80000000"))
    await db_session.commit()
    await crustdata_accounts.write_company(db_session, account, facts_from_company(RETOOL), now=NOW, credits=2.0)
    await db_session.commit()
    assert (await db_session.get(AccountRecord, account, populate_existing=True)).arr_estimate == Decimal("80000000")


async def test_the_third_step_for_an_account_asks_only_when_the_switch_is_on_and_a_key_is_saved(db_session, monkeypatch):
    server = Server()
    import gtm.integrations.crustdata as module

    real = module.CrustdataClient
    monkeypatch.setattr(module, "CrustdataClient", lambda key: real(key, transport=httpx.MockTransport(server)))

    async def key(session):
        return "KEY"

    assert await crustdata_accounts.ask(db_session, "retool.com", NOW) == (None, 0.0) and server.seen == []  # off by default
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_fill_on=True)
    await db_session.commit()
    await crustdata_accounts.ask(db_session, "retool.com", NOW)
    assert server.seen == [] and (await db_session.scalars(select(ProviderCallRecord.reason))).one().startswith("Crustdata isn't connected")  # on, but no key: said in the log
    monkeypatch.setattr(crustdata_fill, "saved_key", key)
    facts, spent = await crustdata_accounts.ask(db_session, "retool.com", NOW)
    assert facts.employee_count == 416 and spent == 4.0 and len(server.seen) == 1
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_daily_cap=1)
    providers.record(db_session, "crustdata", "company", None, "found", NOW, credits=2, estimated=False)
    await db_session.commit()
    assert await crustdata_accounts.ask(db_session, "retool.com", NOW) == (None, 0.0) and len(server.seen) == 1  # over the daily cap: not asked
