"""Competitor claims library: fixes from the Sourcing cross-review (17 Nov): a source is only ever a web link, an end date is never before the day seen, the Brief sends only the claims a piece links,
a claim that expired after approval is not sent to the website, the CSV import is safe to submit twice and compares IDs without regard to case, a re-draft never keeps an older Checker verdict."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import text

from gtm.modules.competitor_claims import brief
from gtm.modules.competitor_claims.models import CompetitorClaimRecord
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import checker, pipeline
from tests.gtm.test_gtm_client_facts import _marketer
from tests.gtm.test_gtm_competitor_claims import SOURCE, URL, _admin, _claim
from tests.gtm.test_gtm_competitor_claims_import import HEAD, _count, _file
from tests.gtm.test_gtm_competitor_claims_payload import BASE, _approved
from tests.gtm.test_gtm_content_publish_flow import BASE as PIECES
from tests.gtm.test_gtm_content_publish_flow import _ready_page
from tests.gtm.test_gtm_content_publish_studio import _no_events, _slot


async def test_a_source_must_be_a_web_link_on_create_and_change_and_empty_clears_it(api, db_session):
    _, mine = await _marketer(db_session)
    for bad in ("javascript:alert(1)", "data:text/html,x", "ftp://x.example/a", "rival.example/pricing", "https://"):
        assert (await api.post(URL, headers=mine, json=_claim(source_url=bad))).status_code == 422, bad
    made = await api.post(URL, headers=mine, json=_claim(source_url="HTTPS://Rival.example/pricing"))
    assert made.status_code == 201, made.text
    claim_id = made.json()["id"]
    assert (await api.patch(f"{URL}/{claim_id}", headers=mine, json={"source_url": "javascript:alert(1)"})).status_code == 422
    assert (await api.patch(f"{URL}/{claim_id}", headers=mine, json={"source_url": "https://rival.example/new"})).status_code == 200
    cleared = await api.patch(f"{URL}/{claim_id}", headers=mine, json={"source_url": ""})
    assert cleared.status_code == 200 and cleared.json()["source_url"] is None


async def test_an_end_date_before_the_day_seen_is_refused_on_create_change_and_import(api, db_session):
    _, mine = await _marketer(db_session)
    assert (await api.post(URL, headers=mine, json=_claim(seen_on="2026-11-17", expires_on="2026-11-01"))).status_code == 422
    made = (await api.post(URL, headers=mine, json=_claim(seen_on="2026-11-17"))).json()
    assert (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"expires_on": "2026-11-01"})).status_code == 422
    csv = HEAD + f"C-01,Rival Co,Rival Co charges per seat,{SOURCE},2026-11-17,2026-11-01\n"
    got = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(csv))).json()
    assert (got["invalid"], got["create"]) == (1, 0) and "before the day it was seen" in got["rows"][0]["reason"]


async def test_a_source_that_is_not_a_web_link_never_goes_to_studio_even_if_one_was_stored(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    claim_id = await _approved(api, mine, admin)
    await db_session.execute(text("UPDATE competitor_claims SET source_url = 'javascript:alert(1)' WHERE id = :id"), {"id": claim_id})
    await db_session.commit()
    got = await pipeline.payload(db_session, None, theme="Comparison", notes=None, **BASE)
    assert got["competitor_claims"][0]["source_url"] is None


async def test_a_piece_that_links_claims_gets_only_those_even_when_none_is_usable_now(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    wanted = await _approved(api, mine, admin)
    other = await _approved(api, mine, admin, competitor="Other Ltd", claim="Other Ltd is slow")
    await db_session.execute(text("UPDATE competitor_claims SET expires_on = :d WHERE id = :id"), {"d": date.today() - timedelta(days=1), "id": wanted})
    await db_session.commit()
    got = await brief.for_brief(db_session, "Pillar 1", [uuid.UUID(wanted)])
    assert got.claims == [] and got.note == brief.LINKED_UNUSABLE  # never another competitor's claim on a page about this one
    assert [c["id"] for c in got.expired] == [wanted]
    assert other  # the other claim is approved and live: it is simply not this piece's


async def test_the_list_filter_treats_percent_and_underscore_as_letters(api, db_session):
    _, mine = await _marketer(db_session)
    await api.post(URL, headers=mine, json=_claim())
    assert (await api.get(URL, headers=mine, params={"competitor": "%"})).json() == []
    assert (await api.get(URL, headers=mine, params={"competitor": "Rival_Co"})).json() == []
    assert len((await api.get(URL, headers=mine, params={"competitor": "rival co"})).json()) == 1


async def test_the_import_compares_ids_without_case_lets_a_retired_wording_come_back_and_a_second_submit_creates_nothing(api, db_session):
    _, mine = await _marketer(db_session)
    csv = HEAD + f"C-01,Rival Co,Rival Co charges per seat,{SOURCE}/1,2026-11-17,\n"
    sha = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(csv))).json()["file_sha"]
    assert (await api.post(f"{URL}/import/apply", headers=mine, files=_file(csv), data={"confirm_sha": sha})).status_code == 201
    again = await api.post(f"{URL}/import/apply", headers=mine, files=_file(csv), data={"confirm_sha": sha})  # the same file submitted twice
    assert again.status_code == 201 and again.json()["create"] == 0 and again.json()["skip_exists"] == 1
    assert await _count(db_session) == 1

    lower = HEAD + f"c-01,Other wording,Rival Co has no API,{SOURCE}/2,2026-11-17,\n"
    got = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(lower))).json()
    assert got["rows"][0]["action"] == "skip_exists" and "ID" in got["rows"][0]["reason"]  # C-01 and c-01 are the same ID

    claim_id = (await api.get(URL, headers=mine)).json()[0]["id"]
    assert (await api.post(f"{URL}/{claim_id}/retire", headers=mine, json={})).status_code == 200
    renew = HEAD + f",Rival Co,Rival Co charges per seat,{SOURCE}/3,2026-11-17,\n"
    assert (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(renew))).json()["rows"][0]["action"] == "create"  # a retired claim is replaced by a new one


async def test_a_claim_that_expired_after_the_page_was_approved_is_not_sent_to_the_website(api, db_session, monkeypatch):
    await _no_events(monkeypatch)
    await _slot(db_session)
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    claim_id = await _approved(api, mine, admin)
    pid, _, page_headers, row = await _ready_page(api, db_session)
    row.claim_ids = [claim_id]
    await db_session.flush()
    await db_session.execute(text("UPDATE competitor_claims SET expires_on = :d WHERE id = :id"), {"d": date.today() - timedelta(days=1), "id": claim_id})
    await db_session.commit()
    blocked = await api.post(f"{PIECES}/{pid}/publish", headers=page_headers)
    assert blocked.status_code == 409 and "has expired" in blocked.text
    await db_session.refresh(row)
    assert row.publish_state in (None, "none")


def test_a_replaced_body_never_keeps_an_older_verdict_but_a_plain_answer_without_one_changes_nothing():
    piece = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="t", body="b")
    checker.apply(piece, checker.parse({"check": {"verdict": "fail", "issues": [{"rule": "r", "excerpt": "e", "severity": "high"}]}}), datetime(2026, 11, 17, 1))
    checker.apply(piece, None, datetime(2026, 11, 17, 2))  # no check, body not replaced: nothing changes
    assert piece.check_verdict == "fail"
    checker.apply(piece, None, datetime(2026, 11, 17, 3), replaced=True)  # a re-draft whose answer has no check
    assert (piece.check_verdict, piece.check_issues, piece.check_raw, piece.check_at) == (None, [], None, None)
    checker.apply(piece, checker.parse({"check": {"verdict": "pass", "issues": []}}), datetime(2026, 11, 17, 4), replaced=True)
    assert piece.check_verdict == "pass"


def test_the_claim_model_still_has_the_fields_these_tests_use():
    assert {"source_url", "expires_on", "seen_on", "external_id", "status"} <= set(CompetitorClaimRecord.__table__.columns.keys())
