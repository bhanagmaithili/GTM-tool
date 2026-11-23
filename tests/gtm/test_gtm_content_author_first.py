"""Author first, for every kind an agent drafts: the draft lands as the author's own DRAFT (never "in review" with an approver); only the author's Send for review starts the kind's approval
chain from Approval settings, and a step whose person is the sender is skipped. The old Pillar-pages switch is gone. Studio is never called: runs are queued and finished by hand."""
from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content_sequences import agent, runner
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import BASE, STEPS, _marketer, _on, _slots, _the_run

PIECES = "/api/v2/content-pieces"
SETTINGS = "/api/v2/content-pieces/settings"
MY_DAY = "/api/v2/marketing/my-day"
ANSWER = json.dumps({"status": "succeeded", "draft": {"title": "Implementation guide", "body": "The agent's words."}, "check": ["facts ok"]})
KINDS = [("page", "Pillar pages"), ("post", "LinkedIn company page"), ("article", "Blog articles"), ("newsletter", "Newsletter")]


async def _run_for(api, db_session, *, kind="page", channel="Pillar pages"):
    """A sequence of this kind whose run has its theme; the agent's draft is finished by hand. Returns what the tests need."""
    author, mine = await _marketer(db_session)
    head, theirs = await _marketer(db_session, "marketing_head")
    seo, seo_h = await _marketer(db_session)
    legal, legal_h = await _marketer(db_session)
    admin_id = await make_user(db_session, role="admin")
    admin = {**bearer(token_for(admin_id, "admin")), workspace.HEADER: "marketing"}
    made = await api.post(BASE, headers=mine, json={"name": f"{kind} sequence", "channel": channel, "piece_kind": kind, "start_date": "2026-11-16", "approver_id": str(head), "persona": "Head of Implementation", "motion": "M2 - mid-market"})
    sid = made.json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(author)} for s in STEPS])
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Implementation guide"})
    await runner.sweep(db_session, date(2026, 11, 18))
    queued = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.status == "queued"))).all()
    queued = [q for q in queued if (q.request or {}).get("stage") != "package"]  # an earlier approval in the same test queues its package call
    assert len(queued) == 1
    await agent.finish(db_session, queued[0], status="succeeded", output=ANSWER, error=None, now=datetime(2026, 11, 18, 9))
    run = await _the_run(api, mine, sid)
    return {"author": author, "mine": mine, "head": head, "theirs": theirs, "seo": seo, "seo_h": seo_h, "legal": legal, "legal_h": legal_h, "admin": admin, "run": run, "kind": kind, "sid": sid}


async def _chain(api, ctx, steps):
    """Set this kind's chain: [(label, person id)]. Approval settings is production data in real life; here it is set per test."""
    body = {ctx["kind"]: [{"label": label, "approver_id": str(who)} for label, who in steps]}
    done = await api.put(SETTINGS, headers=ctx["admin"], json={"chains": body})
    assert done.status_code == 200, done.text


async def _piece(api, ctx, headers=None):
    return (await api.get(f"{PIECES}/{ctx['run']['piece_id']}", headers=headers or ctx["mine"])).json()


@pytest.mark.parametrize(("kind", "channel"), KINDS)
async def test_every_kind_agent_draft_lands_as_the_authors_own_draft_and_nobody_is_asked_to_approve_it(api, db_session, kind, channel):
    ctx = await _run_for(api, db_session, kind=kind, channel=channel)
    await _chain(api, ctx, [("SEO check", ctx["seo"]), ("Head approval", ctx["head"])])
    assert ctx["run"]["agent_state"] == "drafted" and "its author to read" in ctx["run"]["agent_message"] and "waiting for the approver" not in ctx["run"]["agent_message"]
    piece = await _piece(api, ctx)
    assert (piece["status"], piece["body"], piece["owner"]["id"], piece["author"]["id"]) == ("draft", "The agent's words.", str(ctx["author"]), str(ctx["author"]))
    assert piece["chain"] in (None, [])  # no chain started: it has not been sent
    kinds = [e["kind"] for e in piece["events"]]
    assert "submitted" not in kinds  # the approver is never notified
    said = [e["body"] for e in piece["events"]]
    assert any("Read it, edit it or replace it" in b for b in said) and any("original draft" in b and "The agent's words." in b for b in said)
    for who in (ctx["seo_h"], ctx["theirs"]):  # nothing waits on an approver
        assert (await api.post(f"{PIECES}/{piece['id']}/approve", headers=who)).status_code in (403, 409)
        mine = (await api.get(f"{PIECES}?scope=approving", headers=who)).json()
        assert all(p["id"] != piece["id"] for p in (mine["items"] if isinstance(mine, dict) else mine))


