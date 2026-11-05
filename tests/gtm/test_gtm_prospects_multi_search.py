"""The Prospects search takes several accounts at once (Rakesh, 5 Nov): comma, semicolon or new line; the result is the union."""
from __future__ import annotations

import pytest

from gtm.modules.prospects.search import terms_of
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


@pytest.mark.parametrize(
    ("typed", "terms"),
    [("LabVantage", ["LabVantage"]), ("LabVantage, Coupa;Docebo\nSure Co", ["LabVantage", "Coupa", "Docebo", "Sure Co"]), (" a ,, a , b ", ["a", "b"]), ("", []), (",;\n", [])],
)
def test_terms_split_on_commas_semicolons_and_new_lines_and_keep_a_names_spaces(typed, terms):
    assert terms_of(typed) == terms


async def test_several_accounts_are_the_union_and_every_view_follows_it(api, db_session):
    rep = await make_user(db_session, role="sdr", name="Multi Rep")
    token = bearer(token_for(rep, "sdr"))
    names = ("LabVantage", "Coupa", "Docebo", "Intelex", "Entrata", "Elsewhere")
    ids = {}
    for name in names:
        account = await make_account(db_session, name=name, domain=f"{name.lower()}.com")
        ids[name] = await make_prospect(db_session, account, first_name=name[:3], last_name="Person", sdr_id=rep, email=f"x@{name.lower()}.test")
    await db_session.commit()

    async def found(**params) -> set[str]:
        response = await api.get("/api/v2/prospects", params={"limit": 100, **params}, headers=token)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    typed = "LabVantage, Coupa; Docebo\nIntelex,Entrata"
    expected = {str(ids[n]) for n in names[:5]}
    assert await found(q=typed) == expected and str(ids["Elsewhere"]) not in expected
    assert await found(q=typed, mine="true") == expected  # a view narrows the same result
    assert await found(q="LabVantage") == {str(ids["LabVantage"])}
    assert await found(q="coupa.com, docebo.com") == {str(ids["Coupa"]), str(ids["Docebo"])}  # by domain too
    summary = (await api.get("/api/v2/prospects/summary", params={"q": typed}, headers=token)).json()
    assert summary["total"] == 5
    for sort in ("touched_asc", "name_asc", "recent"):
        listed = (await api.get("/api/v2/prospects", params={"q": typed, "sort": sort, "limit": 100}, headers=token)).json()
        assert {item["id"] for item in listed["items"]} == expected and listed["total"] == 5
