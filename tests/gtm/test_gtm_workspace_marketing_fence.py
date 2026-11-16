"""A marketing person only looks at Sales' data, in any workspace: the role decides, not the X-Workspace header."""
from __future__ import annotations

import pytest

from gtm.platform.workspace import MARKETING_NO_READ, MARKETING_ROLE_NO_WRITE, SALES_DATA_PREFIXES
from tests.gtm.factories import bearer, make_user, token_for


@pytest.mark.parametrize("role", ["marketing", "marketing_head"])
async def test_marketing_roles_cannot_change_sales_data_even_from_the_sales_workspace(api, db_session, role):
    headers = bearer(token_for(await make_user(db_session, role=role), role))  # no X-Workspace: Sales
    for prefix in MARKETING_ROLE_NO_WRITE:
        answer = await api.post(f"/api/v2{prefix}/x", headers=headers, json={})
        assert answer.status_code == 403 and "not change them" in answer.text, prefix
        assert "not change them" not in (await api.get(f"/api/v2{prefix}", headers=headers)).text, prefix  # reads stay open


async def test_marketing_roles_may_still_start_sequences_for_events_from_any_workspace(api, db_session):
    headers = bearer(token_for(await make_user(db_session, role="marketing"), "marketing"))
    assert "not change them" not in (await api.post("/api/v2/sequences", headers=headers, json={})).text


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
