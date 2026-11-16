"""A marketing person only looks at Sales' data, in any workspace: the role decides, not the X-Workspace header."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.platform.workspace import MARKETING_NO_READ, MARKETING_OWN_RECORDS, MARKETING_ROLE_NO_WRITE, SALES_DATA_PREFIXES
from tests.gtm.factories import bearer, make_user, token_for


@pytest.mark.parametrize("role", ["marketing", "marketing_head"])
async def test_marketing_roles_cannot_change_sales_data_even_from_the_sales_workspace(api, db_session, role):
    headers = bearer(token_for(await make_user(db_session, role=role), role))  # no X-Workspace: Sales
    for prefix in MARKETING_ROLE_NO_WRITE:
        answer = await api.post(f"/api/v2{prefix}/x", headers=headers, json={})
        assert answer.status_code == 403 and "not change them" in answer.text, prefix
        assert "not change them" not in (await api.get(f"/api/v2{prefix}", headers=headers)).text, prefix  # reads stay open


async def test_accounts_and_prospects_are_left_to_the_per_record_rule_outside_marketing_and_blocked_inside_it(api, db_session):
    role_headers = bearer(token_for(await make_user(db_session, role="marketing"), "marketing"))
    for prefix in MARKETING_OWN_RECORDS:
        assert "not change them" not in (await api.patch(f"/api/v2{prefix}/x", headers=role_headers, json={})).text, prefix
    inside = {**role_headers, "X-Workspace": "marketing"}
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) SELECT id, 'marketing_workspace', true FROM users WHERE role = 'marketing'"))
    for prefix in MARKETING_OWN_RECORDS:
        answer = await api.patch(f"/api/v2{prefix}/x", headers=inside, json={})
        assert answer.status_code == 403 and "not change them" in answer.text, prefix


async def test_marketing_roles_cannot_make_or_change_sequences_but_enrol_event_accounts_through_events(api, db_session):
    headers = bearer(token_for(await make_user(db_session, role="marketing"), "marketing"))
    for method, path in (("POST", "/api/v2/sequences"), ("PUT", "/api/v2/sequences/x/draft"), ("POST", "/api/v1/sequences/x/publish")):
        answer = await api.request(method, path, headers=headers, json={})
        assert answer.status_code == 403 and "not change them" in answer.text, path
    # The event path is under /events, not the sales sequences, so the fence does not touch it (the events tests cover its own rules).
    answer = await api.post("/api/v2/events/00000000-0000-0000-0000-000000000000/sequences", headers=headers, json={})
    assert "not change them" not in answer.text


@pytest.mark.parametrize("role", ["marketing", "marketing_head"])
async def test_marketing_roles_cannot_open_sales_only_tools(api, db_session, role):
    headers = bearer(token_for(await make_user(db_session, role=role), role))
    for prefix in MARKETING_NO_READ:
        answer = await api.get(f"/api/v2{prefix}", headers=headers)
        assert answer.status_code == 403 and "for the sales team" in answer.text, prefix


async def test_sales_roles_are_unchanged(api, db_session):
    for role in ("ae", "sdr", "admin"):
        headers = bearer(token_for(await make_user(db_session, role=role), role))
        for prefix in (*SALES_DATA_PREFIXES, *MARKETING_NO_READ):
            for answer in (await api.post(f"/api/v2{prefix}/x", headers=headers, json={}), await api.get(f"/api/v2{prefix}", headers=headers)):
                assert "not change them" not in answer.text and "for the sales team" not in answer.text, (role, prefix)
