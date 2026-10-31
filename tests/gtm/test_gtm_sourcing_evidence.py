"""Spec sections 18 and 19: reading full evidence off a research object, filtering by it, and exporting it."""
from __future__ import annotations

import io
from datetime import date, timedelta
from typing import Any

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from gtm.modules.sourcing import derive, review, rework
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.queue_export import HEADER
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import NOW, FakeStudio, output, rows, run_through

RATES = derive.DEFAULT_RATES


def full(domain: str, company: str, **fields: Any) -> dict[str, Any]:
    """A section 19 result, as Studio now sends them."""
    return {
        "domain": domain, "company": company, "hq": "Austin, US", "region": "North America", "category": "HR tech", "core_sor": "Payroll system of record",
        "motion": "M1", "verdict": "Target", "tier": "A", "fit_type": "Both", "icp_fit": 8, "intent": 6, "confidence": "high", "confidence_reason": "Two filings agree",
        "revenue_metrics": [
            {"value": "$40M", "metric": "estimated revenue", "period": "2024", "source_name": "Growjo", "source_url": "https://growjo.example/a", "as_of": "2024-06"},
            {"value": "$85M", "metric": "revenue", "period": "FY2023", "source_name": "Company filing", "source_url": "https://sec.example/a", "as_of": "2023-12"},
            {"value": "$60M", "metric": "ARR", "period": "2024", "source_name": "GetLatka", "source_url": "https://latka.example/a", "as_of": "2024-03"},
        ],
        "funding": {"ownership": "PE-backed", "owner_or_investors": "Vista", "total_raised": "$120M", "last_round": {"type": "Series C", "amount": "$50M", "date": "2024-08", "lead_investors": "Vista"}, "valuation": "", "ticker": "", "sources": [{"name": "Crunchbase", "url": "https://cb.example/a"}]},
        "employees": [{"value": "900", "source_name": "LinkedIn", "source_url": "https://li.example/a", "as_of": "2024-05"}, {"value": "850", "source_name": "Company site", "source_url": "https://a.example", "as_of": "2024-01"}],
        "ps_team": {"estimate": "40-60", "evidence": "LinkedIn titles", "source_url": "https://li.example/ps"}, "money_band": "Revenue ≥ $50M", "money_bar_met": True,
        "implementation_cycle": {"summary": "Implementations take 6-9 months", "evidence": [{"snippet": "6 to 9 month go-lives", "source_url": "https://a.example/case"}]},
        "implementation_news": [{"date": "2024-09", "detail": "New onboarding team", "source_url": "https://a.example/news"}], "icp_why": "Owns payroll data", "intent_why": "Hiring implementation staff",
        "score_breakdown": {"icp_fit": {"score": 8, "drivers": ["+2 SoR for finance close"]}, "intent": {"score": 6, "drivers": ["+3 hiring"]}},
        "positive_signals": {"ps_impl_hiring": [{"detail": "6 implementation roles", "date": "2024-10", "source_url": "https://a.example/jobs"}], "leadership_org_moves": [], "pr_funding_expansion": [], "events_thought_leadership": [], "reviews_case_studies": []},
        "negative_signals": {"internal_ai_overlap": [{"detail": "Building an AI agent", "date": "2024-07", "source_url": "https://a.example/ai"}], "ma_ipo_constraints": [], "ps_cs_contraction": [], "build_vs_buy": [], "ai_acquisition_for_impl": []},
        "careers": {"ats": "Greenhouse", "open_roles": 12, "matching_roles": 6, "top_roles": [{"title": "Implementation Lead", "url": "https://a.example/job/1"}]},
        "lead_package": "P2", "personas": ["VP Professional Services"], "reason": f"{company} fits", "source_id": "SRC-3", "channel": "pe_portfolio", "exa_fallback": False, "sources": ["https://a.example"], **fields,
    }  # fmt: skip


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


@pytest.mark.parametrize(
    ("value", "usd"),
    [
        ("$120M", 120e6), ("$1.5 billion", 1.5e9), ("USD 20 million", 20e6), ("120,000,000", None), ("$120,000,000", 120e6), ("$20-30M", 20e6), ("~$50M+", 50e6), ("£40M", 50.8e6), ("€10m", 10.8e6),
        ("₹300 Cr", 36e6), ("Rs 5 lakh", 6000.0), ("2024 revenue $10M", 10e6), ("Unknown", None), ("", None), (None, None), ("FY2024", None), ("about 900k", 9e5),
    ],
)
def test_reading_money(value, usd):
    assert derive.money_usd(value, RATES) == pytest.approx(usd) if usd is not None else derive.money_usd(value, RATES) is None


