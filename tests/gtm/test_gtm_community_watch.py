"""Community watch list, the scout's card creator and the answer check (W1): the list's access rules, one card per thread for the suggested answerer, Mark as answered asking for a check,
and a card never showing Verified unless a check result said so."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.community_watch import cards
from tests.gtm.factories import bearer, make_user, token_for
from gtm.modules.marketing_plan import audits_callback, audits_run
from tests.gtm.test_gtm_marketing_audits import ACCESS, BASE, TOKEN, FakeStudio, _answer, _plan
from tests.gtm.test_gtm_marketing_control import _person



@pytest.fixture
def studio(monkeypatch):
    fake = FakeStudio()

    async def access(session):
        return ACCESS

    async def token_ok(session, presented):
        return presented == "service-1"

    monkeypatch.setattr(audits_run, "studio_client", lambda: fake)
    monkeypatch.setattr(audits_run.connection, "agent_access", access)
    monkeypatch.setattr(audits_callback.connection, "token_ok", token_ok)
    return fake


URL = "/api/v2/community-watch"
CARDS = "/api/v2/community-cards"
ENTRY = {"name": "r/ERP", "kind": "subreddit", "url": "https://reddit.com/r/ERP", "keywords": "implementation timelines\nCPQ"}


async def _plan_and_load(api, db_session):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    return owner, ceo


async def _scout(api, db_session, ceo, findings, *, patch=None):
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/community_scout", json={"agent_id": "scout1", "enabled": True, **(patch or {})}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/community_scout/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], findings), headers=TOKEN)
    await db_session.commit()


# --- the watch list -------------------------------------------------------------------------------------------------------------------------------------------------------------------

async def test_the_head_of_marketing_and_admins_change_the_list_and_the_rest_of_marketing_only_reads_it(api, db_session):
    head, head_h = await _person(db_session, "marketing_head")
    _, rep_h = await _person(db_session, "marketing")
    _, admin_h = await _person(db_session, "admin")
    made = await api.post(URL, headers=head_h, json={**ENTRY, "answerer_user_id": str(head)})
    assert made.status_code == 201, made.text
    entry = made.json()["entries"][0]
    assert entry["name"] == "r/ERP" and entry["active"] is True and entry["answerer"]["id"] == str(head) and entry["answerer_now"]["id"] == str(head) and made.json()["can_edit"] is True

    read = await api.get(URL, headers=rep_h)
    assert read.status_code == 200 and read.json()["can_edit"] is False and read.json()["entries"][0]["name"] == "r/ERP"
    assert (await api.post(URL, headers=rep_h, json={**ENTRY, "name": "r/other"})).status_code == 403
    assert (await api.patch(f"{URL}/{entry['id']}", headers=rep_h, json={"active": False})).status_code == 403
    assert (await api.delete(f"{URL}/{entry['id']}", headers=rep_h)).status_code == 403

    off = await api.patch(f"{URL}/{entry['id']}", headers=admin_h, json={"active": False, "keywords": ""})  # an admin may too
    assert off.status_code == 200 and off.json()["entries"][0]["active"] is False and off.json()["entries"][0]["keywords"] is None
    assert (await api.delete(f"{URL}/{entry['id']}", headers=admin_h)).json()["entries"] == []

@pytest.fixture(autouse=True)
def _watched_pages_are_readable(monkeypatch):
    from gtm.modules.marketing_plan import page_text

    async def fake(url, hosts=(), client=None, public=False):
        return {"item_id": url, "url": url, "text": "A question on the page"}

    monkeypatch.setattr(page_text, "fetch", fake)  # no real network in tests



async def test_the_list_refuses_a_bad_link_a_repeated_name_and_an_answerer_who_is_not_in_marketing(api, db_session):
    head, head_h = await _person(db_session, "marketing_head")
    outsider = await make_user(db_session, role="ae")
    assert (await api.post(URL, headers=head_h, json={**ENTRY, "url": "reddit.com/r/ERP"})).status_code == 422
    assert (await api.post(URL, headers=head_h, json={**ENTRY, "name": "  "})).status_code == 422
    assert (await api.post(URL, headers=head_h, json={**ENTRY, "answerer_user_id": str(outsider)})).status_code == 422
    assert (await api.post(URL, headers=head_h, json=ENTRY)).status_code == 201
    assert (await api.post(URL, headers=head_h, json=ENTRY)).status_code == 409


@pytest.mark.parametrize("role", ["ae", "sdr", "agency", "finance"])
async def test_people_outside_marketing_get_403_on_every_watch_list_call(api, db_session, role):
    user = await make_user(db_session, role=role)
    headers = bearer(token_for(user, role))
    refused = 401 if role == "agency" else 403  # an agency token is refused at sign-in (agency members never sign in)
    assert (await api.get(URL, headers=headers)).status_code == refused
    assert (await api.get(f"{URL}/answer-counts", headers=headers)).status_code == refused
    assert (await api.post(URL, headers=headers, json=ENTRY)).status_code == refused


# --- the card creator --------------------------------------------------------------------------------------------------------------------------------------------------------------

async def test_a_found_thread_becomes_one_card_for_the_suggested_answerer_even_when_it_is_found_again_with_a_different_link_shape(api, db_session, studio):
    owner, ceo = await _plan_and_load(api, db_session)
    watch_answerer, _ = await _person(db_session, "marketing")
    named, _ = await _person(db_session, "marketing")
    _, head_h = await _person(db_session, "marketing_head")
    await api.post(URL, headers=head_h, json={**ENTRY, "answerer_user_id": str(watch_answerer)})
    thread = {"title": "How do you cut implementation timelines?", "thread_url": "https://reddit.com/r/ERP/comments/abc", "community": "r/erp", "question": "How do you cut implementation timelines?"}  # about the community's topic "implementation timelines": an unrelated thread makes no card
    other = {"title": "CPQ for a small team?", "thread_url": "https://reddit.com/r/ERP/comments/xyz", "community": "r/ERP", "suggested_answerer": str(named)}
    await _scout(api, db_session, ceo, [thread, other])
    again = {**thread, "thread_url": "HTTPS://Reddit.com/r/ERP/comments/abc/#top"}  # same thread, other casing, a trailing slash and a fragment
    run = (await api.post(f"{BASE}/audits/community_scout/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], [again, other]), headers=TOKEN)
    await db_session.commit()

    rows = (await db_session.execute(text("SELECT thread_url, owner_id, watch_id, platform, task_id FROM community_cards ORDER BY thread_url"))).all()
    assert len(rows) == 2
    by_url = {r[0]: r for r in rows}
    assert by_url["https://reddit.com/r/ERP/comments/abc"][1] == watch_answerer  # the watch list's answerer for that community
    assert by_url["https://reddit.com/r/ERP/comments/xyz"][1] == named  # the finding's own suggested answerer wins
    assert all(r[2] is not None and r[3] == "reddit" and r[4] is not None for r in rows)  # linked to the watch entry, with the answerer's task
    assert studio.calls[0]["query"]["watch"][0]["name"] == "r/ERP" and studio.calls[0]["query"]["watch"][0]["keywords"] == ["implementation timelines", "CPQ"]  # the scout is told the list


async def test_a_paused_community_is_not_sent_to_the_scout_and_a_finding_with_no_usable_link_makes_no_card(api, db_session, studio):
    _, ceo = await _plan_and_load(api, db_session)
    _, head_h = await _person(db_session, "marketing_head")
    await api.post(URL, headers=head_h, json={**ENTRY, "active": False})
    await _scout(api, db_session, ceo, [{"title": "No link here", "thread_url": "not a link"}], patch={"watch": "r/ERP"})
    assert studio.calls[0]["query"]["watch"] == ["r/ERP"]  # the list has no active row: the audit's plain watch text is used
    assert (await db_session.execute(text("SELECT count(*) FROM community_cards"))).scalar() == 0
    assert await cards.create_card(db_session, thread_url="ftp://x", title="t") is None


# --- Mark answered and the check ---------------------------------------------------------------------------------------------------------------------------------------------------

async def _card(api, headers, owner, url="https://reddit.com/r/sales/comments/1"):
    body = {"platform": "reddit", "thread_url": url, "question": "How do we shorten implementation timelines?", "owner_id": str(owner)}
    return (await api.post(CARDS, headers=headers, json=body)).json()


async def test_while_the_check_is_off_an_answered_card_says_not_checked_and_is_never_verified(api, db_session):
    me, mine = await _person(db_session, "marketing")
    card = await _card(api, mine, me, "https://forum.example.com/t/1")
    done = (await api.post(f"{CARDS}/{card['id']}/answered", headers=mine, json={"answer_url": "https://forum.example.com/t/1/x"})).json()
    assert done["status"] == "answered" and done["check_status"] == "not_checked" and done["check_label"] == "Not checked (check is off)"
    week = (await api.get(f"{URL}/answer-counts", headers=mine)).json()["weeks"][0]
    assert (week["answered"], week["verified"], week["not_checked"]) == (1, 0, 1)


async def test_with_the_check_on_the_card_waits_then_the_result_marks_it_verified_or_not(api, db_session, studio):
    owner, ceo = await _plan_and_load(api, db_session)
    me, mine = await _person(db_session, "marketing")
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/answer_check", json={"agent_id": "check1", "enabled": True}, headers=ceo)
    good, bad, lost = [await _card(api, mine, me, f"https://forum.example.com/t/{n}") for n in (1, 2, 3)]
    done = (await api.post(f"{CARDS}/{good['id']}/answered", headers=mine, json={"answer_url": "https://forum.example.com/t/1/a"})).json()
    assert done["check_status"] == "waiting" and done["check_label"] == "Waiting for check"
    assert studio.calls[0]["agent_id"] == "check1" and studio.calls[0]["query"]["answers"][0]["card_id"] == good["id"]
    run_id = studio.calls[0]["metadata"]["crm_run_id"]
    for other, n in ((bad, 2), (lost, 3)):  # marked while the first check is still out: they wait for the next run
        marked = (await api.post(f"{CARDS}/{other['id']}/answered", headers=mine, json={"answer_url": f"https://forum.example.com/t/{n}/a"})).json()
        assert marked["check_label"] == "Waiting for check"

    results = [{"card_id": good["id"], "answer_url": "https://forum.example.com/t/1/a", "verified": True, "title": "ok"}]
    assert (await api.post(f"{BASE}/audits/callback", json=_answer(run_id, results), headers=TOKEN)).status_code == 200
    await db_session.commit()
    listed = {c["id"]: c for c in (await api.get(f"{CARDS}?status=answered", headers=mine)).json()}
    assert listed[good["id"]]["check_status"] == "verified" and listed[good["id"]]["check_label"] == "Verified live"
    assert len(studio.calls) == 2  # the follow-up run took in the two marked meanwhile
    run2 = studio.calls[1]["metadata"]["crm_run_id"]
    assert {a["card_id"] for a in studio.calls[1]["query"]["answers"]} == {bad["id"], lost["id"]}

    results2 = [{"card_id": bad["id"], "answer_url": "https://forum.example.com/t/2/a", "verified": False, "reason": "The link is a 404"}]  # nothing said about the third
    await api.post(f"{BASE}/audits/callback", json=_answer(run2, results2), headers=TOKEN)
    await db_session.commit()
    listed = {c["id"]: c for c in (await api.get(f"{CARDS}?status=answered", headers=mine)).json()}
    assert listed[bad["id"]]["check_label"] == "Not verified: The link is a 404"
    assert listed[lost["id"]]["check_status"] == "not_checked" and listed[lost["id"]]["check_label"] != "Verified live"  # no result is not a yes

    counts = (await api.get(f"{URL}/answer-counts", headers=mine)).json()["weeks"][0]
    assert (counts["answered"], counts["verified"], counts["unverified"]) == (3, 1, 1)
    summary = (await api.get(f"{CARDS}/summary", headers=mine)).json()
    assert summary["answered_this_week"] == 3 and summary["weeks"][0]["verified"] == 1


async def test_a_check_that_fails_or_a_result_for_another_link_never_verifies_the_card(api, db_session, studio):
    _, ceo = await _plan_and_load(api, db_session)
    me, mine = await _person(db_session, "marketing")
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/answer_check", json={"agent_id": "check1", "enabled": True}, headers=ceo)
    card = await _card(api, mine, me)
    await api.post(f"{CARDS}/{card['id']}/answered", headers=mine, json={"answer_url": "https://forum.example.com/t/1/a"})
    run_id = studio.calls[0]["metadata"]["crm_run_id"]
    wrong = [{"card_id": card["id"], "answer_url": "https://forum.example.com/t/9/zzz", "verified": True}]  # it checked some other link
    await api.post(f"{BASE}/audits/callback", json=_answer(run_id, wrong), headers=TOKEN)
    await db_session.commit()
    got = (await api.get(f"{CARDS}?status=answered", headers=mine)).json()[0]
    assert got["check_status"] != "verified" and got["check_label"].startswith("Not checked")

    # the next run fails: the card goes back to Not checked, not stuck on Waiting
    await api.post(f"{BASE}/audits/answer_check/run", headers=ceo)
    run2 = studio.calls[-1]["metadata"]["crm_run_id"]
    failed = {"requestMetadata": {"metadata": {"crm_run_id": run2}}, "status": "failed", "error": "Studio is down"}
    await api.post(f"{BASE}/audits/callback", json=failed, headers=TOKEN)
    await db_session.commit()
    got = (await api.get(f"{CARDS}?status=answered", headers=mine)).json()[0]
    assert got["check_status"] == "not_checked" and "Studio is down" in got["check_label"]


async def test_the_community_metric_keys_are_registered_and_the_reader_gives_answered_verified_and_the_synced_referrals(db_session):
    from gtm.modules.community_watch import metrics
    from gtm.modules.marketing_plan.metric_models import MetricValueRecord
    from gtm.modules.marketing_plan.seed_tiles import METRIC_KEYS
    from gtm.platform.types import utc_now_naive

    assert set(metrics.KEYS) <= METRIC_KEYS
    now = utc_now_naive()
    assert [v for v in await metrics.read(db_session, 2) if v.key == metrics.REDDIT_REFERRALS] == []  # the sync has not run: nothing is invented
    db_session.add(MetricValueRecord(metric_key=metrics.REDDIT_REFERRALS, value=42, as_of=now, source="GA4 (CF-3)"))
    await db_session.commit()
    values = await metrics.read(db_session, 2)
    assert {v.key for v in values} == set(metrics.KEYS)
    assert [v.value for v in values if v.key == metrics.REDDIT_REFERRALS] == [42.0]
    assert [v.value for v in values if v.key == metrics.ANSWERED] == [0.0, 0.0]
