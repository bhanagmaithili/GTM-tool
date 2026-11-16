"""Competitor claims library (A2-1, phase 2): the Brief agent, Creators and the Checker receive approved, unexpired competitor claims (additive key beside approved_facts), expired ones separately,
and the run says when no competitor matched and all were sent. Studio is never called."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import text

from gtm.modules.competitor_claims import brief
from gtm.modules.content_sequences import pipeline
from tests.gtm.test_gtm_competitor_claims import SOURCE, URL, _admin, _claim
from tests.gtm.test_gtm_client_facts import _marketer

BASE = {"asset_type": "page", "channel": None, "program": None, "request_id": "r-1"}


async def _approved(api, mine, admin, **over):
    made = await api.post(URL, headers=mine, json=_claim(**over))
    assert made.status_code == 201, made.text
    assert (await api.post(f"{URL}/{made.json()['id']}/approve", headers=admin)).status_code == 200
    return made.json()["id"]


async def test_an_expired_or_draft_claim_is_not_in_the_payload_and_the_expired_one_goes_separately(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    live = await _approved(api, mine, admin)
    stale = await _approved(api, mine, admin, claim="Rival Co has no SSO")
    await api.post(URL, headers=mine, json=_claim(claim="Draft only"))  # a draft is never sent
    await db_session.execute(text("UPDATE competitor_claims SET expires_on = :d WHERE id = :id"), {"d": date.today() - timedelta(days=1), "id": stale})
    await db_session.commit()
    got = await pipeline.payload(db_session, None, theme="Comparison", notes=None, **BASE)
    assert [c["id"] for c in got["competitor_claims"]] == [live]
    assert set(got["competitor_claims"][0]) == {"id", "competitor", "claim", "source_url", "expires_on"} and got["competitor_claims"][0]["source_url"] == SOURCE
    assert [c["id"] for c in got["competitor_claims_expired"]] == [stale]  # the Checker flags a statement that matches it as EXPIRED
    assert all(e["type"] in {"approved_fact", "client_permission"} for e in got["source_library"])  # the three Studio lists keep their exact shapes: claims travel under their own key


async def test_a_run_that_names_a_competitor_gets_its_claims_else_all_approved_claims_with_a_note_capped_at_forty(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    rival = await _approved(api, mine, admin)
    other = await _approved(api, mine, admin, competitor="Other Ltd", claim="Other Ltd is slow")
    named = await pipeline.payload(db_session, None, theme="Beacon vs Rival Co", notes=None, **BASE)
    assert [c["id"] for c in named["competitor_claims"]] == [rival] and named["competitor_claims_note"] is None
    none = await pipeline.payload(db_session, None, theme="Pillar 1", notes=None, **BASE)
    assert {c["id"] for c in none["competitor_claims"]} == {rival, other} and none["competitor_claims_note"] == "no competitor claim matched: all approved claims sent"
    assert none["competitor_claims_truncated"] is False

    for n in range(45):  # more than the cap: newest first, at most 40, and it says so
        await _approved(api, mine, admin, competitor=f"Bulk {n}", claim=f"Bulk {n} is slow")
    many = await pipeline.payload(db_session, None, theme="Pillar 1", notes=None, **BASE)
    assert len(many["competitor_claims"]) == brief.CAP == 40 and many["competitor_claims_truncated"] is True


async def test_with_no_approved_claim_the_keys_are_present_and_empty_and_nothing_is_said(db_session):
    got = await pipeline.payload(db_session, None, theme="Pillar 1", notes=None, **BASE)
    assert (got["competitor_claims"], got["competitor_claims_expired"], got["competitor_claims_truncated"], got["competitor_claims_note"]) == ([], [], False, None)


async def test_the_claims_a_piece_links_win_over_the_competitor_the_words_name(api, db_session):
    from gtm.modules.content.models import ContentPieceRecord as Piece

    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    rival = await _approved(api, mine, admin)
    other = await _approved(api, mine, admin, competitor="Other Ltd", claim="Other Ltd is slow")
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Beacon vs Rival Co", "kind": "comparison_page", "claim_ids": [other]})
    piece = await db_session.get(Piece, uuid.UUID(made.json()["id"]))
    got = await pipeline.payload(db_session, piece, theme="Beacon vs Rival Co", notes=None, **BASE)
    assert [c["id"] for c in got["competitor_claims"]] == [other] and rival not in [c["id"] for c in got["competitor_claims"]] and got["competitor_claims_note"] is None