def test_the_companys_own_figure_beats_a_newer_estimate():
    best = derive.best_revenue(full("a.com", "A")["revenue_metrics"], RATES)
    assert best == {"usd": 85e6, "value": "$85M", "source": "Company filing"}


def test_the_newest_figure_wins_between_equals_and_unreadable_ones_are_passed_over():
    metrics = [
        {"value": "$10M", "source_name": "Owler", "as_of": "2022-01"}, {"value": "$20M", "source_name": "Zippia", "as_of": "2024-02"},
        {"value": "not disclosed", "source_name": "Company filing", "as_of": "2025-01"},
    ]  # fmt: skip
    assert derive.best_revenue(metrics, RATES)["value"] == "$20M"
    assert derive.best_revenue([], RATES) is None
    assert derive.best_revenue("nope", RATES) is None


@pytest.mark.parametrize(
    ("summary", "months"),
    [("6-9 months", 9.0), ("Implementations take 3 to 6 months", 6.0), ("12 weeks", 2.8), ("About 1 year", 12.0), ("18+ months for large accounts, 2 months for small", 18.0), ("Long", None), (None, None)],
)
def test_reading_implementation_cycles(summary, months):
    assert derive.cycle_months(summary) == months


@pytest.mark.parametrize(
    ("value", "found"),
    [("PE-backed", "PE-backed"), ("Private equity (Vista)", "PE-backed"), ("VC-backed", "VC-backed"), ("Venture funded", "VC-backed"), ("Public (NASDAQ)", "public"), ("Subsidiary of Oracle", "subsidiary"), ("Private", "private"), ("Founder-owned", "private"), ("Co-op", "Co-op"), ("", None), (None, None)],
)
def test_ownership_buckets(value, found):
    assert derive.normalize_ownership(value) == found


@pytest.mark.parametrize(("value", "found"), [("2024-08", date(2024, 8, 1)), ("2024-08-15", date(2024, 8, 15)), ("Aug 2024", date(2024, 8, 1)), ("2024", date(2024, 1, 1)), ("recently", None), ("", None)])
def test_round_dates(value, found):
    assert derive.round_date(value) == found


async def test_a_full_result_fills_the_filter_columns(db_session, studio):
    await run_through(db_session, studio, "M1", output([full("acme.com", "Acme")]))

    row = (await rows(db_session, domain="acme.com"))[0]
    assert (row.category, row.region, row.hq, row.core_sor, row.fit_type, row.money_band, row.money_bar_met) == ("HR tech", "North America", "Austin, US", "Payroll system of record", "Both", "Revenue ≥ $50M", True)
    assert (float(row.revenue_best_usd), row.revenue_best_value, row.revenue_best_source, row.revenue_source_count) == (85e6, "$85M", "Company filing", 3)
    assert (row.ownership, row.owner_or_investors, float(row.funding_total_usd), row.last_round_type, row.last_round_date) == ("PE-backed", "Vista", 120e6, "Series C", date(2024, 8, 1))
    assert (row.employees_best, float(row.impl_cycle_max_months)) == ("850", 9.0)
    assert (row.negative_signal_types, row.has_negative_signal, row.has_ps_hiring) == (["internal_ai_overlap"], True, True)


async def test_an_older_result_still_shows_and_can_be_refreshed(api, db_session, studio):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    old = {"domain": "old.com", "company": "Old Co", "verdict": "Target", "tier": "A", "icp_fit": 7, "intent": 5, "hq_country": "US", "money": "$50M ARR", "employees": "900", "key_signals": ["Hiring"], "personas": ["VP PS"], "reason": "Fits"}
    await run_through(db_session, studio, "M1", output([old]))

    row = (await rows(db_session, domain="old.com"))[0]
    assert (row.hq, row.money_band, row.employees_best, row.revenue_best_usd, row.has_negative_signal) == ("US", "$50M ARR", "900", None, False)
    item = (await api.get("/api/v2/sourcing/queue", params={"section": "sales"}, headers=admin)).json()["items"][0]
    assert item["has_full_evidence"] is False and item["negative_signal_count"] == 0
    # The button is a comment like any other, so it goes through the same rework loop.
    refreshed = await api.post("/api/v2/sourcing/queue/comment", json={"ids": [item["id"]], "text": "refresh evidence"}, headers=admin)
    assert refreshed.json()["changed"] == 1


