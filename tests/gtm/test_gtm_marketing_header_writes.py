# ruff: noqa: F811
"""The three lead-inbox tabs are identical, so the writes behind them must work under X-Workspace: marketing: an admin creates a sender key and adds a person to a marketing account; a non-admin is refused."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.gtm.factories import make_account
from tests.gtm.test_gtm_events_finance_role import full, person  # noqa: F401  (the whole-app client and its person helper)

pytestmark = pytest.mark.asyncio
MARKETING = {"X-Workspace": "marketing"}


async def _people(db_session):
    admin, admin_headers = await person(db_session, "admin", "Ada Admin")
    plain, plain_headers = await person(db_session, "ae", "Plain Ae")
    for who in (admin, plain):
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": who})
    await db_session.commit()
    return {**admin_headers, **MARKETING}, {**plain_headers, **MARKETING}


async def test_an_admin_creates_a_sender_key_under_the_marketing_header_and_a_non_admin_is_refused(full, db_session):
    admin, plain = await _people(db_session)
    made = await full.post("/api/v2/intake/keys", json={"name": "Sheet", "channel": "other:Sheet"}, headers=admin)
    assert made.status_code in (200, 201), made.text
    refused = await full.post("/api/v2/intake/keys", json={"name": "Nope", "channel": "other:Nope"}, headers=plain)
    assert refused.status_code == 403


async def test_an_admin_adds_a_person_to_a_marketing_account_under_the_marketing_header_and_a_non_admin_is_refused(full, db_session):
    admin, plain = await _people(db_session)
    account = await make_account(db_session, name="Marketing Co", domain="marketingco.example", lead_origin="marketing")
    await db_session.commit()
    body = {"first_name": "Wes", "last_name": "Known", "email": "wes@marketingco.example", "company_id": str(account), "marketing_channel": "other:Website"}
    refused = await full.post("/api/v1/contacts/?origin=marketing", json={**body, "email": "other@marketingco.example"}, headers=plain)
    added = await full.post("/api/v1/contacts/?origin=marketing", json=body, headers=admin)
    assert added.status_code in (200, 201), added.text
    assert refused.status_code == 403
