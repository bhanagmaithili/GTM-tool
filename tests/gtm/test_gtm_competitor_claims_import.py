"""Competitor claims library (A2-1, phase 5): the CSV import. Check first, apply the same file, never overwrite a claim that exists, report bad rows, nothing sends, Marketing only."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_client_facts import _marketer
from tests.gtm.test_gtm_competitor_claims import SOURCE, URL, _admin, _claim

LATER = (date.today() + timedelta(days=120)).isoformat()  # relative to today, never a fixed calendar date
HEAD = "ID,Competitor,Claim,Source URL,Date seen,Expires\n"
GOOD = HEAD + f"C-01,Rival Co,Rival Co charges per seat,{SOURCE}/1,2026-11-17,\nC-02,Other Ltd,Other Ltd has no API,{SOURCE}/2,2026-11-01,{LATER}\n,Third Inc,Third Inc is slow,,,\n"


def _file(body: str):
    return {"file": ("claims.csv", body.encode(), "text/csv")}


async def _count(db_session) -> int:
    return (await db_session.execute(text("SELECT count(*) FROM competitor_claims"))).scalar_one()


async def test_the_check_writes_nothing_and_says_what_each_row_would_do(api, db_session):
    _, mine = await _marketer(db_session)
    got = await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(GOOD))
    assert got.status_code == 200, got.text
    body = got.json()
    assert (body["applied"], body["total"], body["create"], body["invalid"]) == (False, 3, 3, 0) and len(body["file_sha"]) == 64
    assert await _count(db_session) == 0


async def test_apply_needs_the_check_of_the_same_file_and_creates_drafts_with_the_default_end_date(api, db_session):
    _, mine = await _marketer(db_session)
    sha = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(GOOD))).json()["file_sha"]
    assert (await api.post(f"{URL}/import/apply", headers=mine, files=_file(GOOD))).status_code == 409  # no check sent
    assert (await api.post(f"{URL}/import/apply", headers=mine, files=_file(GOOD + "C-09,X,y,,,\n"), data={"confirm_sha": sha})).status_code == 409  # a different file
    assert await _count(db_session) == 0

    done = await api.post(f"{URL}/import/apply", headers=mine, files=_file(GOOD), data={"confirm_sha": sha})
    assert done.status_code == 201, done.text
    assert (done.json()["applied"], done.json()["create"]) == (True, 3)
    claims = {c["external_id"]: c for c in (await api.get(URL, headers=mine)).json()}
    assert len(claims) == 3 and None in claims
    first, second = claims["C-01"], claims["C-02"]
    assert (first["status"], first["usable"], first["expires_on"]) == ("draft", False, "2027-05-17")  # a draft; six months after 17 Nov 2026
    assert second["expires_on"] == LATER and second["seen_on"] == "2026-11-01"
    assert (await api.get(f"{URL}/{first['id']}", headers=mine)).json()["events"][0]["kind"] == "created"


async def test_an_import_never_overwrites_a_claim_that_exists_and_lists_bad_rows(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    first = (await api.post(URL, headers=mine, json=_claim())).json()["id"]
    assert (await api.post(f"{URL}/{first}/approve", headers=admin)).status_code == 200
    body = HEAD + (
        f"C-01,rival co,  rival co charges   per seat ,{SOURCE}/x,,\n"  # the same wording for the same competitor, in another case
        f"C-02,Other Ltd,Other Ltd has no API,{SOURCE}/2,,\n"
        f"C-02,Other Ltd,Another wording,{SOURCE}/3,,\n"  # the same ID again in the file
        f"C-04,Other Ltd,Other Ltd has no API,{SOURCE}/2,,\n"  # the same wording again in the file
        "C-05,,No competitor,,,\n"
        "C-06,Other Ltd,Bad source,not-a-link,,\n"
        "C-07,Other Ltd,Bad date,,17/11/2026,\n"
        "C-08,Other Ltd,Bad expiry,,,tomorrow\n"
        "C-09,Other Ltd,Already past,,2020-01-01,\n"
    )
    checked = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(body))).json()
    by_line = {r["line"]: r for r in checked["rows"]}
    assert [by_line[n]["action"] for n in range(2, 11)] == ["skip_exists", "create", "skip_duplicate", "skip_duplicate", "invalid", "invalid", "invalid", "invalid", "create"]
    assert all(r["reason"] for r in checked["rows"] if r["action"] not in ("create",))
    assert "already passed" in (by_line[10]["warning"] or "")  # created, but its end date is past: change it before approving
    assert (checked["create"], checked["skip_exists"], checked["skip_duplicate"], checked["invalid"]) == (2, 1, 2, 4)

    await api.post(f"{URL}/import/apply", headers=mine, files=_file(body), data={"confirm_sha": checked["file_sha"]})
    untouched = (await api.get(f"{URL}/{first}", headers=mine)).json()
    assert (untouched["status"], untouched["source_url"], untouched["usable"]) == ("approved", "https://competitor.example/pricing", True)
    assert await _count(db_session) == 3  # the one that was there, plus the two new ones

    again = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(body))).json()
    assert (again["create"], again["skip_exists"], again["invalid"]) == (0, 5, 4)  # a second run changes nothing


async def test_a_file_without_the_needed_columns_is_refused_with_the_names(api, db_session):
    _, mine = await _marketer(db_session)
    bad = await api.post(f"{URL}/import/dry-run", headers=mine, files=_file("ID,Source URL\nC-1,https://x.example\n"))
    assert bad.status_code == 422 and "competitor" in bad.json()["detail"] and "claim" in bad.json()["detail"]
    assert (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(HEAD))).status_code == 422  # no rows


async def test_nobody_outside_marketing_can_import_claims_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.post(f"{URL}/import/dry-run", headers=headers, files=_file(GOOD)), await api.post(f"{URL}/import/apply", headers=headers, files=_file(GOOD), data={"confirm_sha": "x"})]
            assert [c.status_code for c in calls] == [403, 403], (role, headers.get(workspace.HEADER))
    assert await _count(db_session) == 0
