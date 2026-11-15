"""W5: Marketing looks at Sales' tools but cannot act in them, and its own work stays open."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
BLOCKED = (
    "/calls", "/calling/x", "/inbox", "/outreach/x", "/outreach/drafts", "/linkedin-send/x", "/linkedin-history", "/sourcing/x",
    "/sourcing-sources", "/prospecting/x", "/enrichment/x", "/email-check", "/meetings", "/campaign-timeline", "/deals", "/accounts",
)
OPEN = ("/tasks", "/events", "/notifications", "/me")


async def _marketer(session, role="marketing") -> dict[str, str]:
    user_id = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user_id})
    return {**bearer(token_for(user_id, role)), **MARKETING}


@pytest.mark.parametrize("version", ["v1", "v2"])
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_marketing_cannot_write_in_sales_tools(api, db_session, version, method):
    headers = await _marketer(db_session)
    for path in BLOCKED:
        answer = await api.request(method, f"/api/{version}{path}", headers=headers, json={})
        assert answer.status_code == 403, (method, path)
        assert "not change them" in answer.text, (method, path)


async def test_marketing_still_reads_and_does_its_own_work(api, db_session):
    headers = await _marketer(db_session, "marketing_head")
    for path in BLOCKED:
        answer = await api.get(f"/api/v2{path}", headers=headers)
        assert "not change them" not in answer.text, path
    for path in OPEN:
        answer = await api.request("POST", f"/api/v2{path}", headers=headers, json={})
        assert "not change them" not in answer.text, path


async def test_sales_is_unchanged(api, db_session):
    user_id = await make_user(db_session, role="ae")
    headers = bearer(token_for(user_id, "ae"))
    for path in BLOCKED:
        answer = await api.post(f"/api/v2{path}", headers=headers, json={})
        assert "not change them" not in answer.text, path
