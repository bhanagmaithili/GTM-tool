"""The queue's filters say what the rows say, and offer only what there is to find."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from gtm.modules.sourcing import derive, past_context, queue, rework, source_names
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import make_account, make_deal
from tests.gtm.sourcing_helpers import NOW


async def _row(session, domain: str, **columns) -> SourcingAccountRecord:
    values = {"section": "sales", "motion": "M1", "status": "pending_review", "company_name": domain.split(".")[0].title(), "research": {}, "research_history": [], "routing_notes": [], "review_loop_state": "none", "created_at": NOW, "updated_at": NOW, **columns}
    row = SourcingAccountRecord(id=uuid.uuid4(), domain=domain, **values)
    session.add(row)
    await session.flush()
    return row


async def _checked(session, domain: str, score: int) -> None:
    await session.execute(text("INSERT INTO intent_score_history (id, domain, score, trend, checked_at, created_at) VALUES (:id, :domain, :score, 'up', :day, :at)"), {"id": uuid.uuid4(), "domain": domain, "score": score, "day": f"2026-10-{score + 10}", "at": NOW})


async def _names(session, sort: str = "default", **filters) -> list[str]:
    items, total = await queue.list_queue(session, queue.QueueFilters(section=filters.pop("section", "sales"), **filters), sort, 50, 0)
    assert total == len(items)
    return [item.company_name for item in items]


async def test_intent_filter_and_sort_go_by_the_score_the_row_shows(db_session):
    await _row(db_session, "agency.com", status="agency_review", intent=2)  # Company research wrote 2 over the check that sent it here.
    await _row(db_session, "plain.com", intent=5)
    await _row(db_session, "low.com", intent=3)
    await _row(db_session, "blank.com", intent=None)
    await _checked(db_session, "agency.com", 6)
    await _checked(db_session, "agency.com", 7)
    await _checked(db_session, "plain.com", 9)  # A row with its own score keeps it.
    await _checked(db_session, "blank.com", 4)
    assert await _names(db_session, min_intent=6) == ["Agency"]
    assert await _names(db_session, min_intent=4, sort="intent") == ["Agency", "Plain", "Blank"]
    items, _ = await queue.list_queue(db_session, queue.QueueFilters(section="sales"), "intent", 50, 0)
    assert [item.intent for item in items] == [7, 5, 4, 3]


async def test_has_past_context_finds_a_linked_row_with_a_deal_with_nothing_written(db_session):
    company = await make_account(db_session, name="Linked Co", domain="linked.com")
    await make_deal(db_session, company, name="Linked Co - Beacon")
    gone = await make_account(db_session, name="Gone Co", domain="gone.com")
    await make_deal(db_session, gone, name="Gone Co - Beacon", deleted_at=NOW)
    plain = await make_account(db_session, name="Plain Co", domain="plain.com")
    linked = await _row(db_session, "linked.com", status="agency_review", company_id=company)
    await _row(db_session, "gone.com", company_id=gone)
    await _row(db_session, "plain.com", company_id=plain)
    await _row(db_session, "given.com", past_context={"deals": [], "sourcing": [{"motion": "M1"}]})
    await _row(db_session, "none.com")
    await db_session.commit()

    assert sorted(await _names(db_session, has_past_context=True)) == ["Given", "Linked"]
    items, _ = await queue.list_queue(db_session, queue.QueueFilters(section="sales"), "company", 50, 0)
    assert {item.company_name: item.returning for item in items} == {"Gone": False, "Given": True, "Linked": True, "None": False, "Plain": False}

    detail = await queue.detail(db_session, linked.id)
    assert detail.returning is True and [deal["name"] for deal in detail.past_context["deals"]] == ["Linked Co - Beacon"]
    assert detail.past_context["sourcing"] == []  # A row isn't its own history.
    assert (await queue.detail(db_session, (await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "plain.com"))).id)).past_context is None
    assert linked.past_context is None

    request = await rework.build(db_session, SimpleNamespace(request={"sourcing_account_id": str(linked.id)}))
    assert [deal["name"] for deal in request["past_context"]["deals"]] == ["Linked Co - Beacon"]


async def test_another_sourcing_row_on_the_company_counts_as_history(db_session):
    company = await make_account(db_session, name="Twice Co", domain="twice.com")
    row = await _row(db_session, "twice.com", company_id=company)
    assert await _names(db_session, has_past_context=True) == []
    await _row(db_session, "twice.io", section="partner", motion="M3", company_id=company, status="ignored")
    await db_session.commit()
    assert await _names(db_session, has_past_context=True) == ["Twice"]
    assert await past_context.with_history(db_session, [row.id]) == {row.id}


@pytest.mark.parametrize(
    ("summary", "months"),
    [
        ("One large rollout required two years of preparation.", 24),
        ("A three-month rollout.", 3),
        ("Customer examples range from two weeks to a three-month rollout.", 3),
        ("Delivered in four months; onboarding in under one week.", 4),
        ("Six to nine months for most.", 9),
        ("three-to-six month projects", 6),
        ("A 6-month implementation.", 6),
        ("6-9 months", 9),
        ("Up to 18 months", 18),
        ("Someone week", None),
        ("Not publicly verified.", None),
        ("Months, not years.", None),
    ],
)
def test_implementation_cycle_reads_figures_and_words(summary, months):
    assert derive.cycle_months(summary) == months


def test_unknown_ownership_is_no_value():
    assert derive.normalize_ownership("unknown") is None
    assert derive.normalize_ownership(" Unknown ") is None
    assert derive.normalize_ownership("PE-backed") == "PE-backed"
    assert derive.normalize_ownership("Family owned") == "Family owned"


async def test_old_unknown_ownership_isnt_shown_or_offered(db_session):
    await _row(db_session, "stray.com", ownership="unknown")
    await _row(db_session, "owned.com", ownership="PE-backed")
    items, _ = await queue.list_queue(db_session, queue.QueueFilters(section="sales"), "company", 50, 0)
    assert {item.company_name: item.ownership for item in items} == {"Owned": "PE-backed", "Stray": None}
    assert (await queue.facets(db_session, queue.QueueFilters(section="sales"))).ownerships == ["PE-backed"]


@pytest.mark.parametrize(
    ("source_id", "label"),
    [
        ("m1_pe_portfolio_thomabravo", "PE portfolio: Thoma Bravo"),
        ("m1_pe_portfolio_thoma_bravo", "PE portfolio: Thoma Bravo"),
        ("m2_pe_portfolio_kkr", "PE portfolio: KKR"),
        ("m1_vc_portfolio_insight", "VC portfolio: Insight"),
        ("m1_g2_ehr_emr", "G2: EHR EMR"),
        ("m1_growth_deloitte_fast500", "Growth list: Deloitte Fast500"),
        ("m1_cloud_marketplace_erp", "Cloud marketplace: ERP"),
        ("m1_psa_rocketlane_customers", "PSA: Rocketlane Customers"),
        ("m1_analyst", "Analyst"),
        ("m1_analyst_legal_operations", "Analyst: Legal Operations"),
        ("m1_news", "News"),
        ("m1_job_board", "Job boards"),
        ("m1_job_hiring", "Job boards"),
        ("m1_account_review", "Re-research"),
        ("account_rework", "Re-research"),
        ("m1_rework", "Re-research"),
        ("rework_buying_signal", "Re-research"),
        ("SRC-3", "SRC-3"),
        ("", None),
        (None, None),
    ],
)
def test_a_source_has_a_readable_name(source_id, label):
    assert source_names.source_label(source_id) == label


async def test_one_source_spelled_two_ways_is_one_choice_that_finds_both(db_session):
    ids = ["m1_pe_portfolio_thomabravo", "m1_pe_portfolio_thoma_bravo", "m2_pe_portfolio_vista", "m1_account_review", "account_rework", "m1_job_board", "SRC-3"]
    for index, source_id in enumerate(ids):
        await _row(db_session, f"co{index}.com", source_id=source_id)
    await _row(db_session, "none.com")
    found = await queue.facets(db_session, queue.QueueFilters(section="sales"))
    assert [(option.value, option.label) for option in found.sources] == [
        ("jobboards", "Job boards"), ("peportfoliothomabravo", "PE portfolio: Thoma Bravo"), ("peportfoliovista", "PE portfolio: Vista"), ("reresearch", "Re-research"), ("src-3", "SRC-3"),
    ]  # fmt: skip
    assert await _names(db_session, source="peportfoliothomabravo", sort="company") == ["Co0", "Co1"]
    assert await _names(db_session, source="reresearch", sort="company") == ["Co3", "Co4"]
    # A saved link with Studio's own ID still works, and the database agrees with Python on every one.
    assert await _names(db_session, source="m1_pe_portfolio_thoma_bravo", sort="company") == ["Co0", "Co1"]
    for source_id in ids:
        key = await db_session.scalar(select(source_names.source_key_column(SourcingAccountRecord)).where(SourcingAccountRecord.source_id == source_id).limit(1))
        assert key == source_names.source_key(source_id)


async def test_a_filter_with_nothing_to_find_isnt_offered(db_session):
    await _row(db_session, "bare.com", verdict="Target")
    bare = await queue.facets(db_session, queue.QueueFilters(section="sales", motion="M1"))
    assert bare.available == [] and bare.rounds == [] and bare.sources == [] and bare.verdicts == ["Target"]

    await _row(db_session, "full.com", motion="M1", icp_fit=8, intent=5, revenue_best_usd=60e6, funding_total_usd=10e6, last_round_date=NOW.date(), impl_cycle_max_months=6, has_ps_hiring=True, past_context={"deals": [{"name": "Old"}]})
    await _row(db_session, "test.com", motion="M1", is_test=True)
    full = await queue.facets(db_session, queue.QueueFilters(section="sales", motion="M1"))
    assert full.available == ["icp_fit", "intent", "revenue", "funding", "last_round", "cycle", "ps_hiring", "past_context", "test"]
    assert (await queue.facets(db_session, queue.QueueFilters(section="sales", motion="M2"))).available == []
