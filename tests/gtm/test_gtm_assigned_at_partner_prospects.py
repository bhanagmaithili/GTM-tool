"""Assigned date on the Partnerships prospects list: a person's date is their company's partner AE/SDR date (company_workspace.assigned_at), shared by its people."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text

from gtm.platform import assigned_window, workspace
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

NOW = datetime(2026, 11, 24, 3, 30)


async def test_partner_prospects_show_and_filter_by_their_companys_partner_date(api, db_session, monkeypatch):
    monkeypatch.setattr(assigned_window, "utc_now_naive", lambda: NOW)
    partner = await make_user(db_session, role="ae", name="Partner Prospect Lister")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": partner})
    people = {}
    for key, days in {"three": 3, "sixty": 60, "never": None}.items():
        company = await make_account(db_session, name=f"Co {key}")
        await db_session.execute(
            text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, now(), now())"),
            {"id": uuid.uuid4(), "company": company, "ae": partner},
        )
        await db_session.execute(text("UPDATE company_workspace SET assigned_at = :at WHERE company_id = :company"), {"at": None if days is None else NOW - timedelta(days=days), "company": company})
        people[key] = [await make_prospect(db_session, company, first_name=key.title(), last_name=str(n)) for n in (1, 2)]
    await db_session.commit()
    headers = {**bearer(token_for(partner, "ae")), workspace.HEADER: "partner"}

    async def listed(**params):
        response = await api.get("/api/v2/prospects", params={"limit": 50, **params}, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["items"]

    assert {row["name"] for row in await listed(assigned_within=7)} == {"Three 1", "Three 2"}
    assert {row["name"] for row in await listed(assigned_within=90)} == {"Three 1", "Three 2", "Sixty 1", "Sixty 2"}
    ordered = await listed(sort="assigned_desc")
    assert [row["name"].split(" ")[0] for row in ordered] == ["Three", "Three", "Sixty", "Sixty", "Never", "Never"]
    assert ordered[0]["assigned_at"].startswith("2026-11-21T03:30:00") and ordered[-1]["assigned_at"] is None
