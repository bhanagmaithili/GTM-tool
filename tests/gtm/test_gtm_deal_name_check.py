"""A deal whose name shows no trace of its account gets flagged, on any deal, until someone changes it or says it's right."""
from __future__ import annotations

import pytest

from gtm.modules.deals.name_check import confirmation_of, name_fits_account, needs_a_look
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


@pytest.mark.parametrize(
    ("name", "account"),
    [
        ("Acme", "Acme"),
        ("Acme - Beacon", "Acme"),
        ("Acme | Support | 80K", "Acme"),
        ("Acme (Phase 2)", "Acme"),
        ("Acme", "Acme Holdings Inc"),
        ("Acme Software", "Acme Labs"),
        ("acme-widgets", "Acme Widgets"),
        ("A.C. Widgets", "A.C. Widgets"),
        ("Acmewidgets", "Acme Widgets"),
        ("Acme Widgets", "AcmeWidgets"),
        ("Makoit Lab", "Mako IT Lab"),
        ("acmewidgets", "acmewidgets.com"),
        ("Acme 2", "Acme-EU/UK"),
        ("Acmee", "Acme"),
        ("Cloudfarer", "Cloudfrarer"),
        ("NWSG", "Northwind Sugar"),
        ("Northwind - Jane Doe", "Northwind"),
        ("Acme", ""),
        ("", "Acme"),
        ("Beacon", "Software Inc"),
    ],
)
def test_a_name_that_shows_its_account_fits(name, account):
    assert name_fits_account(name, account)


@pytest.mark.parametrize(
    ("name", "account"),
    [
        ("globex", "Initech"),
        ("Globex - Beacon", "Initech"),
        ("Jane Doe", "Initech"),
        ("Widgets HR", "Initech"),
        ("Hooli Software", "Initech Software"),
        ("GLBX", "Initech"),
    ],
)
def test_a_name_with_no_trace_of_its_account_does_not(name, account):
    assert not name_fits_account(name, account)


def test_saying_its_right_lasts_until_the_name_or_the_account_changes():
    account = "00000000-0000-0000-0000-000000000001"
    other = "00000000-0000-0000-0000-000000000002"
    said = confirmation_of("Globex", account)
    assert not needs_a_look("Globex", "Initech", account, said)
    assert not needs_a_look(" globex ", "Initech", account, said)
    assert needs_a_look("Hooli", "Initech", account, said)
    assert needs_a_look("Globex", "Initech", other, said)
    assert not needs_a_look("Globex", None, None, None)


async def test_flagged_on_the_deal_and_the_list_until_someone_says_its_right(db_session, api):
    user = await make_user(db_session, role="ae")
    initech = await make_account(db_session, name="Initech", domain="initech.example")
    odd = await make_deal(db_session, initech, name="globex", stage="demo_done")
    fine = await make_deal(db_session, initech, name="Initech - Beacon", stage="demo_done")
    await db_session.commit()
    headers = bearer(token_for(user, role="ae"))

    assert (await api.get(f"/api/v2/deals/{odd}", headers=headers)).json()["name_mismatch"] is True
    assert (await api.get(f"/api/v2/deals/{fine}", headers=headers)).json()["name_mismatch"] is False
    listed = await api.get("/api/v2/deals", params={"name_mismatch": True}, headers=headers)
    assert [item["id"] for item in listed.json()["items"]] == [str(odd)]

    said = await api.put(f"/api/v2/deals/{odd}/name-is-right", headers=headers)
    assert said.status_code == 200 and said.json()["name_mismatch"] is False
    assert (await api.get("/api/v2/deals", params={"name_mismatch": True}, headers=headers)).json()["items"] == []


async def test_saying_its_right_needs_a_real_deal_and_a_person(db_session, api):
    user = await make_user(db_session, role="ae")
    await db_session.commit()
    missing = "00000000-0000-0000-0000-00000000000f"
    assert (await api.put(f"/api/v2/deals/{missing}/name-is-right", headers=bearer(token_for(user, role="ae")))).status_code == 404
    assert (await api.put(f"/api/v2/deals/{missing}/name-is-right")).status_code == 401
