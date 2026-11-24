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
    assert body == {"domains": ["retool.com", "nobody.example"], "fields": list(FIELDS), "exact_match": True}
    assert got["retool.com"].employee_count == 416 and got["nobody.example"] is None
    assert source.spent == 2.0 and source.reported is False  # one match at 2 credits (no technographics: this key lacks the grant); the unmatched one costs nothing
    paid = Server(charged="3.5").source()
    await paid.enrich_many(["a.com"])
    assert paid.spent == 3.5  # what Crustdata said it charged beats the estimate
    with_tech = Server()
    tech = with_tech.source(technographics=True)  # a later key that has the grant
    await tech.enrich_many(["a.com"])
    assert "technographics" in json.loads(with_tech.seen[0].content)["fields"] and tech.spent == 4.0 and "news" in json.loads(with_tech.seen[0].content)["fields"]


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
    assert facts.employee_count == 416 and spent == 2.0 and len(server.seen) == 1
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_daily_cap=1)
    providers.record(db_session, "crustdata", "company", None, "found", NOW, credits=2, estimated=False)
    await db_session.commit()
    assert await crustdata_accounts.ask(db_session, "retool.com", NOW) == (None, 0.0) and len(server.seen) == 1  # over the daily cap: not asked


def refusing(*names: str):
    """A server that refuses a request naming any of ``names`` among its fields with the 403 Crustdata sends for a field the key lacks; every other request is answered."""

    class Refuser(Server):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            asked = [n for n in names if n in body["fields"]]
            if asked:
                self.seen.append(request)
                return httpx.Response(403, json={"error": {"type": "permission_error", "message": f"Access denied to fields: {asked} secret-detail KEY", "metadata": [{"denied_fields": asked}]}})
            return super().__call__(request)

    return Refuser


async def test_a_refused_field_group_is_dropped_for_the_rest_of_the_run_and_never_stops_the_batch():
    server = refusing("technographics")()
    source = server.source(technographics=True)
    got = await source.enrich_many(["a.com"])
    assert got["a.com"].employee_count == 416 and source.denied_groups == {"technographics"}
    first, second = json.loads(server.seen[0].content)["fields"], json.loads(server.seen[1].content)["fields"]
    assert "technographics" in first and "technographics" not in second  # a refused call is free: asked again at once without it
    await source.enrich_many(["b.com"])
    assert all("technographics" not in json.loads(r.content)["fields"] for r in server.seen[2:]) and len(server.seen) == 3  # remembered: not tried again


async def test_a_403_that_names_no_field_drops_technographics_if_it_was_asked_and_stops_when_the_endpoint_itself_is_refused():
    original = refusing("technographics")().__call__

    def no_names(request: httpx.Request) -> httpx.Response:
        reply = original(request)
        return httpx.Response(reply.status_code, json={"error": {"type": "permission_error", "message": "denied", "metadata": []}}) if reply.status_code == 403 else reply

    plain = CrustdataSource(CrustdataClient("KEY", transport=httpx.MockTransport(no_names)), technographics=True)
    assert (await plain.enrich_many(["a.com"]))["a.com"] is not None and plain.denied_groups == {"technographics"}  # the 403 named nothing: the one group that needs a grant is the one dropped
    refused = Server(status=403)
    with pytest.raises(ProviderUnavailable) as caught:
        await refused.source().enrich_many(["a.com"])  # no technographics asked and nothing named: the endpoint itself is refused
    assert "not allowed" in str(caught.value) and "KEY" not in str(caught.value) and "secret" not in str(caught.value)


async def test_only_the_best_confidence_match_per_domain_is_used_though_every_match_is_billed():
    low = {**RETOOL, "basic_info": {**RETOOL["basic_info"], "name": "Other Co"}, "headcount": {"total": 5}}
    rows = [{"matched_on": "notion.so", "match_type": "domain", "matches": [{"confidence_score": 0.4, "company_data": low}, {"confidence_score": 0.99, "company_data": RETOOL}, {"confidence_score": 0.7, "company_data": low}]}]
    server = Server(rows=rows)
    source = server.source()
    got = await source.enrich_many(["notion.so"])
    assert got["notion.so"].employee_count == 416  # the 0.99 match, not the first
    assert source.spent == 6.0 and source.reported is False  # three matches billed at 2 each when the answer didn't say


@pytest.mark.parametrize(
    ("raw", "clean"),
    [("https://www.Acme.COM/about?x=1", "acme.com"), ("ACME.com.", "acme.com"), ("  http://acme.co.uk:8080/p ", "acme.co.uk"), ("sub.acme-x.io", "sub.acme-x.io"), ("bücher.de", "xn--bcher-kva.de"),
     ("acme", None), ("two words.com", None), ("", None), (None, None), ("acme..com", None), ("-bad.com", None), ("a_b.com", None), ("http://", None), ("x" * 70 + ".com", None)],
)
def test_a_domain_is_cleaned_to_a_hostname_or_never_sent(raw, clean):
    from gtm.modules.prospecting.crustdata_company import clean_domain

    assert clean_domain(raw) == clean


def refusing_domains(*bad: str):
    """Crustdata answering a batch that holds a domain it won't take with a 422 (a free call), and every other batch normally."""

    class Refuser(Server):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            asked = json.loads(request.content)["domains"]
            if any(d in bad for d in asked):
                self.seen.append(request)
                return httpx.Response(422, json={"error": {"type": "invalid_request", "message": f"bad domain KEY {asked}"}})
            return super().__call__(request)

    return Refuser


async def test_a_batch_refused_as_malformed_is_split_until_the_offending_domain_is_found_and_the_rest_are_answered():
    server = refusing_domains("refuse.example", "alsobad.example")()
    source = server.source()
    domains = ["a.com", "b.com", "refuse.example", "c.com", "d.com", "alsobad.example", "e.com", "not a domain", "f.com"]
    got = await source.enrich_many(domains)
    assert source.refused == {"refuse.example", "alsobad.example"} and source.rejected == {"not a domain"}  # one cleaned away locally, two found by splitting
    assert {d for d, f in got.items() if f is not None} == {"a.com", "b.com", "c.com", "d.com", "e.com", "f.com"} and all(got[d] is None for d in source.refused)
    assert "not a domain" not in got and len(server.seen) < 20  # a bounded number of calls, and only the refused ones were free
    assert source.spent == 12.0  # six matched companies at 2; the refused calls cost nothing
    clean = server.source()
    assert (await clean.enrich_many(["a.com", "b.com"]))["a.com"] is not None and clean.refused == set()
    with pytest.raises(ProviderUnavailable):
        await Server(status=500).source().enrich_many(["a.com"])  # anything but a malformed-request refusal still stops the run, with a plain error
