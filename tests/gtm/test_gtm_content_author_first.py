"""Pillar pages P0: an agent's page draft lands with its AUTHOR first (a draft, theirs) behind an OFF switch; Send for review starts the Page chain (SEO check, then head). Off, the draft goes
straight to its approver exactly as before. Studio is never called: runs are queued and finished by hand."""
from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content_sequences import agent, runner
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import BASE, STEPS, _marketer, _on, _slots, _the_run

PIECES = "/api/v2/content-pieces"
SETTINGS = "/api/v2/content-pieces/settings"
ANSWER = json.dumps({"status": "succeeded", "draft": {"title": "Implementation guide", "body": "The agent's words."}, "check": ["facts ok"]})


async def _page_run(api, db_session, *, switch: bool):
    """A page sequence whose run has its theme; the agent's draft is finished by hand. Returns what the tests need."""
    author, mine = await _marketer(db_session)
    head, theirs = await _marketer(db_session, "marketing_head")
    seo, seo_h = await _marketer(db_session)
    admin_id = await make_user(db_session, role="admin")
    admin = {**bearer(token_for(admin_id, "admin")), workspace.HEADER: "marketing"}
    made = await api.post(BASE, headers=mine, json={"name": "Pillar page", "channel": "Pillar pages", "piece_kind": "page", "start_date": "2026-11-16", "approver_id": str(head), "persona": "Head of Implementation", "motion": "M2 - mid-market"})
    sid = made.json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(author)} for s in STEPS])
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    await _slots(db_session)
    await _on(api, admin)
    if switch:
        assert (await api.put(f"{BASE}/settings", headers=admin, json={"author_reviews_on": True})).json()["author_reviews_on"] is True
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Implementation guide"})
    await runner.sweep(db_session, date(2026, 11, 18))
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1
    await agent.finish(db_session, queued[0], status="succeeded", output=ANSWER, error=None, now=datetime(2026, 11, 18, 9))
    run = await _the_run(api, mine, sid)
    return {"author": author, "mine": mine, "head": head, "theirs": theirs, "seo": seo, "seo_h": seo_h, "admin": admin, "run": run}


async def _page_chain(api, admin, seo, head):
    done = await api.put(SETTINGS, headers=admin, json={"chains": {"page": [{"label": "SEO check", "approver_id": str(seo)}, {"label": "Head approval", "approver_id": str(head)}]}})
    assert done.status_code == 200, done.text


async def test_the_switch_is_off_by_default_and_the_agent_draft_goes_straight_to_the_approver_as_before(api, db_session):
    ctx = await _page_run(api, db_session, switch=False)
    assert (await api.get(f"{BASE}/settings", headers=ctx["admin"])).json()["author_reviews_on"] is False
    piece = (await api.get(f"{PIECES}/{ctx['run']['piece_id']}", headers=ctx["theirs"])).json()
    assert piece["status"] == "in_review" and piece["owner"]["id"] == piece["approver"]["id"] == str(ctx["head"])
    assert "waiting for the approver" in ctx["run"]["agent_message"]


async def test_switched_on_the_page_draft_lands_with_its_author_who_edits_it_then_sends_it_for_review_into_the_page_chain(api, db_session):
    ctx = await _page_run(api, db_session, switch=True)
    await _page_chain(api, ctx["admin"], ctx["seo"], ctx["head"])
    assert ctx["run"]["agent_state"] == "drafted" and "its author to read" in ctx["run"]["agent_message"]
    pid = ctx["run"]["piece_id"]
    piece = (await api.get(f"{PIECES}/{pid}", headers=ctx["mine"])).json()
    assert (piece["status"], piece["body"], piece["owner"]["id"], piece["author"]["id"]) == ("draft", "The agent's words.", str(ctx["author"]), str(ctx["author"]))
    assert piece["posted_url"] is None and piece["chain"] in (None, [])  # no chain yet: it has not been sent
    said = [e["body"] for e in piece["events"]]
    assert any("Read it, edit it or replace it" in b for b in said) and any("original draft" in b and "The agent's words." in b for b in said)  # the original stays in the trail
    edited = await api.patch(f"{PIECES}/{pid}", headers=ctx["mine"], json={"body": "Harika's own words."})
    assert edited.status_code == 200 and edited.json()["body"] == "Harika's own words."
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=ctx["theirs"])).status_code in (403, 409)  # nobody approves a draft that was never sent
    sent = await api.post(f"{PIECES}/{pid}/submit", headers=ctx["mine"])
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["status"] == "in_review" and body["approver"]["id"] == str(ctx["seo"])
    assert [s["label"] for s in body["chain"]] == ["SEO check", "Head approval"]
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=ctx["mine"])).status_code in (403, 409)  # the author never approves their own page
    first = await api.post(f"{PIECES}/{pid}/approve", headers=ctx["seo_h"])
    assert first.status_code == 200 and first.json()["status"] == "in_review" and first.json()["approver"]["id"] == str(ctx["head"])
    last = await api.post(f"{PIECES}/{pid}/approve", headers=ctx["theirs"])
    assert last.status_code == 200 and last.json()["status"] == "approved"


async def test_only_pages_are_held_for_their_author_another_kind_still_goes_to_the_approver(api, db_session):
    ctx = await _page_run(api, db_session, switch=True)
    from gtm.modules.content_sequences import author_first

    assert await author_first.applies(db_session, "page") is True
    for kind in ("post", "article", "newsletter", None):
        assert await author_first.applies(db_session, kind) is False


async def test_the_switch_is_for_admins_and_leaks_nowhere(api, db_session):
    ctx = await _page_run(api, db_session, switch=False)
    assert (await api.put(f"{BASE}/settings", headers=ctx["mine"], json={"author_reviews_on": True})).status_code == 403
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.put(f"{BASE}/settings", headers=headers, json={"author_reviews_on": True})).status_code == 403, role
            assert (await api.get(f"{BASE}/settings", headers=headers)).status_code == 403, role
