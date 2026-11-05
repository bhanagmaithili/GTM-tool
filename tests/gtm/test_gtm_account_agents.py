"""What the agents said reaches the Accounts screens: Sourcing 1's fit and evidence, Intent 1's score and signals, Prospecting 1's roles."""
from __future__ import annotations

import csv
import io
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_prospect, make_user, token_for


async def _sourced(db_session, account, domain: str, **values):
    fields = {
        "section": "sales", "motion": "M1", "domain": domain, "company_name": "Sourced", "company_id": account, "status": "assigned", "tier": "A", "icp_fit": 8, "intent": 6,
        "run_id": "run-1", "research": {"icp_why": "Complex rollouts", "intent_why": "Hiring PS", "verdict": "Target"}, "research_history": [], "routing_notes": [],
    }  # fmt: skip
    row = SourcingAccountRecord(**{**fields, **values})
    db_session.add(row)
    await db_session.flush()
    return row.id


async def _scored(db_session, domain: str, score: int, *, trend="rising", ago=timedelta(hours=1)):
    now = utc_now_naive()
    await insert_row(db_session, "intent_score_history", domain=domain, score=score, trend=trend, checked_at=(now - ago).isoformat(), created_at=now - ago)


async def _items(api, token, **params):
    response = await api.get("/api/v2/accounts", params={"q": "Agent", **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def test_the_list_reads_sourcing_1_and_intent_1_and_labels_nothing_from_a_seed(api, db_session):
    token = token_for(await make_user(db_session))
    sourced = await make_account(db_session, name="Agent Sourced", domain="sourced.example", icp_score=30, icp_tier="monitor")
    hot_old = await make_account(db_session, name="Agent Old", domain="old.example", icp_score=90, icp_tier="hot")
    seeded = await make_account(db_session, name="Agent Seeded", domain="seeded.example", icp_score=70, icp_tier="warm")
    tested = await make_account(db_session, name="Agent Tested", domain="tested.example")
    await _sourced(db_session, sourced, "sourced.example")
    # The backlog migration copies the old score into icp_fit, with no research: not Sourcing 1's word.
    await _sourced(db_session, seeded, "seeded.example", run_id=None, research={}, tier=None, icp_fit=7)
    no_run = await make_account(db_session, name="Agent No Run", domain="norun.example")
    await _sourced(db_session, no_run, "norun.example", run_id=None, tier="B", icp_fit=6)
    await _sourced(db_session, tested, "tested.example", is_test=True)
    await _scored(db_session, "sourced.example", 3, trend="falling", ago=timedelta(days=9))
    await _scored(db_session, "sourced.example", 8)
    await _scored(db_session, "old.example", 4)
    now = utc_now_naive()
    db_session.add(IntentAlertRecord(idempotency_key="sourced", domain="sourced.example", kind="buying_signal", title="New VP of Implementation", status="open", triggers=[], payload={}, created_at=now))
    await db_session.flush()

    items = {item["name"]: item for item in await _items(api, token)}

    first = items["Agent Sourced"]
    assert (first["sourcing_tier"], first["sourcing_fit"], first["agent_intent_score"], first["agent_intent_trend"]) == ("A", 8, 8, "rising")
    assert first["high_intent_title"] == "New VP of Implementation"
    assert first["icp_score"] == 30  # kept, so the screen can label it as old
    assert (items["Agent Old"]["sourcing_fit"], items["Agent Old"]["agent_intent_score"], items["Agent Old"]["high_intent_title"]) == (None, 4, None)
    assert (items["Agent Seeded"]["sourcing_tier"], items["Agent Seeded"]["sourcing_fit"]) == (None, None)
    assert (items["Agent Tested"]["sourcing_tier"], items["Agent Tested"]["sourcing_fit"]) == (None, None)
    assert (items["Agent No Run"]["sourcing_tier"], items["Agent No Run"]["sourcing_fit"]) == ("B", 6)

    assert [item["name"] for item in await _items(api, token, fit=["A"])] == ["Agent Sourced"]
    assert {item["name"] for item in await _items(api, token, fit=["__empty__"])} == {"Agent Old", "Agent Seeded", "Agent Tested"}
    assert [item["name"] for item in await _items(api, token, agent_intent=["high"])] == ["Agent Sourced"]
    assert [item["name"] for item in await _items(api, token, agent_intent=["low"])] == ["Agent Old"]
    assert {item["name"] for item in await _items(api, token, agent_intent=["__empty__"])} == {"Agent Seeded", "Agent Tested", "Agent No Run"}
    assert [item["name"] for item in await _items(api, token, sort="icp_desc")][:4] == ["Agent Sourced", "Agent No Run", "Agent Old", "Agent Seeded"]
    assert [item["name"] for item in await _items(api, token, sort="intent_desc")][:2] == ["Agent Sourced", "Agent Old"]

    summary = (await api.get("/api/v2/accounts/summary", params={"q": "Agent", "fit": ["B"]}, headers=bearer(token))).json()
    # A chip leaves out its own filter, so a count shows where a click would go; the other chips follow it.
    assert (summary["tier_a"], summary["tier_b"], summary["intent_high"]) == (1, 1, 0)
    summary = (await api.get("/api/v2/accounts/summary", params={"q": "Agent"}, headers=bearer(token))).json()
    assert (summary["tier_a"], summary["tier_b"], summary["intent_high"]) == (1, 1, 1)


async def test_sourcing_1_fills_blank_facts_at_read_time_and_never_replaces_the_records(api, db_session):
    token = token_for(await make_user(db_session))
    blank = await make_account(db_session, name="Agent Blank", domain="blank.example")
    kept = await make_account(db_session, name="Agent Kept", domain="kept.example", industry="Payroll", employee_count=40)
    facts = {"category": "HCM", "hq": "Austin, United States", "employees_best": "1,200 (LinkedIn)", "last_round_type": "Series C"}
    await _sourced(db_session, blank, "blank.example", **facts)
    await _sourced(db_session, kept, "kept.example", **facts)

    body = (await api.get(f"/api/v2/accounts/{blank}", headers=bearer(token))).json()
    assert (body["industry"], body["headquarters"], body["employee_count"], body["funding_stage"]) == ("HCM", "Austin, United States", 1200, "Series C")
    assert body["provenance"]["industry"]["source"] == "sourcing_1"
    # Nothing was written: the record still holds its blanks.
    assert await db_session.scalar(text("SELECT industry FROM companies WHERE id = :id"), {"id": blank}) is None

    other = (await api.get(f"/api/v2/accounts/{kept}", headers=bearer(token))).json()
    assert (other["industry"], other["employee_count"], other["headquarters"]) == ("Payroll", 40, "Austin, United States")
    assert "industry" not in other["provenance"] and other["provenance"]["headquarters"]["source"] == "sourcing_1"


async def test_the_account_page_gets_sourcing_evidence_without_the_reviewers_thread(api, db_session):
    token = token_for(await make_user(db_session))
    sourced = await make_account(db_session, name="Agent Evidence", domain="evidence.example")
    row = await _sourced(db_session, sourced, "evidence.example")
    reviewer = await make_user(db_session, role="admin")
    db_session.add(ReviewCommentRecord(sourcing_account_id=row, author_id=reviewer, type="text", text="Check their revenue", round=1, created_at=utc_now_naive()))
    await db_session.flush()
    seeded = await make_account(db_session, name="Agent Empty", domain="empty.example")
    await _sourced(db_session, seeded, "empty.example", research={}, run_id=None)
    none = await make_account(db_session, name="Agent None")

    body = (await api.get(f"/api/v2/accounts/{sourced}/sourcing", headers=bearer(token))).json()
    assert (body["icp_why"], body["tier"], body["icp_fit"], body["thread"], body["deliveries"]) == ("Complex rollouts", "A", 8, [], [])

    assert (await api.get(f"/api/v2/accounts/{seeded}/sourcing", headers=bearer(token))).json() is None
    assert (await api.get(f"/api/v2/accounts/{none}/sourcing", headers=bearer(token))).json() is None


async def test_signals_carry_intent_1s_read_and_leave_a_persons_triage_out(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Agent Signals", domain="signals.example")
    now = utc_now_naive()
    await _scored(db_session, "signals.example", 7)
    db_session.add_all([
        IntentAlertRecord(idempotency_key="signals", domain="signals.example", kind="deal_risk", title="Champion left", status="open", triggers=[],
                          payload={"why_now": "They moved to a competitor", "suggested_next_step": "Find the new owner"}, created_at=now),
        IntentSignalRecord(domain="signals.example", source="intent_agent", polarity="negative", type="leadership", detail="VP PS left", date="2026-10-20",
                           source_url="https://news.example/vp", strength="strong", is_trigger=True, created_at=now),
        IntentSignalRecord(company_id=account, source="salesnav", polarity="positive", type="post", detail="Posted about onboarding", created_at=now),
        IntentSignalRecord(domain="signals.example", source="salesnav", polarity="positive", detail="Waiting for a person", triage="candidate", created_at=now),
        IntentSignalRecord(domain="signals.example", source="intent_agent", polarity="positive", detail="Too old", created_at=now - timedelta(days=120)),
    ])  # fmt: skip
    await db_session.flush()
    await insert_row(db_session, "signals", company_id=account, signal_type="news", source="google_news", title="Old news")

    body = (await api.get(f"/api/v2/accounts/{account}/signals", headers=bearer(token))).json()

    assert (body["intent"]["score"], body["intent"]["trend"], body["intent"]["high"]) == (7, "rising", True)
    assert body["intent"]["alert"] == {"title": "Champion left", "kind": "deal_risk", "why_now": "They moved to a competitor", "next_step": "Find the new owner"}
    assert {signal["detail"] for signal in body["intent"]["signals"]} == {"VP PS left", "Posted about onboarding"}
    assert "news" not in body and "research" not in body


async def test_signals_have_no_intent_until_intent_1_has_checked(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Agent Unchecked")

    assert (await api.get(f"/api/v2/accounts/{account}/signals", headers=bearer(token))).json()["intent"] is None


async def test_the_committee_reads_prospecting_1s_role_first_and_leaves_out_who_was_turned_down(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Agent Committee")
    await make_prospect(db_session, account, first_name="Agent", last_name="Picked", buying_role="champion", persona="technical_evaluator", prospect_status="ready")
    await make_prospect(db_session, account, first_name="Old", last_name="Persona", persona="technical_evaluator")
    await make_prospect(db_session, account, first_name="Second", last_name="Budget", buying_role="second_budget", prospect_status="ready")
    await make_prospect(db_session, account, first_name="Turned", last_name="Down", buying_role="economic_buyer", prospect_status="rejected")

    body = (await api.get(f"/api/v2/accounts/{account}/engagement", headers=bearer(token))).json()

    roles = {role["persona"]: [person["name"] for person in role["people"]] for role in body["committee"]}
    assert roles == {"economic_buyer": [], "champion": ["Agent Picked"], "technical_evaluator": ["Old Persona"], "second_budget": ["Second Budget"], "unknown": []}
    # The count is everyone the People tab lists; the one turned down is counted as rejected, not in the committee.
    assert body["missing_roles"] == ["economic_buyer"] and (body["prospects"], body["rejected"]) == (4, 1)


async def test_the_export_names_where_each_score_came_from(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session, name="Agent Export", domain="export.example", icp_score=55, icp_tier="warm")
    await _sourced(db_session, account, "export.example")
    await _scored(db_session, "export.example", 9)

    response = await api.post("/api/v2/accounts/export", params={"q": "Agent Export"}, json={}, headers=bearer(token))

    assert response.status_code == 200, response.text
    row = next(csv.DictReader(io.StringIO(response.text.lstrip("﻿"))))
    assert (row["Sourcing 1 tier"], row["Sourcing 1 fit"], row["Old ICP score"], row["Old ICP fit"], row["Intent 1 score"]) == ("A", "8", "55", "Warm", "9")
    assert "Research verdict" not in row and "Enriched (UTC)" not in row