async def test_resubmission_recomputes_the_columns(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    await run_through(db_session, studio, "M1", output([full("acme.com", "Acme")]))
    row = (await rows(db_session, domain="acme.com"))[0]
    await review.comment(db_session, actor, {"sales"}, [row.id], "Recheck", NOW)

    research = {"revenue_metrics": [{"value": "£100M", "metric": "revenue", "source_name": "Press release", "as_of": "2025-01"}], "negative_signals": {}, "changes": ["Found newer revenue"]}
    assert rework.apply_resubmission(row, research, ["Found newer revenue"], "k1", NOW, derive.DEFAULT_RATES) is True

    assert (float(row.revenue_best_usd), row.revenue_best_source, row.has_negative_signal, row.category) == (127e6, "Press release", False, "HR tech")


async def test_rates_come_from_settings(api, db_session, studio):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    saved = await api.put("/api/v2/sourcing/settings/rates", json={"GBP": 2.0, "EUR": 1.0, "INR": 0.01}, headers=admin)
    assert saved.status_code == 200 and saved.json()["fx_rates"]["GBP"] == 2.0
    assert (await api.put("/api/v2/sourcing/settings/rates", json={"GBP": 0, "EUR": 1, "INR": 1}, headers=admin)).status_code == 422

    await run_through(db_session, studio, "M1", output([full("acme.com", "Acme", revenue_metrics=[{"value": "£10M", "source_name": "Filing"}])]))

    assert float((await rows(db_session, domain="acme.com"))[0].revenue_best_usd) == 20e6


@pytest.fixture
async def queue_rows(db_session, studio):
    recent = (date.today() - timedelta(days=60)).strftime("%Y-%m")
    await run_through(db_session, studio, "M1", output([
        full("big.com", "Big Co", tier="A", icp_fit=9, intent=8),
        full("mid.com", "Mid Co", tier="B", icp_fit=7, intent=9, confidence="medium", category="Fintech", region="EMEA", money_band="ARR ≥ $20M",
             revenue_metrics=[{"value": "$30M", "source_name": "Filing"}], funding={"ownership": "VC-backed", "total_raised": "$40M", "last_round": {"type": "Series B", "date": recent}},
             positive_signals={}, negative_signals={}, implementation_cycle={"summary": "2 months"}),
        full("small.com", "Small Co", tier="C", icp_fit=4, intent=2, confidence="low", category="Martech", region="APAC", money_band="Below M1 bar",
             revenue_metrics=[], funding={"ownership": "Private"}, positive_signals={}, negative_signals={"build_vs_buy": [{"detail": "Built in-house"}]}, implementation_cycle={}),
    ]))  # fmt: skip
    return None


async def test_filters_and_sorts(api, db_session, studio, queue_rows):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))

    async def names(**params: Any) -> list[str]:
        response = await api.get("/api/v2/sourcing/queue", params={"section": "sales", "motion": "M1", **params}, headers=admin)
        assert response.status_code == 200, response.text
        return [item["company_name"] for item in response.json()["items"]]

    assert await names() == ["Big Co", "Mid Co", "Small Co"]
    assert await names(min_icp_fit=7) == ["Big Co", "Mid Co"]
    assert await names(min_intent=9) == ["Mid Co"]
    assert await names(confidence="low") == ["Small Co"]
    assert await names(money_band="ARR ≥ $20M") == ["Mid Co"]
    assert await names(ownership="VC-backed") == ["Mid Co"]
    assert await names(min_revenue_usd=50_000_000) == ["Big Co"]
    assert await names(min_funding_usd=100_000_000) == ["Big Co"]
    assert await names(round_within_months=6) == ["Mid Co"]
    assert await names(region="APAC") == ["Small Co"]
    assert await names(category=["Fintech", "Martech"]) == ["Mid Co", "Small Co"]
    assert await names(negative="any") == ["Big Co", "Small Co"]
    assert await names(negative="build_vs_buy") == ["Small Co"]
    assert await names(ps_hiring=True) == ["Big Co"]
    assert await names(min_impl_months=6) == ["Big Co"]
    assert await names(has_past_context=True) == []

    assert await names(sort="revenue") == ["Big Co", "Mid Co", "Small Co"]
    assert await names(sort="intent") == ["Mid Co", "Big Co", "Small Co"]
    assert await names(sort="funding") == ["Big Co", "Mid Co", "Small Co"]
    assert await names(sort="last_round") == ["Mid Co", "Big Co", "Small Co"]

    facets = (await api.get("/api/v2/sourcing/queue/facets", params={"section": "sales", "motion": "M1"}, headers=admin)).json()
    assert facets["ownerships"] == ["PE-backed", "VC-backed", "private"] and facets["negative_types"] == ["build_vs_buy", "internal_ai_overlap"]
    assert facets["categories"] == ["Fintech", "HR tech", "Martech"] and facets["regions"] == ["APAC", "EMEA", "North America"]

    item = (await api.get("/api/v2/sourcing/queue", params={"section": "sales", "motion": "M1", "tier": "A"}, headers=admin)).json()["items"][0]
    assert (item["revenue_best_value"], item["revenue_best_source"], item["negative_signal_count"], item["open_roles"], item["ps_team"], item["has_full_evidence"]) == ("$85M", "Company filing", 1, 12, "40-60", True)
    detail = (await api.get(f"/api/v2/sourcing/queue/{item['id']}", headers=admin)).json()
    assert detail["research"]["score_breakdown"]["icp_fit"]["drivers"] == ["+2 SoR for finance close"]


