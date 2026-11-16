"""Approved facts (P-27): the CSV import. Check first, apply the same file, never overwrite a fact that exists, report bad rows, Marketing only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer

HEAD = "ID,Customer,Final wording,Named/Anonymised,Source URL\n"
GOOD = (
    HEAD
    + f"S-01,Darwinbox Digital,Went live in 6 weeks,Named,{SOURCE}/1\n"
    + f"S-02,Keka,Cut setup from 10 to 4 weeks,Anonymised,{SOURCE}/2\n"
    + "S-03,Keka,Keka saved 30 hours a week,Anonymised,\n"
    + f",Abrigo,Handled 3x the projects,Named,{SOURCE}/4\n"
)


def _file(body: str):
    return {"file": ("facts.csv", body.encode(), "text/csv")}


async def _count(db_session) -> int:
    return (await db_session.execute(text("SELECT count(*) FROM client_facts"))).scalar_one()


async def test_the_check_writes_nothing_and_says_what_each_row_would_do(api, db_session):
    _, mine = await _marketer(db_session)
    await make_account(db_session, name="Darwinbox Digital")
    got = await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(GOOD))
    assert got.status_code == 200, got.text
    body = got.json()
    assert (body["applied"], body["total"], body["create"], body["invalid"]) == (False, 4, 4, 0) and len(body["file_sha"]) == 64
    resolved = {r["external_id"]: r["resolved"] for r in body["rows"]}
    assert resolved["S-01"] == "account" and resolved["S-02"] == "typed name"  # Darwinbox is an account in the CRM, Keka is only a name
    warned = [r["external_id"] for r in body["rows"] if r["warning"]]
    assert warned == ["S-03"]  # anonymised, but the wording still says Keka
    assert await _count(db_session) == 0


async def test_apply_needs_the_check_of_the_same_file_and_creates_drafts_only(api, db_session):
    _, mine = await _marketer(db_session)
    account = await make_account(db_session, name="Darwinbox Digital")
    sha = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(GOOD))).json()["file_sha"]
    assert (await api.post(f"{URL}/import/apply", headers=mine, files=_file(GOOD))).status_code == 409  # no check sent
    assert (await api.post(f"{URL}/import/apply", headers=mine, files=_file(GOOD + "S-09,X,y,Named,\n"), data={"confirm_sha": sha})).status_code == 409  # a different file
    assert await _count(db_session) == 0

    done = await api.post(f"{URL}/import/apply", headers=mine, files=_file(GOOD), data={"confirm_sha": sha})
    assert done.status_code == 201, done.text
    assert (done.json()["applied"], done.json()["create"]) == (True, 4)
    facts = {f["external_id"]: f for f in (await api.get(URL, headers=mine)).json()}
    assert len(facts) == 4
    first = facts["S-01"]
    assert (first["status"], first["usable"], first["named"], first["account"]["id"]) == ("draft", False, True, str(account))  # a draft: someone else approves it
    assert facts["S-02"]["account"] is None and facts["S-02"]["customer"] == "Keka" and facts["S-02"]["named"] is False


async def test_an_import_never_overwrites_a_fact_that_exists_and_lists_bad_rows(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Darwinbox Digital")
    mine_first = (await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Went live in 6 weeks", "value": "6 weeks", "source_url": SOURCE})).json()["id"]
    assert (await api.post(f"{URL}/{mine_first}/approve", headers=theirs)).status_code == 200
    body = HEAD + (
        f"S-01,Darwinbox Digital,  went live  in 6 weeks ,Anonymised,{SOURCE}/x\n"  # the same wording for the same customer, in another case
        f"S-02,Keka,Cut setup to 4 weeks,Named,{SOURCE}/2\n"
        f"S-02,Keka,Another wording,Named,{SOURCE}/3\n"  # the same ID again in the file
        f"S-04,Keka,Cut setup to 4 weeks,Named,{SOURCE}/2\n"  # the same wording again in the file
        "S-05,,No customer,Named,\n"
        "S-06,Keka,No naming given,,\n"
        "S-07,Keka,Bad source,Named,not-a-link\n"
        "S-08,Keka,Weird kind,Named,,\n"
    )
    sha = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(body))).json()
    actions = {r["external_id"] + str(r["line"]): r["action"] for r in sha["rows"]}
    assert actions == {"S-012": "skip_exists", "S-023": "create", "S-024": "skip_duplicate", "S-045": "skip_duplicate", "S-056": "invalid", "S-067": "invalid", "S-078": "invalid", "S-089": "create"}
    assert (sha["create"], sha["skip_exists"], sha["skip_duplicate"], sha["invalid"]) == (2, 1, 2, 3)
    assert all(r["reason"] for r in sha["rows"] if r["action"] != "create")

    await api.post(f"{URL}/import/apply", headers=mine, files=_file(body), data={"confirm_sha": sha["file_sha"]})
    untouched = (await api.get(f"{URL}/{mine_first}", headers=mine)).json()
    assert (untouched["status"], untouched["named"], untouched["source_url"], untouched["usable"]) == ("approved", True, SOURCE, True)
    assert await _count(db_session) == 3  # the one that was there, plus the two new ones

    again = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(body))).json()
    assert (again["create"], again["skip_exists"], again["invalid"]) == (0, 5, 3)  # a second run changes nothing


async def test_a_file_without_the_needed_columns_is_refused_with_the_names(api, db_session):
    _, mine = await _marketer(db_session)
    bad = await api.post(f"{URL}/import/dry-run", headers=mine, files=_file("ID,Customer\nS-1,Keka\n"))
    assert bad.status_code == 422 and "final wording" in bad.json()["detail"] and "named/anonymised" in bad.json()["detail"]
    assert (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(HEAD))).status_code == 422  # no rows


async def test_nobody_outside_marketing_can_import_facts_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.post(f"{URL}/import/dry-run", headers=headers, files=_file(GOOD)), await api.post(f"{URL}/import/apply", headers=headers, files=_file(GOOD), data={"confirm_sha": "x"})]
            assert [c.status_code for c in calls] == [403, 403], (role, headers.get(workspace.HEADER))
    assert await _count(db_session) == 0
