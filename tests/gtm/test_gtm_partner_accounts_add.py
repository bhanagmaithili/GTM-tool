"""Partner accounts added by hand or from a file, and the list as CSV: the company is found by its domain or made, the owners and tags are checked first."""
from __future__ import annotations

import csv
import io

import pytest
from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for

pytestmark = pytest.mark.asyncio


async def _team(session):
    shahruk = await make_user(session, role="ae", name="Shahruk", email="shahruk@beacon.test")
    anandraj = await make_user(session, role="ae", name="Anandraj", email="anandraj@beacon.test")
    sales_rep = await make_user(session, role="ae", name="Sales Rep", email="rep@beacon.test")
    for who in (shahruk, anandraj):
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": who})
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'export_data', false)"), {"id": anandraj})
    return shahruk, anandraj, sales_rep


def _headers(user) -> dict:
    return {**bearer(token_for(user, "ae")), workspace.HEADER: "partner"}


async def test_adding_a_partner_account_makes_the_company_and_its_row_and_refuses_a_second(api, db_session):
    shahruk, anandraj, sales_rep = await _team(db_session)
    await db_session.commit()
    body = {"name": "Infosys", "domain": "https://www.Infosys.com/about", "ae_id": str(shahruk), "partner_types": ["GSI"], "tier": "A"}
    made = await api.post("/api/v2/partner-accounts", headers=_headers(shahruk), json=body)
    assert made.status_code == 201, made.text
    assert (made.json()["name"], made.json()["domain"], made.json()["ae"]["name"], made.json()["partner_types"], made.json()["tier"]) == ("Infosys", "infosys.com", "Shahruk", ["GSI"], "A")
    assert (await api.post("/api/v2/partner-accounts", headers=_headers(shahruk), json=body)).status_code == 422
    assert [row["name"] for row in (await api.get("/api/v2/partner-accounts", headers=_headers(shahruk))).json()["items"]] == ["Infosys"]
    # An owner outside Partnerships, or a tag not on its list, is refused and makes nothing.
    outside = await api.post("/api/v2/partner-accounts", headers=_headers(shahruk), json={"name": "Wipro", "domain": "wipro.com", "ae_id": str(sales_rep)})
    assert outside.status_code == 422 and "partnerships team" in outside.text
    assert (await api.post("/api/v2/partner-accounts", headers=_headers(shahruk), json={"name": "Wipro", "domain": "wipro.com", "ae_id": str(anandraj), "tier": "Z"})).status_code == 422
    assert (await db_session.execute(text("SELECT count(*) FROM companies WHERE domain = 'wipro.com'"))).scalar() == 0


async def test_a_company_the_crm_already_has_becomes_a_partner_account_without_a_second_company(api, db_session):
    shahruk, _, _ = await _team(db_session)
    existing = await make_account(db_session, name="Cognizant", domain="cognizant.com")
    await db_session.commit()
    made = await api.post("/api/v2/partner-accounts", headers=_headers(shahruk), json={"name": "Cognizant Technology", "domain": "cognizant.com", "ae_id": str(shahruk)})
    assert made.status_code == 201 and made.json()["id"] == str(existing)
    assert (await db_session.execute(text("SELECT count(*) FROM companies WHERE domain = 'cognizant.com'"))).scalar() == 1


async def test_importing_a_file_makes_each_good_row_and_names_each_refused_one(api, db_session):
    shahruk, _, _ = await _team(db_session)
    await db_session.commit()
    file = (
        "Account,Domain,Partner AE,Partner type,Platforms,Tier\n"
        "Accenture,accenture.com,shahruk@beacon.test,GSI,,A\n"
        "Capgemini,capgemini.com,nobody@beacon.test,GSI,,B\n"
        "Accenture again,accenture.com,shahruk@beacon.test,GSI,,A\n"
        "Deloitte,deloitte.com,shahruk@beacon.test,Not a type,,\n"
    )
    done = await api.post("/api/v2/partner-accounts/import", headers=_headers(shahruk), files={"file": ("partners.csv", file.encode(), "text/csv")})
    assert done.status_code == 200, done.text
    result = done.json()
    assert (result["created"], result["already"]) == (1, 1)
    assert [(row["row"], row["name"]) for row in result["refused"]] == [(3, "Capgemini"), (5, "Deloitte")]
    assert "isn't a user here" in result["refused"][0]["reason"] and "isn't on the list" in result["refused"][1]["reason"]
    assert (await api.post("/api/v2/partner-accounts/import", headers=_headers(shahruk), files={"file": ("empty.csv", b"", "text/csv")})).status_code == 422


async def test_the_export_is_the_filtered_list_and_needs_export_lists(api, db_session):
    shahruk, anandraj, _ = await _team(db_session)
    await db_session.commit()
    for name, domain, tier in (("Alpha", "alpha.com", "A"), ("Beta", "beta.com", "B")):
        await api.post("/api/v2/partner-accounts", headers=_headers(shahruk), json={"name": name, "domain": domain, "ae_id": str(shahruk), "tier": tier})
    everyone = await api.get("/api/v2/partner-accounts/export", headers=_headers(shahruk))
    rows = list(csv.reader(io.StringIO(everyone.text.lstrip("﻿"))))
    assert everyone.status_code == 200 and everyone.headers["content-disposition"].startswith("attachment") and [r[1] for r in rows[1:]] == ["Alpha", "Beta"]
    only_a = await api.get("/api/v2/partner-accounts/export", params={"tier": "A"}, headers=_headers(shahruk))
    assert [r[1] for r in list(csv.reader(io.StringIO(only_a.text.lstrip("﻿"))))[1:]] == ["Alpha"]
    assert (await api.get("/api/v2/partner-accounts/export", headers=_headers(anandraj))).status_code == 403