async def test_exports_follow_the_workbook_and_carry_no_contacts(api, db_session, studio, queue_rows):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))

    assert HEADER[:9] == ["Company", "AE", "SDR", "Region", "Headquarters", "Category", "Core SoR / Complex Impl. Focus", "Revenue / Funding", "Classification"]
    assert HEADER[-3:] == ["Implementation Cycle Duration", "Implementation News", "Final Qual"]
    assert len(HEADER) == 29 and "Contacts" not in HEADER

    response = await api.get("/api/v2/sourcing/queue/export.xlsx", params={"section": "sales", "motion": "M1"}, headers=admin)
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/vnd.openxmlformats")
    book = load_workbook(io.BytesIO(response.content))
    sheet = book["ICP & Intent Analysis"]
    lines = list(sheet.iter_rows(values_only=True))
    assert list(lines[0]) == HEADER
    big = dict(zip(HEADER, lines[1]))
    assert big["Company"] == "Big Co" and big["Classification"] == "Target" and big["ICP Fit Score"] == 9 and big["Final Qual"] == "pending_review"
    assert "$85M revenue FY2023 (Company filing)" in big["Revenue / Funding"] and "$40M estimated revenue 2024 (Growjo)" in big["Revenue / Funding"] and "Raised $120M" in big["Revenue / Funding"]
    assert big["[+] PS / implementation hiring"] == "6 implementation roles · 2024-10 · https://a.example/jobs"
    assert big["[-] Internal AI / agentic overlap"] == "Building an AI agent · 2024-07 · https://a.example/ai"
    assert big["Implementation Cycle Duration"] == "Implementations take 6-9 months" and big["Implementation News"].startswith("New onboarding team")

    # Filters carry through, and no one outside the section gets the file.
    filtered = await api.get("/api/v2/sourcing/queue/export.xlsx", params={"section": "sales", "motion": "M1", "tier": "C"}, headers=admin)
    assert len(list(load_workbook(io.BytesIO(filtered.content)).active.iter_rows())) == 2
    outsider = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    assert (await api.get("/api/v2/sourcing/queue/export.xlsx", params={"section": "sales"}, headers=outsider)).status_code == 403


async def test_a_web_cell_never_runs_as_a_formula_in_a_workbook(api, db_session, studio):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    await run_through(db_session, studio, "M1", output([full("evil.com", "=HYPERLINK(1)", reason="@SUM(A1)")]))

    response = await api.get("/api/v2/sourcing/queue/export.xlsx", params={"section": "sales"}, headers=admin)

    line = list(load_workbook(io.BytesIO(response.content)).active.iter_rows(min_row=2, values_only=True))[0]
    assert line[0] == "'=HYPERLINK(1)" and line[12] == "'@SUM(A1)"


async def test_backlog_signals_read_the_new_object(db_session, studio):
    from gtm.modules.sourcing import backlog

    await run_through(db_session, studio, "M1", output([full("acme.com", "Acme")]))
    row = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "acme.com"))
    row.status = "approved"
    await db_session.flush()

    items, _ = await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 50, 0, date.today())

    assert items[0].latest_signals == ["6 implementation roles · https://a.example/jobs"]
