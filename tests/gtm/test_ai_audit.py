"""Classic AI features log every Claude call, with its cost and the person, for Settings → AI usage."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

import httpx2
from sqlalchemy import text

from app.clients import ai_audit
from tests.gtm.factories import make_user


def _reply(request: httpx2.Request) -> httpx2.Response:
    body = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-4-5-20251001", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "A one-line summary."}],
            "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}  # fmt: skip
    return httpx2.Response(200, headers={"content-type": "application/json"}, content=json.dumps(body).encode())


async def test_a_classic_claude_call_is_logged_with_its_cost_feature_and_person(db_session, monkeypatch):
    rep = await make_user(db_session, role="sdr")

    @asynccontextmanager
    async def same_session():
        yield db_session

    monkeypatch.setattr(ai_audit, "task_session", same_session)
    client = ai_audit.audited_anthropic("email.summaries", api_key="test", max_retries=0, transport=httpx2.MockTransport(_reply))
    token = ai_audit.ai_user.set(rep)
    try:
        with ai_audit.feature("accounts.research"):
            reply = await client.messages.create(model="claude-haiku-4-5", max_tokens=50, messages=[{"role": "user", "content": "Hi"}])
        await client.messages.create(model="claude-haiku-4-5", max_tokens=50, messages=[{"role": "user", "content": "Hi"}])
    finally:
        ai_audit.ai_user.reset(token)

    rows = (await db_session.execute(text("SELECT feature, model, input_tokens, output_tokens, cost_usd, user_id FROM ai_calls ORDER BY id"))).all()
    assert reply.content[0].text == "A one-line summary."
    assert [r.feature for r in rows] == ["accounts.research", "email.summaries"]
    assert rows[0].model == "claude-haiku-4-5-20251001" and (rows[0].input_tokens, rows[0].output_tokens) == (1000, 200)
    assert float(rows[0].cost_usd) == 0.002 and rows[0].user_id == rep
