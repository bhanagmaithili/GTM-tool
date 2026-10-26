"""Zippy tools: proposals only, exact-name dialling, no deleted deals, no tracebacks.

* update_deal / create_task wrote immediately; now they return a pending action.
* "call Anil Kapoor" OR'ed the name words and dialled whichever single row
  matched — possibly Anil Mehta; only an exact full-name match dials now.
* find_deal & co. included soft-deleted deals.
* search_email handed a traceback to the model with "show this verbatim".
* PoC tools needed whole documents/threads pasted as arguments (cut off at the
  output limit); they now take IDs / reuse the conversation's kickoff.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import uuid4

from app.services import zippy_tools
from app.services.zippy_tools import ToolContext


# ── error text ────────────────────────────────────────────────────────────────


class _SqlError(Exception):
    pass


def test_internal_errors_reach_the_model_without_details():
    text = zippy_tools.tool_error_text("find_deal", _SqlError("INSERT INTO deals ... password=hunter2"))
    assert "hunter2" not in text and "INSERT" not in text
    assert "_SqlError" in text
    assert "ValueError: bad date" in zippy_tools.tool_error_text("create_task", ValueError("bad date"))


def test_search_email_failure_has_no_traceback(monkeypatch):
    async def boom(**kwargs):
        raise RuntimeError("No active Gmail connection found.")

    monkeypatch.setattr("app.clients.gmail_client.search_threads", boom)
    outcome = asyncio.run(zippy_tools._execute_search_email({"query": "acme"}, user_id=uuid4()))
    assert outcome.is_error is True
    assert "Traceback" not in outcome.result_text
    assert "No active Gmail connection found." in outcome.result_text


def test_dispatcher_never_leaks_a_traceback(monkeypatch):
    async def boom(args, user_id=None):
        raise KeyError("x")

    monkeypatch.setattr(zippy_tools, "_execute_generic", boom)
    outcome = asyncio.run(zippy_tools.execute_tool("generate_document", {}, session=None, user_id=None))
    assert outcome.is_error and "Traceback" not in outcome.result_text


# ── write tools only propose ──────────────────────────────────────────────────


def test_update_deal_tool_returns_a_proposal_card(monkeypatch):
    seen = {}

    async def propose(session, args):
        seen["args"] = args
        return {
            "type": "pending_action", "kind": "deal_update", "action_id": "a1", "status": "pending",
            "deal_id": "d1", "deal_name": "Acme", "changes": [
                {"field": "stage", "label": "Stage", "from": "demo_done", "value": "poc_agreed"},
            ],
        }

    monkeypatch.setattr(zippy_tools.zippy_actions, "propose_deal_update", propose)
    outcome = asyncio.run(zippy_tools.execute_tool(
        "update_deal", {"deal_id": "d1", "stage": "poc_agreed"}, session=object(), user_id=uuid4()
    ))
    assert outcome.artifacts[0]["status"] == "pending"
    assert outcome.result_text.startswith("PROPOSED")
    assert "demo_done → poc_agreed" in outcome.result_text


def test_rejected_proposal_is_an_error_not_a_success(monkeypatch):
    async def propose(session, args):
        raise zippy_tools.zippy_actions.ActionError("That deal doesn't exist or was deleted.")

    monkeypatch.setattr(zippy_tools.zippy_actions, "propose_task_create", propose)
    outcome = asyncio.run(zippy_tools.execute_tool(
        "create_task", {"title": "Call"}, session=object(), user_id=uuid4()
    ))
    assert outcome.is_error and outcome.artifacts == []


# ── dialling ──────────────────────────────────────────────────────────────────


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _PhoneSession:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(str(stmt))
        return _Rows(self.rows)


def _contact(first, last, phone="+15551234"):
    return SimpleNamespace(first_name=first, last_name=last, phone=phone)


def _lookup(rows, name, company=None):
    session = _PhoneSession(rows)
    args = {"prospect_name": name}
    if company:
        args["company"] = company
    return asyncio.run(zippy_tools._execute_lookup_phone(args, session=session)), session


def test_exact_full_name_dials():
    rows = [(_contact("Anil", "Kapoor"), SimpleNamespace(name="Acme"))]
    outcome, _ = _lookup(rows, "anil  kapoor")
    assert outcome.artifacts[0]["type"] == "aircall_dial"
    assert outcome.artifacts[0]["contact_name"] == "Anil Kapoor"


def test_partial_name_lists_candidates_and_never_dials():
    rows = [(_contact("Anil", "Mehta"), None)]
    outcome, session = _lookup(rows, "Anil Kapoor")
    assert outcome.artifacts == []
    assert "Anil Mehta" in outcome.result_text and "No call was started" in outcome.result_text
    # Every word must match (AND), not any word (OR).
    assert " AND " in session.statements[0]


def test_two_people_with_the_same_name_are_not_dialled():
    rows = [
        (_contact("Anil", "Kapoor"), SimpleNamespace(name="Acme")),
        (_contact("Anil", "Kapoor"), SimpleNamespace(name="Globex")),
    ]
    outcome, _ = _lookup(rows, "Anil Kapoor")
    assert outcome.artifacts == []
    assert "Acme" in outcome.result_text and "Globex" in outcome.result_text


# ── soft-deleted deals stay out ───────────────────────────────────────────────


class _QuerySession:
    statements: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt):
        _QuerySession.statements.append(str(stmt))
        return SimpleNamespace(all=lambda: [], scalars=lambda: SimpleNamespace(all=lambda: []),
                               scalar_one_or_none=lambda: None)


def test_deal_finders_exclude_deleted_deals(monkeypatch):
    monkeypatch.setattr("app.database.AsyncSessionLocal", _QuerySession)
    _QuerySession.statements = []
    asyncio.run(zippy_tools._execute_find_deal({"query": "acme"}))
    asyncio.run(zippy_tools._execute_find_entity_for_task({"query": "acme", "entity_type": "deal"}))
    asyncio.run(zippy_tools._execute_find_entity_for_task({"query": "acme", "entity_type": "company"}))
    asyncio.run(zippy_tools._execute_explain_deal_health({"deal_id": str(uuid4())}))
    assert len(_QuerySession.statements) == 4
    for sql in _QuerySession.statements:
        assert "deleted_at IS NULL" in sql


# ── ids instead of pasted content ─────────────────────────────────────────────


def test_poc_ppt_reuses_this_turns_kickoff(monkeypatch):
    captured = {}

    async def generate(data, user_id=None):
        captured["kickoff"] = data.poc_kickoff_content
        return SimpleNamespace(drive_url="https://docs.google.com/x", summary="deck")

    async def artifact(doc, user_id=None):
        return {"type": "poc_ppt", "url": "/d"}

    monkeypatch.setattr("app.services.zippy_docs.poc_ppt.generate", generate)
    monkeypatch.setattr(zippy_tools, "_doc_to_artifact", artifact)
    body = "Use case 1: automate onboarding. " * 20
    context = ToolContext(conversation_id=uuid4(), turn_artifacts=[{"type": "poc_kickoff", "body_text": body}])

    outcome = asyncio.run(zippy_tools._execute_poc_ppt(
        {"client_name": "Acme"}, user_id=uuid4(), session=object(), context=context
    ))

    assert captured["kickoff"] == body
    assert outcome.is_error is False


def test_poc_ppt_without_any_kickoff_is_refused(monkeypatch):
    class _Empty:
        async def execute(self, stmt):
            return SimpleNamespace(all=lambda: [])

    outcome = asyncio.run(zippy_tools._execute_poc_ppt(
        {"client_name": "Acme"}, user_id=uuid4(), session=_Empty(), context=ToolContext(conversation_id=uuid4())
    ))
    assert outcome.is_error and outcome.result_text.startswith("REFUSED")


def test_poc_kickoff_reads_threads_by_id(monkeypatch):
    threads = {"t1": "--- Email from ann@acme.com ---\n" + "We want a pilot. " * 30}

    async def get_thread(*, thread_id, user_id=None):
        return {"full_text": threads.get(thread_id, "")}

    captured = {}

    async def generate(data, user_id=None):
        captured["content"] = data.email_thread_content
        return SimpleNamespace(drive_url="https://docs.google.com/k", summary="kickoff", body_text="body")

    async def artifact(doc, user_id=None):
        return {"type": "poc_kickoff", "url": "/k"}

    monkeypatch.setattr("app.clients.gmail_client.get_thread_content", get_thread)
    monkeypatch.setattr("app.services.zippy_docs.poc_kickoff.generate", generate)
    monkeypatch.setattr(zippy_tools, "_doc_to_artifact", artifact)

    outcome = asyncio.run(zippy_tools._execute_poc_kickoff(
        {"client_name": "Acme", "email_thread_ids": ["t1"]}, user_id=uuid4()
    ))

    assert captured["content"] == threads["t1"]
    # The full body is no longer echoed back for the model to copy.
    assert "FULL KICKOFF BODY" not in outcome.result_text
