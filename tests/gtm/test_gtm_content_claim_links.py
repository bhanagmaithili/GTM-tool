"""Competitor claims library (A2-1, phase 3): a comparison page links competitor claims; approving it returns 409 while any linked claim is draft or expired (the Checker never blocks, this does); retired claims can't be linked."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from tests.gtm.test_gtm_client_facts import _marketer
from tests.gtm.test_gtm_competitor_claims import URL as CLAIMS
from tests.gtm.test_gtm_competitor_claims import _admin, _claim

PIECES = "/api/v2/content-pieces"


async def _approved_claim(api, mine, admin, **over):
    made = (await api.post(CLAIMS, headers=mine, json=_claim(**over))).json()
    assert (await api.post(f"{CLAIMS}/{made['id']}/approve", headers=admin)).status_code == 200
    return made["id"]


async def _in_review(api, mine, approver, claim_ids):
    made = await api.post(PIECES, headers=mine, json={"title": "Beacon vs Rival Co", "kind": "comparison_page", "body": "Comparison.", "approver_id": str(approver), "claim_ids": claim_ids})
    assert made.status_code == 201, made.text
    pid = made.json()["id"]
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 200
    return pid


async def test_a_comparison_page_cannot_be_approved_while_a_linked_claim_is_expired_or_a_draft(api, db_session):
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    _, admin = await _admin(db_session)
    good = await _approved_claim(api, mine, admin)
    stale = await _approved_claim(api, mine, admin, claim="Rival Co has no SSO")
    draft = (await api.post(CLAIMS, headers=mine, json=_claim(claim="Rival Co is slow"))).json()["id"]
    await db_session.execute(text("UPDATE competitor_claims SET expires_on = :d WHERE id = :id"), {"d": date.today() - timedelta(days=1), "id": stale})
    await db_session.commit()

    pid = await _in_review(api, mine, approver, [good, stale, draft])
    got = (await api.get(f"{PIECES}/{pid}", headers=mine)).json()
    assert {(c["id"], c["status"]) for c in got["claims"]} == {(good, "approved"), (stale, "expired"), (draft, "draft")}
    blocked = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert blocked.status_code == 409 and "has expired" in str(blocked.json()) and "isn't approved yet" in str(blocked.json())  # the first test: 409 while a linked claim is expired

    await api.post(f"{PIECES}/{pid}/send-back", headers=theirs, json={"body": "Fix the claims."})
    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"claim_ids": [good]})
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    done = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert done.status_code == 200 and done.json()["status"] == "approved"


async def test_a_claim_that_loses_its_approval_blocks_the_page_again_and_a_page_with_no_claims_is_unaffected(api, db_session):
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    _, admin = await _admin(db_session)
    claim = await _approved_claim(api, mine, admin)
    pid = await _in_review(api, mine, approver, [claim])
    await api.patch(f"{CLAIMS}/{claim}", headers=mine, json={"claim": "Rival Co charges per user"})  # wording changed: back to draft
    blocked = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert blocked.status_code == 409 and "isn't approved yet" in str(blocked.json())

    plain = await _in_review(api, mine, approver, [])
    assert (await api.post(f"{PIECES}/{plain}/approve", headers=theirs)).status_code == 200  # no claims linked: nothing to check


async def test_a_retired_or_missing_claim_cannot_be_linked_and_the_list_names_each_linked_claim(api, db_session):
    _, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    _, admin = await _admin(db_session)
    live = await _approved_claim(api, mine, admin)
    gone = await _approved_claim(api, mine, admin, claim="Rival Co is gone")
    await api.post(f"{CLAIMS}/{gone}/retire", headers=mine, json={})
    assert (await api.post(PIECES, headers=mine, json={"title": "P", "kind": "comparison_page", "claim_ids": [gone]})).status_code == 422
    assert (await api.post(PIECES, headers=mine, json={"title": "P", "kind": "comparison_page", "claim_ids": ["00000000-0000-0000-0000-000000000000"]})).status_code == 404
    pid = (await api.post(PIECES, headers=mine, json={"title": "P", "kind": "comparison_page", "claim_ids": [live], "approver_id": str(approver)})).json()["id"]
    listed = [p for p in (await api.get(f"{PIECES}?scope=all", headers=mine)).json() if p["id"] == pid][0]
    assert [(c["competitor"], c["claim"], c["status"]) for c in listed["claims"]] == [("Rival Co", "Rival Co charges per seat", "approved")]
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"claim_ids": [gone]})).status_code == 422
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"claim_ids": []})).json()["claims"] == []
