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


def test_squash_and_name_forms_ignore_case_spaces_marks_and_company_endings():
    from gtm.modules.prospects.search import name_forms, squash

    assert squash("Work Force-Software, LLC") == "workforcesoftwarellc" and squash("SS&C") == "ssc"
    assert "workforcesoftware" in name_forms("Workforce Software, LLC") and "workforcesoftwarellc" in name_forms("workforce software")
    assert "ptc" in name_forms("PTC") and name_forms("Co")[0] == "co"  # a name that is only an ending isn't cut to nothing


async def test_exact_takes_account_names_not_words_in_titles_and_says_what_each_name_found(api, db_session):
    rep = await make_user(db_session, role="sdr", name="Exact Rep")
    token = bearer(token_for(rep, "sdr"))
    pros = await make_account(db_session, name="PROS", domain="pros.com")
    work = await make_account(db_session, name="Workforce Software, LLC", domain="workforcesoftware.com")
    other = await make_account(db_session, name="Elsewhere", domain="elsewhere.com")
    at_pros = await make_prospect(db_session, pros, first_name="Pia", last_name="Pros", sdr_id=rep, email="pia@pros.com", title="VP Sales")
    at_work = await make_prospect(db_session, work, first_name="Wes", last_name="Work", sdr_id=rep, email="wes@w.test", title="CEO")
    stray = await make_prospect(db_session, other, first_name="Sam", last_name="Stray", sdr_id=rep, email="sam@e.test", title="Head of Prospecting")
    await db_session.commit()

    async def found(**params) -> set[str]:
        response = await api.get("/api/v2/prospects", params={"limit": 100, **params}, headers=token)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    typed = "pros, work force software, Nonesuch Ltd"
    assert str(stray) in await found(q=typed)  # the broad search brings in a title that only contains "pros"
    assert await found(q=typed, exact="true") == {str(at_pros), str(at_work)}
    assert await found(q="PROS, wes work, sam@e.test", exact="true") == {str(at_pros), str(at_work), str(stray)}  # a person's full name and an email still work
    terms = (await api.get("/api/v2/prospects/search-terms", params={"q": typed}, headers=token)).json()
    assert terms == [
        {"term": "pros", "accounts": 1, "people": 1},
        {"term": "work force software", "accounts": 1, "people": 1},
        {"term": "Nonesuch Ltd", "accounts": 0, "people": 0},
    ]
    assert (await api.get("/api/v2/prospects/search-terms", params={"q": "pros"}, headers=token)).json() == []
