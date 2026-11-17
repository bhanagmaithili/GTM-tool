"""Approved facts: a source is shown as a link and sent to Studio, so only web links (http/https) are accepted: never javascript: or data:."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.client_facts.schemas import web_link
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer
from tests.gtm.test_gtm_client_facts_import import HEAD, _count, _file

BAD = ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<b>x</b>", "ftp://files.example/x", "example.com/page", "https://", "https://a b")


def test_only_web_links_count_as_a_link():
    assert web_link(" https://example.com/a ") == "https://example.com/a" and web_link("HTTP://example.com") == "HTTP://example.com"
    assert all(web_link(value) is None for value in (*BAD, None, "", "  "))


async def test_a_fact_cannot_be_made_or_changed_with_a_source_that_is_not_a_web_link(api, db_session):
    _, mine = await _marketer(db_session)
    account = await make_account(db_session, name="Darwinbox Digital")
    for bad in BAD:
        refused = await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Went live in 6 weeks", "source_url": bad})
        assert refused.status_code == 422 and "http://" in refused.text, (bad, refused.text)
    made = await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Went live in 6 weeks", "value": "6 weeks", "source_url": SOURCE})
    assert made.status_code == 201, made.text
    fid = made.json()["id"]
    for bad in BAD:
        assert (await api.patch(f"{URL}/{fid}", headers=mine, json={"source_url": bad})).status_code == 422
    assert (await api.patch(f"{URL}/{fid}", headers=mine, json={"source_url": ""})).status_code == 200  # empty clears it
    assert (await api.get(f"{URL}/{fid}", headers=mine)).json()["source_url"] in (None, "")


async def test_the_import_refuses_a_row_whose_source_is_not_a_web_link_and_says_why(api, db_session):
    _, mine = await _marketer(db_session)
    await make_account(db_session, name="Darwinbox Digital")
    body = HEAD + "S-01,Darwinbox Digital,Went live in 6 weeks,Named,javascript:alert(1)\nS-02,Darwinbox Digital,Cut setup to 4 weeks,Named,https://example.com/two\n"
    got = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(body))).json()
    by_id = {r["external_id"]: r for r in got["rows"]}
    assert (by_id["S-01"]["action"], by_id["S-02"]["action"]) == ("invalid", "create")
    assert "http://" in by_id["S-01"]["reason"]  # reported with the reason, not dropped
    await api.post(f"{URL}/import/apply", headers=mine, files=_file(body), data={"confirm_sha": got["file_sha"]})
    assert await _count(db_session) == 1


async def test_a_stored_non_web_source_does_not_break_and_is_never_sent_or_approved(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Darwinbox Digital")
    fid = (await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Went live in 6 weeks", "value": "6 weeks", "source_url": SOURCE})).json()["id"]
    await db_session.execute(text("UPDATE client_facts SET source_url = 'javascript:alert(1)' WHERE id = :i"), {"i": fid})  # stored before the check existed
    await db_session.commit()
    assert (await api.get(f"{URL}/{fid}", headers=mine)).status_code == 200  # still readable
    refused = await api.post(f"{URL}/{fid}/approve", headers=theirs)
    assert refused.status_code == 422 and "web link" in refused.text
    studio = (await api.get(f"{URL}/for-studio?account_id={account}&confirmed_only=false", headers=mine)).json()
    assert [f["source_url"] for f in studio["facts"]] == [None]  # never sent
