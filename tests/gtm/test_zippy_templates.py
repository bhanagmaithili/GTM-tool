"""Zippy's document templates: what each is filled from, read on the server from the deal (never the live Drive or Claude)."""
from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import zippy_documents as docs
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, insert_row, make_account, make_deal

ADA = SimpleNamespace(id="u-ada", name="Ada Lovelace", email="ada@beacon.li")


async def _deal_with_history(db_session):
    account = await make_account(db_session, name="Northwind Payroll", domain="northwind.example")
    deal = await make_deal(db_session, account, name="Northwind Payroll – Beacon", stage="poc_agreed")
    now = utc_now_naive()
    await add_activity(db_session, type="email", deal_id=deal, email_subject="POC scope", email_from="cfo@northwind.example",
                       content="We agreed on three success criteria.", created_at=now - timedelta(days=2))  # fmt: skip
    await add_activity(db_session, type="email", deal_id=deal, email_subject="Pricing", email_from="ae@beacon.li", email_to="cfo@northwind.example", content="Platform fee as discussed.",
                       created_at=now - timedelta(days=1))  # fmt: skip
    await add_activity(db_session, type="call", deal_id=deal, content="Left a voicemail.")
    transcript = [{"speaker": "CFO", "text": "Payroll go-live is in March."}]
    await insert_row(db_session, "meetings", title="Discovery", deal_id=deal, company_id=account, scheduled_at=now - timedelta(days=7),
                     manually_linked=False, research_data=json.dumps({"tldv": {"transcript": transcript}}))  # fmt: skip
    return deal


def _capture(monkeypatch, module) -> dict:
    seen: dict = {}

    async def generate(data, user_id=None):
        seen["data"], seen["user_id"] = data, user_id
        return "generated"

    monkeypatch.setattr(module, "generate", generate)
    return seen


async def test_a_proposal_is_filled_from_the_deals_emails_and_its_latest_transcript(db_session, monkeypatch):
    deal = await _deal_with_history(db_session)
    seen = _capture(monkeypatch, docs.proposal)

    body = docs.DocumentRequest(kind="proposal", deal_id=deal, variant="lite", use_cases=["Payroll go-lives"])
    assert await docs.template(db_session, body, ADA) == "generated"

    data = seen["data"]
    assert (data.client_name, data.variant, data.use_cases) == ("Northwind Payroll", "lite", ["Payroll go-lives"])
    # Newest email first, calls left out, the transcript as people said it.
    assert data.email_thread_content.index("Subject: Pricing") < data.email_thread_content.index("Subject: POC scope")
    assert "voicemail" not in data.email_thread_content and "CFO: Payroll go-live is in March." in data.transcript
    assert (data.prepared_by, data.prepared_by_email, seen["user_id"]) == ("Ada Lovelace", "ada@beacon.li", "u-ada")


async def test_an_roi_takes_only_the_surveys_own_questions(db_session, monkeypatch):
    deal = await _deal_with_history(db_session)
    seen = _capture(monkeypatch, docs.roi)

    body = docs.DocumentRequest(kind="roi", deal_id=deal, roi_answers={"q2_impls_per_year": "40", "q3_team_size": "12", "client_name": "Evil Corp"})
    await docs.template(db_session, body, ADA)

    assert (seen["data"].q2_impls_per_year, seen["data"].q3_team_size, seen["data"].client_name) == ("40", "12", "Northwind Payroll")


async def test_a_poc_deck_builds_on_the_kickoff_points_and_the_emails(db_session, monkeypatch):
    deal = await _deal_with_history(db_session)
    seen = _capture(monkeypatch, docs.poc_ppt)

    await docs.template(db_session, docs.DocumentRequest(kind="poc_deck", deal_id=deal, extra_context="Success: 3 go-lives in 6 weeks"), ADA)

    assert seen["data"].poc_kickoff_content.startswith("Success: 3 go-lives") and "Subject: POC scope" in seen["data"].email_thread_content


async def test_templates_refuse_what_they_cant_be_built_from(db_session):
    bare = await make_deal(db_session, await make_account(db_session, name="Empty Co"), name="Empty Co – Beacon")
    refused = []
    for body in (docs.DocumentRequest(kind="proposal"), docs.DocumentRequest(kind="roi", deal_id=bare), docs.DocumentRequest(kind="poc_kickoff", deal_id=bare)):
        with pytest.raises(HTTPException) as error:
            await docs.template(db_session, body, ADA)
        refused.append((error.value.status_code, error.value.detail))
    assert [code for code, _ in refused] == [422, 422, 422]
    assert "from a deal" in refused[0][1] and "survey answers" in refused[1][1] and "nothing to build it from" in refused[2][1]


async def _over_allowance(db_session) -> SimpleNamespace:
    """Someone who has spent more than the workspace's monthly Zippy limit."""
    from sqlalchemy import text

    from tests.gtm.factories import make_user

    user = SimpleNamespace(id=await make_user(db_session, role="ae", name="Ada Lovelace"), name="Ada Lovelace", email="ada@beacon.li")
    await db_session.execute(text("INSERT INTO ai_settings (id, monthly_limit_usd) VALUES (1, 0.05) ON CONFLICT (id) DO UPDATE SET monthly_limit_usd = 0.05"))
    await db_session.execute(text("INSERT INTO ai_calls (user_id, feature, model, cost_usd, outcome) VALUES (:u, 'zippy', 'claude-haiku-5-5', 0.06, 'end_turn')"),
                             {"u": user.id})  # fmt: skip
    return user


async def test_documents_that_call_claude_stop_at_the_monthly_zippy_limit(db_session, monkeypatch):
    user = await _over_allowance(db_session)
    seen = _capture(monkeypatch, docs.nda)

    with pytest.raises(HTTPException) as refused:
        await docs.create_document(docs.DocumentRequest(kind="nda", jurisdiction="us"), db_session, user)

    assert refused.value.status_code == 429 and "allowance" in refused.value.detail
    assert "data" not in seen  # nothing was generated, so nothing was paid for


async def test_zippys_own_draft_costs_nothing_so_it_is_created_over_the_limit(db_session, monkeypatch):
    user = await _over_allowance(db_session)
    doc = SimpleNamespace(filename="Plan.docx", drive_url="https://drive.example/plan", drive_file_id="f1", url=None, summary="")
    seen = _capture(monkeypatch, docs.generic)

    async def generate(data, user_id=None):
        seen["data"] = data
        return doc

    async def persist(generated, user_id=None):
        seen["persisted"] = generated

    monkeypatch.setattr(docs.generic, "generate", generate)
    monkeypatch.setattr(docs, "persist_generated_document", persist)
    created = await docs.create_document(docs.DocumentRequest(kind="doc", title="Plan", markdown="# Plan\nShip it."), db_session, user)

    assert created["name"] == "Plan.docx" and seen["persisted"] is doc