@pytest.mark.parametrize(("kind", "channel"), KINDS)
async def test_send_for_review_starts_the_kinds_chain_at_its_first_step(api, db_session, kind, channel):
    ctx = await _run_for(api, db_session, kind=kind, channel=channel)
    await _chain(api, ctx, [("SEO check", ctx["seo"]), ("Head approval", ctx["head"])])
    pid = ctx["run"]["piece_id"]
    edited = await api.patch(f"{PIECES}/{pid}", headers=ctx["mine"], json={"body": "Harika's own words."})
    assert edited.status_code == 200 and edited.json()["body"] == "Harika's own words."
    sent = await api.post(f"{PIECES}/{pid}/submit", headers=ctx["mine"])
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["status"] == "in_review" and body["approver"]["id"] == str(ctx["seo"]) and body["owner"]["id"] == str(ctx["seo"])
    assert [s["label"] for s in body["chain"]] == ["SEO check", "Head approval"]
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=ctx["mine"])).status_code in (403, 409)  # the author never approves their own piece
    first = await api.post(f"{PIECES}/{pid}/approve", headers=ctx["seo_h"])
    assert first.status_code == 200 and first.json()["status"] == "in_review" and first.json()["approver"]["id"] == str(ctx["head"])
    last = await api.post(f"{PIECES}/{pid}/approve", headers=ctx["theirs"])
    assert last.status_code == 200 and last.json()["status"] == "approved"


async def test_a_chain_of_one_step_and_a_chain_of_three_steps_both_work(api, db_session):
    one = await _run_for(api, db_session)
    await _chain(api, one, [("Head approval", one["head"])])
    sent = (await api.post(f"{PIECES}/{one['run']['piece_id']}/submit", headers=one["mine"])).json()
    assert [s["label"] for s in sent["chain"]] == ["Head approval"] and sent["approver"]["id"] == str(one["head"])
    assert (await api.post(f"{PIECES}/{one['run']['piece_id']}/approve", headers=one["theirs"])).json()["status"] == "approved"
    three = await _run_for(api, db_session)
    await _chain(api, three, [("SEO check", three["seo"]), ("Legal check", three["legal"]), ("Head approval", three["head"])])
    pid = three["run"]["piece_id"]
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=three["mine"])).json()
    assert [s["label"] for s in sent["chain"]] == ["SEO check", "Legal check", "Head approval"] and sent["approver"]["id"] == str(three["seo"])
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=three["seo_h"])).json()["approver"]["id"] == str(three["legal"])
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=three["legal_h"])).json()["approver"]["id"] == str(three["head"])
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=three["theirs"])).json()["status"] == "approved"


async def test_a_step_whose_person_is_the_sender_is_skipped_and_the_next_step_goes_first(api, db_session):
    ctx = await _run_for(api, db_session, kind="article", channel="Blog articles")
    await _chain(api, ctx, [("Writer check", ctx["author"]), ("SEO check", ctx["seo"]), ("Head approval", ctx["head"])])  # the author is behind the first step
    pid = ctx["run"]["piece_id"]
    body = (await api.post(f"{PIECES}/{pid}/submit", headers=ctx["mine"])).json()
    assert body["status"] == "in_review" and body["approver"]["id"] == str(ctx["seo"])
    assert [s["label"] for s in body["chain"]] == ["SEO check", "Head approval"]  # their own step is gone, nobody approves their own piece
    assert any("Skipped: Writer check" in e["body"] for e in body["events"])
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=ctx["mine"])).status_code in (403, 409)


async def test_when_the_sender_is_the_only_person_in_the_chain_the_old_rule_stands_and_nothing_is_skipped_into_nothing(api, db_session):
    ctx = await _run_for(api, db_session)
    await _chain(api, ctx, [("Writer check", ctx["author"])])
    sent = await api.post(f"{PIECES}/{ctx['run']['piece_id']}/submit", headers=ctx["mine"])
    assert sent.status_code == 409  # someone else has to send it: no head seat is named


async def test_no_chain_set_falls_back_to_the_sequences_approver_as_before(api, db_session):
    ctx = await _run_for(api, db_session)  # nothing set in Approval settings for this kind
    body = (await api.post(f"{PIECES}/{ctx['run']['piece_id']}/submit", headers=ctx["mine"])).json()
    assert body["status"] == "in_review" and body["approver"]["id"] == str(ctx["head"]) and body["chain"] in (None, [])


async def test_a_piece_already_in_review_is_not_touched_by_a_new_agent_draft(api, db_session):
    ctx = await _run_for(api, db_session)
    made = await api.post(PIECES, headers=ctx["mine"], json={"kind": "post", "title": "Older piece", "body": "Written by a person.", "channel": "LinkedIn company page", "approver_id": str(ctx["head"])})
    assert made.status_code in (200, 201), made.text
    old = made.json()["id"]
    assert (await api.post(f"{PIECES}/{old}/submit", headers=ctx["mine"])).json()["status"] == "in_review"
    again = await api.get(f"{PIECES}/{old}", headers=ctx["theirs"])
    assert again.json()["status"] == "in_review" and again.json()["owner"]["id"] == str(ctx["head"])  # the agent draft that landed meanwhile did not move it


async def test_the_authors_my_day_row_reads_and_opens_the_editor_then_the_approvers_row_opens_the_approve_buttons(api, db_session):
    ctx = await _run_for(api, db_session)
    await _chain(api, ctx, [("SEO check", ctx["seo"]), ("Head approval", ctx["head"])])
    pid = ctx["run"]["piece_id"]
    mine = (await api.get(f"{MY_DAY}?tz=UTC", headers=ctx["mine"])).json()["items"]
    row = next(i for i in mine if i["open_id"] == pid)
    assert row["title"].startswith("Read and edit the agent's draft: ") and row["link"] == f"/marketing/pieces?tab=review&piece={pid}"
    assert not [i for i in (await api.get(f"{MY_DAY}?tz=UTC", headers=ctx["seo_h"])).json()["items"] if i["open_id"] == pid]  # nothing for the approvers yet
    await api.post(f"{PIECES}/{pid}/submit", headers=ctx["mine"])
    assert not [i for i in (await api.get(f"{MY_DAY}?tz=UTC", headers=ctx["mine"])).json()["items"] if i["open_id"] == pid and i["title"].startswith("Read and edit")]
    seo_row = next(i for i in (await api.get(f"{MY_DAY}?tz=UTC", headers=ctx["seo_h"])).json()["items"] if i["open_id"] == pid)
    assert not seo_row["title"].startswith("Read and edit") and seo_row["link"] == f"/marketing/pieces?tab=review&piece={pid}"
    assert not [i for i in (await api.get(f"{MY_DAY}?tz=UTC", headers=ctx["theirs"])).json()["items"] if i["open_id"] == pid]  # the head only when step one is done
    await api.post(f"{PIECES}/{pid}/approve", headers=ctx["seo_h"])
    assert [i for i in (await api.get(f"{MY_DAY}?tz=UTC", headers=ctx["theirs"])).json()["items"] if i["open_id"] == pid]


async def test_the_sequences_row_says_the_agent_draft_is_ready_and_takes_the_author_to_the_editor(api, db_session):
    ctx = await _run_for(api, db_session)
    rows = (await api.get(f"{BASE}/rows", headers=ctx["mine"])).json()
    text = json.dumps(rows)
    assert "Agent draft ready. " in text and "reads and edits it, then sends it for review." in text
    assert '"focus": "edit"' in text and ctx["run"]["piece_id"] in text


async def test_the_switch_is_gone_the_old_setting_is_not_read_and_the_settings_stay_admin_only_and_leak_nowhere(api, db_session):
    ctx = await _run_for(api, db_session)
    assert "author_reviews_on" not in (await api.get(f"{BASE}/settings", headers=ctx["admin"])).json()
    ignored = await api.put(f"{BASE}/settings", headers=ctx["admin"], json={"author_reviews_on": False})  # an old client: the field is ignored, the behaviour does not change
    assert ignored.status_code == 200 and "author_reviews_on" not in ignored.json()
    assert (await api.put(f"{BASE}/settings", headers=ctx["mine"], json={"agent_on": False})).status_code == 403
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.put(f"{BASE}/settings", headers=headers, json={"agent_on": True})).status_code == 403, role
            assert (await api.get(f"{BASE}/settings", headers=headers)).status_code == 403, role
            assert (await api.get(MY_DAY, headers=headers)).status_code == 403, role


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # these tests predate the new-flow-only My day (P1)
