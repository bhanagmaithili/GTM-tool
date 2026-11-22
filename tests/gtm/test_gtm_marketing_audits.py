"""Control panel audits (CP1d): list and load, the OFF switch, a Studio run and its callback, findings once each and their tasks, fixed and dismissed rules,
the timeout, a CRM report, and who may do what (marketing admins only; the callback needs the service token)."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.integrations.studio import AgentAccess
from gtm.modules.marketing_plan import audits_callback, audits_run
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_prospect
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/marketing/control"
TOKEN = {"Authorization": "Bearer service-1"}
ACCESS = AgentAccess(api_key="k", api_secret="s", user_id=None, callback_url="x", callback_token="service-1")


class FakeStudio:
    def __init__(self):
        self.calls = []

    async def run_agent(self, access, *, agent_id, query, metadata):
        self.calls.append({"agent_id": agent_id, "query": json.loads(query), "metadata": metadata, "callback": access.callback_url})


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


async def _plan(session, owner):
    for key, name, letter in (("be-found", "Be found", "A"), ("abm", "ABM hunt list", "C"), ("be-there", "Be there", "B"), ("advocacy", "Advocacy and upsells", "D")):
        motion = MotionRecord(key=key, letter=letter, name=name, lead_user_ids=[str(owner)], program_value=key)
        session.add(motion)
        await session.flush()
        if key == "be-found":
            session.add(ChannelRecord(motion_id=motion.id, name="Site", owner_user_id=owner))
    await session.commit()


def _answer(run_id, findings, summary="done", complete=True):
    return {"requestMetadata": {"metadata": {"crm_run_id": run_id}}, "agent_response": {"result": json.dumps({"findings": findings, "summary": summary, "complete": complete})}}


async def _live_page(db_session):
    from gtm.modules.marketing_assets.models import AssetRecord

    db_session.add(AssetRecord(asset_key="live-1", title="Live page", kind="blog", url="https://beacon.li/live-1", status="posted"))
    await db_session.commit()
    await _site_default_meta(db_session)


async def _show_findings_at_least(db_session, level, fix_owner=None):
    """The Technical SEO channel's Audit section (setup['sections']['Audit']['min_severity']); the fix owner is the channel's owner."""
    motion = await db_session.scalar(text("SELECT id FROM mp_motion WHERE key = 'be-found'"))
    db_session.add(ChannelRecord(motion_id=motion, name="Technical SEO and site fixes", owner_user_id=fix_owner, setup={"sections": {"Audit": {"min_severity": level}}}))
    await db_session.commit()


async def _site_default_meta(db_session, text="Beacon.li: AI implementation automation for enterprise SaaS."):
    """The site audit's required site_default_meta (Marketing settings): without it the run is refused before any call (Needs input)."""
    from gtm.modules.sourcing.settings import load

    row = await load(db_session)
    row.intent = {**(row.intent or {}), "site_default_meta": text}
    await db_session.commit()

@pytest.fixture(autouse=True)
def _watched_pages_are_readable(monkeypatch, request):
    if "fetcher" in request.node.name:  # the fetcher's own tests use the real one
        return
    from gtm.modules.marketing_plan import page_text

    async def fake(url, hosts=(), client=None, public=False):
        return {"item_id": url, "url": url, "text": "A question on the page"}

    monkeypatch.setattr(page_text, "fetch", fake)  # no real network in tests



async def test_load_list_switch_and_why_a_run_is_blocked(api, db_session):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    listed = (await api.post(f"{BASE}/audits/load", headers=ceo)).json()
    new = {a["key"]: a for a in listed["audits"]}
    mine = {"site", "capture", "recotap_signals", "list_reconcile", "newsletter", "social", "links", "ai_answers", "tier1_list", "community_scout", "claims", "reference_pool", "expansion_triggers", "search_gaps", "live_page", "ads", "event_fit_score",
            "event_review", "event_readiness", "claims_site", "website_sanity", "assurance_schedule", "tier1_propose", "abm_coverage", "advocacy_ask_outcome"}  # this branch's own audits; other branches add theirs, so the total is not asserted
    assert mine <= set(new) and listed["enabled"] is False
    assert all(new[k]["enabled"] is False and new[k]["slot"] for k in ("ai_answers", "tier1_list", "community_scout", "claims", "reference_pool", "expansion_triggers"))  # the new slots are registered OFF
    assert new["claims"]["agent_id"] == "6afcb4a944b20acaa04fe21b" and new["claims_site"]["agent_id"] == "6afcb4a944b20acaa04fe21b" and new["tier1_list"]["mode"] == "TIER_PLAN" and new["search_gaps"]["schedule_day"] == 1 and new["live_page"]["schedule"] == "after_posted"
    assert new["event_readiness"]["kind"] == "crm_report" and new["event_readiness"]["can_run"] is False
    assert (new["site"]["mode"], new["claims"]["mode"], new["claims_site"]["mode"], new["links"]["mode"]) == ("FULL", "CLAIMS", "CLAIMS_ONLY", "LINK_TAG") and new["claims"]["enabled"] is False  # modes go in every request; claims stays off
    assert new["site"]["slot"] == "marketing.audit.site" and new["site"]["schedule"] == "weekly" and new["site"]["schedule_day"] == 0
    assert (await api.post(f"{BASE}/audits/load", headers=ceo)).json()["audits"] == listed["audits"]  # again: nothing added or changed
    site = next(a for a in listed["audits"] if a["key"] == "site")
    assert site["can_run"] is False and "switched off" in site["blocked_reason"] and site["motion_key"] == "be-found"
    assert (await api.post(f"{BASE}/audits/site/run", headers=ceo)).status_code == 422
    assert (await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)).json() == {"enabled": True}
    after = {a["key"]: a for a in (await api.get(f"{BASE}/audits", headers=ceo)).json()["audits"]}
    assert after["site"]["can_run"] is True and after["advocacy_ask_outcome"]["blocked_reason"].startswith("Needs the ask log")
    await api.patch(f"{BASE}/audits/site", json={"agent_id": ""}, headers=ceo)
    assert (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()["detail"] == "No Studio agent id yet."


async def test_a_studio_run_comes_back_as_findings_and_tasks_once_each(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)

    run = await api.post(f"{BASE}/audits/links/run", headers=ceo)
    assert run.status_code == 202 and run.json()["status"] == "running"
    call = studio.calls[0]
    assert call["agent_id"] == "6ae9ae0e89eff3b0256cbd9b" and call["query"]["mode"] == "LINK_TAG" and call["metadata"]["crm_run_id"] == run.json()["id"]
    assert call["callback"].endswith("/api/v2/marketing/control/audits/callback")
    assert (await api.post(f"{BASE}/audits/links/run", headers=ceo)).status_code == 422  # already running

    rows = [{"title": "Untagged link on the Q4 post", "detail": "No utm_campaign", "channel": "Site", "severity": "high"}, {"title": "Dead link", "detail": "404"}]
    assert (await api.post(f"{BASE}/audits/callback", json=_answer(run.json()["id"], rows), headers={"Authorization": "Bearer wrong"})).status_code == 401
    assert (await api.post(f"{BASE}/audits/callback", json=_answer(run.json()["id"], rows), headers=TOKEN)).json() == {"ok": True}
    assert (await api.post(f"{BASE}/audits/callback", json=_answer(run.json()["id"], rows), headers=TOKEN)).json()["ignored"] is True

    found = (await api.get(f"{BASE}/audits/links/findings", headers=ceo)).json()
    assert {f["title"] for f in found} == {"Untagged link on the Q4 post", "Dead link"} and all(f["task_id"] for f in found)
    task = (await db_session.execute(text("SELECT title, source, program, channel, assigned_to_id, workspace FROM tasks WHERE id = :t"), {"t": next(f["task_id"] for f in found if f["severity"] == "high")})).one()
    assert (task.source, task.program, task.channel) == ("audit_finding", "be-there", "Site")
    assert task.workspace == "marketing" and task.assigned_to_id == owner

    # Second run: one finding again, one gone (fixed + flagged), one new. The repeated one makes no second task.
    again = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    body = _answer(again["id"], [{"title": "Dead link", "detail": "404"}, {"title": "Another", "detail": "x"}])
    await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)
    by = {f["title"]: f for f in (await api.get(f"{BASE}/audits/links/findings", headers=ceo)).json()}
    assert by["Untagged link on the Q4 post"]["status"] == "fixed" and by["Untagged link on the Q4 post"]["flagged"] is True
    assert by["Dead link"]["status"] == "open" and by["Another"]["task_id"]
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'audit_finding'"))).scalar() == 3
    listed = {a["key"]: a for a in (await api.get(f"{BASE}/audits", headers=ceo)).json()["audits"]}
    assert listed["links"]["open_findings"] == 2 and listed["links"]["flagged"] == 1 and listed["links"]["last_run"]["new_found"] == 1

    # Dismissed stays quiet until its detail changes.
    assert (await api.post(f"{BASE}/findings/{by['Dead link']['id']}/dismiss", headers=ceo)).status_code == 204
    third = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(third["id"], [{"title": "Dead link", "detail": "404"}]), headers=TOKEN)
    assert {f["title"]: f["status"] for f in (await api.get(f"{BASE}/audits/links/findings", headers=ceo)).json()}["Dead link"] == "dismissed"
    fourth = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(fourth["id"], [{"title": "Dead link", "detail": "now a 500"}]), headers=TOKEN)
    assert {f["title"]: f["status"] for f in (await api.get(f"{BASE}/audits/links/findings", headers=ceo)).json()}["Dead link"] == "open"


async def test_a_run_nobody_answers_fails_after_30_minutes_and_run_all_skips_with_reasons(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await _live_page(db_session)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await db_session.execute(text("UPDATE mp_audit_run SET started_at = :t"), {"t": utc_now_naive() - timedelta(minutes=31)})
    await db_session.commit()
    last = {a["key"]: a for a in (await api.get(f"{BASE}/audits", headers=ceo)).json()["audits"]}["site"]["last_run"]
    assert last["id"] == run["id"] and last["status"] == "failed" and "30 minutes" in last["error"]
    # A late answer is still taken in.
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], [{"title": "Slow page"}]), headers=TOKEN)
    assert (await api.get(f"{BASE}/audits/site/findings", headers=ceo)).json()[0]["title"] == "Slow page"

    result = (await api.post(f"{BASE}/audits/run-all", headers=ceo)).json()
    reasons = {i["key"]: i for i in result["items"]}
    assert reasons["advocacy_ask_outcome"]["started"] is False and "ask log" in reasons["advocacy_ask_outcome"]["reason"]
    assert reasons["capture"]["started"] is True and reasons["site"]["started"] is True and result["started"] >= 6
    assert len(studio.calls) == 1 + sum(1 for key in ("site", "capture", "recotap_signals", "list_reconcile", "newsletter", "social", "links") if reasons[key]["started"])


async def test_the_abm_coverage_report_runs_in_the_crm(api, db_session):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await db_session.execute(text("ALTER TABLE companies ADD COLUMN IF NOT EXISTS abm_tier VARCHAR(10)"))
    quiet = await make_account(db_session, name="Quiet Co", domain="quiet.com")
    busy = await make_account(db_session, name="Busy Co", domain="busy.com")
    await db_session.execute(text("UPDATE companies SET abm_tier = 'tier_1' WHERE id IN (:a, :b)"), {"a": quiet, "b": busy})
    champion = await make_prospect(db_session, busy, buying_role="champion", email="c@busy.com")
    await db_session.execute(text("INSERT INTO activities (id, type, contact_id, created_at) VALUES (gen_random_uuid(), 'call', :c, now())"), {"c": champion})
    await db_session.commit()
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    run = await api.post(f"{BASE}/audits/abm_coverage/run", headers=ceo)
    assert run.status_code == 202 and run.json()["status"] == "succeeded"
    titles = {f["title"] for f in (await api.get(f"{BASE}/audits/abm_coverage/findings", headers=ceo)).json()}
    assert "No touch in 14 days: Quiet Co" in titles and "No touch in 14 days: Busy Co" not in titles
    assert "No economic buyer on Busy Co" in titles and "No champion on Busy Co" not in titles


async def test_only_marketing_admins_use_audits(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    _, plain = await _person(db_session, "marketing")
    _, head = await _person(db_session, "marketing_head")
    _, sales = await _person(db_session, "ae")
    for who in (plain, head, sales):
        assert (await api.get(f"{BASE}/audits", headers=who)).status_code == 403
        assert (await api.post(f"{BASE}/audits/load", headers=who)).status_code == 403
        assert (await api.post(f"{BASE}/audits/run-all", headers=who)).status_code == 403
        assert (await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=who)).status_code == 403
        assert (await api.post(f"{BASE}/findings/{owner}/dismiss", headers=who)).status_code == 403
    assert (await api.post(f"{BASE}/audits/callback", json={}, headers={})).status_code == 401


async def test_the_callback_refuses_anything_but_the_service_token_and_stores_nothing(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    body = _answer(run["id"], [{"title": "Should not be kept"}])
    for headers in ({}, {"Authorization": "Bearer wrong"}, ceo):  # none, wrong token, a signed-in user's own JWT
        assert (await api.post(f"{BASE}/audits/callback", json=body, headers=headers)).status_code == 401
    assert (await db_session.execute(text("SELECT count(*) FROM mp_finding"))).scalar() == 0
    unknown = _answer("00000000-0000-0000-0000-000000000000", [])
    assert (await api.post(f"{BASE}/audits/callback", json=unknown, headers=TOKEN)).status_code == 404


async def test_an_admin_edits_an_audits_agent_id_mode_channel_and_turns_one_audit_off(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    done = (await api.patch(f"{BASE}/audits/links", json={"agent_id": " abc123 ", "mode": "AUDIT", "channel": "Site"}, headers=ceo)).json()
    assert (done["agent_id"], done["mode"], done["channel"], done["enabled"]) == ("abc123", "AUDIT", "Site", True)
    off = (await api.patch(f"{BASE}/audits/links", json={"enabled": False}, headers=ceo)).json()
    assert off["enabled"] is False and off["can_run"] is False and off["blocked_reason"] == "This audit is switched off." and off["agent_id"] == "abc123"
    assert (await api.post(f"{BASE}/audits/links/run", headers=ceo)).status_code == 422
    cleared = (await api.patch(f"{BASE}/audits/links", json={"channel": "", "enabled": True}, headers=ceo)).json()
    assert cleared["channel"] is None and cleared["can_run"] is True
    _, ae = await _person(db_session, "ae")
    assert (await api.patch(f"{BASE}/audits/links", json={"agent_id": "x"}, headers=ae)).status_code == 403


async def test_a_named_owner_gets_the_task_it_is_closed_when_the_check_passes_and_a_repeat_makes_no_second_task(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    vinay, _ = await _person(db_session, "marketing")
    done = (await api.patch(f"{BASE}/audits/links", json={"owner_id": str(vinay), "schedule": "weekly", "schedule_day": 2}, headers=ceo)).json()
    assert done["owner_id"] == str(vinay) and done["schedule"] == "weekly" and done["schedule_day"] == 2
    _, ae = await _person(db_session, "ae")
    assert (await api.patch(f"{BASE}/audits/links", json={"owner_id": str(owner)}, headers=ae)).status_code == 403
    rows = [{"title": "Page is missing a title"}]
    for _ in range(2):  # the same finding twice
        run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
        await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], rows), headers=TOKEN)
        await db_session.commit()
    tasks = (await db_session.execute(text("SELECT assigned_to_id, status FROM tasks WHERE source = 'audit_finding'"))).all()
    assert len(tasks) == 1 and tasks[0][0] == vinay and tasks[0][1] == "open"
    run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], []), headers=TOKEN)  # the live check no longer shows it
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE source = 'audit_finding'"))).scalar() == "done"


async def test_due_audits_start_once_a_period_only_while_both_switches_are_on(api, db_session, studio):
    from gtm.modules.marketing_plan import audits_schedule

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await _live_page(db_session)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.patch(f"{BASE}/audits/links", json={"agent_id": "abc", "schedule": "daily"}, headers=ceo)
    assert await audits_schedule.run_due(db_session) == []  # the audit switch is off
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    started = await audits_schedule.run_due(db_session)
    assert "links" in started and set(started) == {"site", "recotap_signals", "list_reconcile", "links"}  # the loaded audits with a schedule and an agent id
    assert await audits_schedule.run_due(db_session) == []  # already ran this period, whatever the outcome
    assert len(studio.calls) == len(started)
    monday = utc_now_naive().replace(hour=9) - timedelta(days=utc_now_naive().weekday())
    assert audits_schedule.period_start("weekly", 0, monday).weekday() == 0 and audits_schedule.period_start("monthly", None, monday).day == 1
    assert await audits_schedule.trigger(db_session, "before_event") == ["capture"]  # the capture audit is set to run before each event
    assert await audits_schedule.trigger(db_session, "before_publish") == []  # none is set to run before publishing
    assert await audits_schedule.trigger(db_session, "daily") == []  # only the two event moments are triggers


async def test_the_community_scout_makes_one_card_and_task_per_thread_and_leaves_them_when_a_thread_drops_out(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    answerer, _ = await _person(db_session, "marketing")
    patched = (await api.patch(f"{BASE}/audits/community_scout", json={"agent_id": "scout1", "enabled": True, "owner_id": str(answerer), "watch": " r/ERP \n\n forum.example.com "}, headers=ceo)).json()
    assert patched["watch"] == "r/ERP\nforum.example.com"
    thread = {"title": "How do you cut implementation time?", "thread_url": "https://reddit.com/r/ERP/comments/abc", "platform": "reddit", "question": "How do you cut implementation time?", "suggested_reply": "Start with a template."}
    for _ in range(2):
        run = (await api.post(f"{BASE}/audits/community_scout/run", headers=ceo)).json()
        await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], [thread]), headers=TOKEN)
        await db_session.commit()
    assert studio.calls[0]["query"]["watch"] == ["r/ERP", "forum.example.com"]
    cards = (await db_session.execute(text("SELECT owner_id, status, task_id FROM community_cards"))).all()
    assert len(cards) == 1 and cards[0][0] == answerer and cards[0][1] == "new" and cards[0][2] is not None
    run = (await api.post(f"{BASE}/audits/community_scout/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], []), headers=TOKEN)
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :t"), {"t": cards[0][2]})).scalar() == "open"


async def test_the_reference_pool_check_is_exact_date_and_count_rules_in_the_crm(api, db_session):
    from gtm.modules.advocacy.models import AdvocacyAskRecord, ClientPermissionRecord
    from gtm.modules.marketing_plan import audits_advocacy

    today = utc_now_naive().date()
    good = await make_account(db_session, name="Good Co", domain="good.com")
    nope = await make_account(db_session, name="Nope Co", domain="nope.com")
    tired = await make_account(db_session, name="Tired Co", domain="tired.com")
    old = await make_account(db_session, name="Old Co", domain="old.com")
    db_session.add_all([
        ClientPermissionRecord(account_id=good, kind="reference", status="granted", granted_on=today - timedelta(days=30)),
        ClientPermissionRecord(account_id=tired, kind="reference", status="granted", granted_on=today - timedelta(days=30)),
        ClientPermissionRecord(account_id=old, kind="reference", status="granted", granted_by_name="Ann", granted_on=today - timedelta(days=500)),
        ClientPermissionRecord(account_id=nope, kind="reference", status="requested"),
        *[AdvocacyAskRecord(account_id=tired, kind="reference", asked_on=today - timedelta(days=d)) for d in (1, 5, 9)],
        AdvocacyAskRecord(account_id=nope, kind="reference", asked_on=today - timedelta(days=3)),
    ])
    await db_session.commit()
    out = await audits_advocacy.reference_pool(db_session)
    got = {(r["title"].split(":")[1].strip(), r["fingerprint"].split(":")[2]): r["severity"] for r in out["findings"]}
    assert got[("Nope Co", "no_permission")] == "high"  # asked for, and no permission in force
    assert ("Tired Co", "overused") in got and ("Old Co", "stale_contact") in got
    assert not any(name == "Good Co" and issue != "missing_owner" for name, issue in got)  # a clean customer has only the owner rule to answer to


async def test_the_expansion_sweep_leaves_out_customers_with_an_open_deal_or_a_play_in_hand_before_the_agent_is_called(api, db_session, studio):
    from gtm.modules.expansion.models import ExpansionMilestoneRecord, ExpansionPlayRecord
    from gtm.modules.marketing_plan import audits_advocacy
    from tests.gtm.factories import make_deal

    free = await make_account(db_session, name="Free Co", domain="free.com")
    open_deal = await make_account(db_session, name="Busy Co", domain="busy.com")
    played = await make_account(db_session, name="Played Co", domain="played.com")
    miles = {}
    for account in (free, open_deal, played):
        await make_deal(db_session, account, name=f"Won {account}", stage="closed_won")
        miles[account] = ExpansionMilestoneRecord(account_id=account, kind="go_live", title="Live")
        db_session.add(miles[account])
    await db_session.flush()
    await make_deal(db_session, open_deal, name="Upsell", stage="demo_done")
    db_session.add(ExpansionPlayRecord(account_id=played, milestone_id=miles[played].id, title="Play", status="proposed"))
    await db_session.commit()
    assert [c["name"] for c in await audits_advocacy.expansion_clients(db_session)] == ["Free Co"]


async def test_a_high_finding_about_a_page_blocks_it_until_dismissed_and_the_assurance_report_and_late_check_say_what_ran(api, db_session, studio):
    from gtm.modules.marketing_plan import audits_assurance, findings

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/website_sanity", json={"agent_id": "san1", "enabled": True}, headers=ceo)
    from gtm.modules.marketing_assets.models import AssetRecord

    db_session.add(AssetRecord(asset_key="p-a", title="A", kind="page", url="https://beacon.li/a", status="posted", posted_at=utc_now_naive()))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).json()
    assert studio.calls[-1]["query"]["crm_run_id"] == studio.calls[-1]["query"]["run_id"] == run["id"]  # the site audit agent's request carries run_id and crm_run_id (the same value)
    rows = [{"url": "https://beacon.li/a", "check": "broken_link", "title": "Broken link on /a", "severity": "high", "excerpt": "404", "screenshot_url": "https://shots/1.png", "fingerprint": "a|broken_link"},
            {"url": "https://beacon.li/b", "title": "Typo on /b", "severity": "low", "fingerprint": "b|typo"}]
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], rows), headers=TOKEN)
    await db_session.commit()
    blocking = await findings.open_blocking_findings(db_session, urls=["https://beacon.li/a", "https://beacon.li/b"])
    assert [f.asset_ref for f in blocking] == ["beacon.li/a"] and blocking[0].screenshot_url == "https://shots/1.png"  # only the high one, about a page asked about
    assert await findings.open_blocking_findings(db_session, urls=["https://beacon.li/other"]) == [] and await findings.open_blocking_findings(db_session) == []
    variants = await findings.open_blocking_findings(db_session, urls=["http://www.Beacon.li/a/?utm_source=x#top"])
    assert [f.id for f in variants] == [blocking[0].id]  # trailing slash, case, www, http, query and fragment make no difference
    assert (await findings.gate(db_session, urls=["https://beacon.li/a/"]))["status"] == "blocked"
    assert (await findings.gate(db_session))["status"] == "unchecked"  # nothing given is not 'assured'
    assert (await findings.gate(db_session, urls=["https://beacon.li/other"]))["status"] == "unchecked"  # no claims run yet: unknown, not assured
    await api.post(f"{BASE}/findings/{blocking[0].id}/dismiss", headers=ceo)
    assert await findings.open_blocking_findings(db_session, urls=["https://beacon.li/a"]) == []  # dismissed: unblocked
    assert (await findings.gate(db_session, urls=["https://beacon.li/a"]))["status"] == "unchecked"  # the claims audit has still never run lately
    from gtm.modules.marketing_plan.audit_models import AuditRunRecord as _Run

    for key in ("claims", "claims_site"):
        await db_session.execute(text("INSERT INTO mp_audit_run (id, audit_id, status) SELECT gen_random_uuid(), id, 'succeeded' FROM mp_audit WHERE key = :k"), {"k": key})
    await db_session.commit()
    assert (await findings.gate(db_session, urls=["https://beacon.li/a"]))["status"] == "assured" and _Run
    report = (await api.get(f"{BASE}/audits/assurance", headers=ceo)).json()
    sanity = next(r for r in report["rows"] if r["key"] == "website_sanity")
    assert sanity["new"] == 2 and sanity["open"] == 1 and sanity["low"] == 1 and sanity["runs_this_week"] == 1
    _, ae = await _person(db_session, "ae")
    assert (await api.get(f"{BASE}/audits/assurance", headers=ae)).status_code == 403
    # a weekly audit with an agent but no run this period is late once the grace has passed
    await api.patch(f"{BASE}/audits/ads", json={"agent_id": "ads1", "enabled": True, "schedule": "daily"}, headers=ceo)
    ads = await db_session.scalar(text("SELECT id FROM mp_audit WHERE key = 'ads'"))
    assert ads is not None
    from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
    from sqlalchemy import select

    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "ads"))
    now = utc_now_naive()
    assert await audits_assurance.missed(db_session, audit, now) is True  # no run in the day it is owed
    db_session.add(AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=now - timedelta(hours=1)))
    await db_session.commit()
    assert await audits_assurance.missed(db_session, audit, now) is False


async def test_an_answer_that_does_not_say_it_checked_everything_closes_nothing(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], [{"title": "Tag missing", "url": "https://beacon.li/a"}]), headers=TOKEN)
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], [], complete=False), headers=TOKEN)  # an empty answer from an agent that could not load pages
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM mp_finding"))).scalar() == "open"
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE source = 'audit_finding'"))).scalar() == "open"
    run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    body = _answer(run["id"], [], complete=False)
    body["agent_response"]["result"] = json.dumps({"findings": [], "summary": "ok", "checked": ["https://Beacon.li/a/"]})  # names the page it did check
    await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM mp_finding"))).scalar() == "fixed"


async def test_a_late_audit_is_not_late_while_audits_are_off_and_one_broken_audit_does_not_stop_the_others_or_retry_every_hour(api, db_session, studio, monkeypatch):
    from sqlalchemy import select

    from gtm.modules.marketing_plan import audits_assurance, audits_reports, audits_schedule
    from gtm.modules.marketing_plan.audit_models import AuditRecord

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.patch(f"{BASE}/audits/links", json={"agent_id": "abc", "schedule": "daily"}, headers=ceo)
    await api.patch(f"{BASE}/audits/abm_coverage", json={"schedule": "daily"}, headers=ceo)
    links = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "links"))
    assert await audits_assurance.missed(db_session, links) is False  # the audit switch is off: nothing could run
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)

    async def boom(session, audit):
        raise RuntimeError("odd data")

    monkeypatch.setattr(audits_reports, "compute", boom)
    started = await audits_schedule.run_due(db_session)
    assert "links" in started  # the audit after the broken one still started
    failed = (await db_session.execute(text("SELECT status, error FROM mp_audit_run r JOIN mp_audit a ON a.id = r.audit_id WHERE a.key = 'abm_coverage'"))).all()
    assert len(failed) == 1 and failed[0][0] == "failed" and "RuntimeError" in failed[0][1]
    again = await audits_schedule.run_due(db_session)
    assert "abm_coverage" not in again and "links" not in again  # a failed run counts for the period: no retry every hour


async def test_a_finding_with_nobody_named_goes_to_the_marketing_head_not_to_nobody(api, db_session):
    from gtm.modules.marketing_plan import findings

    owner, ceo = await _person(db_session, "ceo")
    head, _ = await _person(db_session, "marketing_head")
    await db_session.commit()
    assert await findings._owner(db_session, None, None, None, None) == head


async def test_the_event_hooks_start_only_the_audits_set_for_that_moment_and_never_raise(api, db_session, studio, monkeypatch):
    from gtm.modules.marketing_plan import audit_hooks, audits_schedule

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    assert await audit_hooks.before_event(db_session) == []  # audit runs are off
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    assert await audit_hooks.after_import(db_session) == [] and await audit_hooks.after_event(db_session) == []  # no audit is on for those moments yet
    assert await audit_hooks.before_event(db_session) == ["capture"]

    async def broken(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(audits_schedule, "trigger", broken)
    assert await audit_hooks.before_event(db_session) == []  # a failing audit never stops an event


async def test_the_claims_audit_is_sent_the_facts_and_who_may_be_named_and_never_an_anonymised_name(api, db_session, studio):
    import json

    from gtm.modules.client_facts.models import ClientFactRecord as Fact
    from tests.gtm.factories import make_account

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/claims", json={"enabled": True}, headers=ceo)
    named, secret = await make_account(db_session, name="Encore Co"), await make_account(db_session, name="Keka Payroll")
    today = utc_now_naive().date()
    db_session.add_all([
        Fact(account_id=named, named=True, kind="number", claim="Encore cut onboarding from 14 to 6 weeks", value="6 weeks", status="approved", expires_on=today + timedelta(days=90)),
        Fact(account_id=named, named=True, kind="number", claim="Encore saved 200 hours", status="approved", expires_on=today - timedelta(days=5)),  # approved but past its end date: sent, so the agent can flag it
        Fact(account_id=secret, named=False, anonymised_name="a UK payroll provider", kind="number", claim="Keka Payroll went live in 9 weeks", status="approved", source_url="https://x.example/keka-email"),
        Fact(account_id=named, named=True, kind="number", claim="Draft only", status="draft"),
    ])
    await db_session.commit()

    assert (await api.post(f"{BASE}/audits/claims/run", headers=ceo)).status_code == 202
    query = studio.calls[0]["query"]
    facts, clients = query["approved_facts"], query["client_permissions"]
    assert len(facts) == 3 and all(set(f) == {"fact_id", "text", "source_id", "expires_on", "approved_wording", "display_name"} and f["source_id"] == f"fact:{f['fact_id']}" for f in facts)  # the draft is not sent
    assert sorted(f["expires_on"] or "" for f in facts)[0] == "" and any(f["expires_on"] == (today - timedelta(days=5)).isoformat() for f in facts)
    assert {c["display_name"]: c["named"] for c in clients} == {"Encore Co": True, "a UK payroll provider": False}
    flags = {c["display_name"]: c for c in clients}
    assert all({"name_ok", "quote_ok", "numbers_ok", "logo_ok", "notes"} <= set(c) for c in clients)
    assert flags["Encore Co"]["numbers_ok"] is True and flags["a UK payroll provider"]["name_ok"] is False  # a fact signs off its numbers; an anonymised client is never allowed by name
    assert "keka" not in json.dumps(query).lower()  # the anonymised customer's real name is nowhere in what leaves
    assert "approved_facts_truncated" not in query
    other = await api.post(f"{BASE}/audits/links/run", headers=ceo)
    assert other.status_code == 202 and "approved_facts" not in studio.calls[1]["query"]  # only the claims audits carry them


async def test_the_claims_audit_is_sent_what_to_read_today_the_run_and_the_claims_library(api, db_session, studio):
    from gtm.modules.content.models import ContentPieceRecord as Piece

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/claims", json={"enabled": True}, headers=ceo)
    db_session.add_all([Piece(title="Case study", body="Keka Payroll went live in 9 weeks", status="in_review"), Piece(title="Old draft", body="not read", status="draft")])
    await db_session.commit()
    assert (await api.post(f"{BASE}/audits/claims/run", headers=ceo)).status_code == 202
    query = studio.calls[0]["query"]
    assert query["scope"] == "piece" and [i["text"] for i in query["items"]] == ["Case study\n\nKeka Payroll went live in 9 weeks"]  # as written: the agent must see the name to flag it
    assert query["today"] == utc_now_naive().date().isoformat() and query["crm_run_id"]


async def test_the_page_fetcher_reads_only_allowed_https_pages_and_never_raises():
    import httpx

    from gtm.modules.marketing_plan import page_text

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ok":
            return httpx.Response(200, html="<html><head><title>t</title></head><body><script>x()</script><h1>Fast</h1><p>Live in 9 weeks</p></body></html>")
        if request.url.path == "/away":
            return httpx.Response(302, headers={"location": "https://evil.example/x"})
        return httpx.Response(500)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ok = await page_text.fetch("https://www.beacon.li/ok", client=client)
    assert ok["text"] == "Fast Live in 9 weeks" and "error" not in ok
    assert "off the allowed" in (await page_text.fetch("https://beacon.li/away", client=client))["error"]
    assert "500" in (await page_text.fetch("https://beacon.li/bad", client=client))["error"]
    assert (await page_text.fetch("http://beacon.li/ok", client=client))["text"] == "" and (await page_text.fetch("https://evil.example/ok", client=client))["error"]
    await client.aclose()


async def test_an_event_hook_passes_only_the_events_four_facts_into_the_audit_query(api, db_session, studio):
    from gtm.modules.marketing_plan import audit_hooks

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    assert audit_hooks.event_context({"id": "e1", "name": "SaaStr", "date_start": "2026-12-01", "date_end": None, "cost": 9000, "attendees": ["x"]}) == {"id": "e1", "name": "SaaStr", "date_start": "2026-12-01"}
    assert audit_hooks.event_context(None) is None and audit_hooks.event_context({"cost": 1}) is None
    assert await audit_hooks.before_event(db_session, {"id": "e1", "name": "SaaStr", "cost": 9000}) == ["capture"]
    assert studio.calls[-1]["query"]["event"] == {"id": "e1", "name": "SaaStr"}


async def test_an_audit_with_nothing_to_send_makes_no_paid_run_and_live_page_gets_the_posted_pages(api, db_session, studio):
    from gtm.modules.marketing_assets.models import AssetRecord
    from sqlalchemy import select

    from gtm.modules.marketing_plan.audit_models import AuditRunRecord

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/live_page", json={"agent_id": "lp1", "enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/website_sanity", json={"agent_id": "san1", "enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/live_page/run", headers=ceo)).json()
    assert studio.calls == [] and run["status"] == "succeeded" and run["summary"].startswith("No data yet")  # never run blind
    assert (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).status_code == 202 and len(studio.calls) == 1  # Studio adds the sitemap itself, so no CRM page is not "nothing to check"
    for r in (await db_session.scalars(select(AuditRunRecord))).all():
        r.status = "failed"
    await db_session.commit()
    first = AssetRecord(asset_key="p-1", title="One", kind="page", url="https://beacon.li/one", status="posted", posted_at=utc_now_naive())
    db_session.add_all([first, AssetRecord(asset_key="p-2", title="Two", kind="page", url="https://beacon.li/two", status="posted", posted_at=utc_now_naive() - timedelta(days=1)), AssetRecord(asset_key="p-3", title="Draft", kind="page", url="https://beacon.li/d", status="draft")])
    await db_session.commit()
    from gtm.modules.marketing_plan import audits_schedule

    assert await audits_schedule.trigger(db_session, "after_posted", subject={"asset_id": str(first.id)}) == ["live_page"]
    query = studio.calls[-1]["query"]
    assert [p["url"] for p in query["pages"]] == ["https://beacon.li/one"] and query["crm_run_id"] == query["run_id"]


async def test_search_gaps_gets_the_page_level_search_rows_and_skips_with_none(db_session):
    from gtm.modules.google_sync import search_rows
    from gtm.modules.marketing_assets.metrics_models import AssetMetric
    from gtm.modules.marketing_assets.models import AssetRecord
    from gtm.modules.marketing_plan import audits_in_search_gaps

    data, skip = await audits_in_search_gaps.inputs(db_session, None, None)
    assert data == {} and skip.startswith("No data yet: Google Search Console not synced")
    asset = AssetRecord(asset_key="sg-1", title="Page", kind="page", url="https://beacon.li/sg", status="posted")
    db_session.add(asset)
    await db_session.flush()
    monday = search_rows._last_full_monday(utc_now_naive().date())
    db_session.add_all([AssetMetric(asset_id=asset.id, week_start=monday, source="search_console", metric=m, value=v) for m, v in (("clicks", 10), ("impressions", 200), ("position", 4))])
    await db_session.commit()
    data, skip = await audits_in_search_gaps.inputs(db_session, None, None)
    row = data["search_rows"][0]
    assert skip is None and row["url"] == "https://beacon.li/sg" and row["clicks"] == 10 and row["impressions"] == 200 and row["ctr"] == 0.05 and row["position"] == 4.0 and row["week"] == monday.isoformat()
    assert "query" not in row  # page level only


async def test_ads_gets_campaign_rows_from_recent_exports_and_skips_when_none(db_session):
    from gtm.modules.marketing_ads.models import AdExportRecord
    from gtm.modules.marketing_plan import audits_in_ads

    data, skip = await audits_in_ads.inputs(db_session, None, None)
    assert data == {} and skip == "No data yet: no ad export uploaded in the last 35 days (ad card not connected)."
    rows = [{"campaign": "ABM Q4", "date": "2026-11-01", "date_end": "2026-11-07", "spend": "100.50", "currency": "USD", "impressions": 1000, "clicks": 20, "conversions": 2},
            {"campaign": "ABM Q4", "date": "2026-11-08", "date_end": "2026-11-14", "spend": "50", "currency": "USD", "impressions": 1000, "clicks": 10, "conversions": 1}]
    db_session.add_all([AdExportRecord(platform="linkedin", file_name="new.csv", rows=rows, totals={}), AdExportRecord(platform="reddit", file_name="old.csv", rows=[{"campaign": "Old", "spend": "9", "currency": "USD"}], totals={}, created_at=utc_now_naive() - timedelta(days=60))])
    await db_session.commit()
    data, skip = await audits_in_ads.inputs(db_session, None, None)
    assert skip is None and data["ads"] == [{"platform": "linkedin", "campaign": "ABM Q4", "spend": "150.50", "impressions": 2000, "clicks": 30, "ctr": 0.015, "leads": 3, "period_from": "2026-11-01", "period_to": "2026-11-14", "currency": "USD"}]  # the 60-day-old export is not sent

async def test_tier1_propose_is_sent_the_hunt_list_and_candidates_and_asks_for_proposals_and_still_runs_with_no_list(api, db_session, studio):
    from tests.gtm.factories import make_account

    from gtm.modules.accounts.models import AccountRecord

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/tier1_propose", json={"agent_id": "t1p", "enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/tier1_propose/run", headers=ceo)).json()
    assert len(studio.calls) == 1 and run["status"] == "running" and "hunt_list" not in studio.calls[0]["query"] and "proposals" in studio.calls[0]["query"]["callback"]  # an empty hunt list still runs: the agent proposes from scratch
    from sqlalchemy import select

    from gtm.modules.marketing_plan.audit_models import AuditRunRecord

    for r in (await db_session.scalars(select(AuditRunRecord))).all():
        r.status = "failed"
    await db_session.commit()
    top, other, gone = await make_account(db_session, name="Top Co"), await make_account(db_session, name="Pool Co"), await make_account(db_session, name="Out Co")
    for account_id, values in ((top, {"abm_tier": "tier_1"}), (gone, {"abm_excluded_reason": "competitor"})):
        record = await db_session.get(AccountRecord, account_id)
        for k, v in values.items():
            setattr(record, k, v)
    await db_session.commit()
    assert (await api.post(f"{BASE}/audits/tier1_propose/run", headers=ceo)).status_code == 202
    query = studio.calls[-1]["query"]
    assert [r["account"] for r in query["hunt_list"]] == ["Top Co"] and [r["account"] for r in query["candidates"]] == ["Pool Co"]
    assert "proposals" in query["callback"] and set(query["hunt_list"][0]) == {"account", "domain", "tier", "owner", "signals"}


async def test_the_event_audits_are_sent_that_events_data_only_and_skip_with_no_event(api, db_session, studio):
    from datetime import date

    from tests.gtm.factories import make_account

    from gtm.modules.events.models import EventParticipationRecord, EventRecord
    from gtm.modules.marketing_plan import audit_hooks

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/event_fit_score", json={"agent_id": "fit1", "enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/event_review", json={"agent_id": "rev1", "enabled": True}, headers=ceo)
    assert await audit_hooks.after_import(db_session) == ["event_fit_score"]  # no event given: saved with a plain reason, nothing sent
    assert studio.calls == []
    event = EventRecord(name="SaaStr", date_start=date(2026, 12, 1), date_end=date(2026, 12, 3), edition_year=2026)
    db_session.add(event)
    await db_session.flush()
    company = await make_account(db_session, name="Acme")
    db_session.add(EventParticipationRecord(event_id=event.id, company_id=company, edition_year=2026, role="sponsor", confirmed=True, rejected=False))
    await db_session.commit()
    ctx = {"id": str(event.id), "name": "SaaStr", "date_start": "2026-12-01"}
    await audit_hooks.after_import(db_session, ctx)
    data = studio.calls[-1]["query"]["event_data"]
    assert data["event"]["name"] == "SaaStr" and [p["company_id"] for p in data["participants"]] == [str(company)] and data["participants_total"] == 1
    await audit_hooks.after_event(db_session, ctx)
    review = studio.calls[-1]["query"]["event_data"]
    assert review["event"]["id"] == str(event.id) and set(review) == {"event", "previous_edition", "goals", "actuals"}


async def test_a_claims_finding_keeps_the_issue_the_excerpt_the_customer_and_the_wording_to_use(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/claims", json={"enabled": True}, headers=ceo)
    from gtm.modules.content.models import ContentPieceRecord as Piece

    db_session.add(Piece(title="Case study", body="Encore went live in 3 weeks", status="in_review"))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/claims/run", headers=ceo)).json()
    row = {"title": "Encore: unapproved number", "detail": "Says 3 weeks", "severity": "high", "fingerprint": "p|encore|unapproved_number", "asset_ref": "https://beacon.li/cs",
           "issue": "unapproved_number", "excerpt": "went live in 3 weeks", "customer": "Encore Co", "approved_alternative": "went live in 6 weeks", "ignored": "x"}
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], [row]), headers=TOKEN)
    found = (await api.get(f"{BASE}/audits/claims/findings", headers=ceo)).json()
    assert len(found) == 1 and {k: found[0][k] for k in ("issue", "excerpt", "customer", "approved_alternative")} == {"issue": "unapproved_number", "excerpt": "went live in 3 weeks", "customer": "Encore Co", "approved_alternative": "went live in 6 weeks"}
    other = await api.post(f"{BASE}/audits/links/run", headers=ceo)
    assert other.status_code == 202


async def test_an_answer_that_says_error_or_checked_nothing_is_a_run_that_needs_input_not_a_success_with_zero_found(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    kept = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(kept["id"], [{"title": "Tag missing", "url": "https://beacon.li/a"}]), headers=TOKEN)
    await db_session.commit()
    for said in ({"status": "error", "summary": "Unable to audit: the required site-audit input (pages) is missing", "findings": [], "complete": False},
                 {"findings": [], "summary": "I could not access or verify the watched community pages", "checked": [], "complete": False}):
        run = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
        body = _answer(run["id"], [])
        body["agent_response"]["result"] = json.dumps(said)
        await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)
        await db_session.commit()
        row = (await db_session.execute(text("SELECT status, error FROM mp_audit_run WHERE id = :i"), {"i": run["id"]})).one()
        assert row[0] == "failed" and row[1].startswith("Needs input: ") and said["summary"][:30] in row[1]
    assert (await db_session.execute(text("SELECT status FROM mp_finding"))).scalar() == "open"  # nothing was closed by the hollow answers
    ok = (await api.post(f"{BASE}/audits/links/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(ok["id"], [], complete=True), headers=TOKEN)  # a real "all checked, nothing wrong" is still a success
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM mp_audit_run WHERE id = :i"), {"i": ok["id"]})).scalar() == "succeeded"


async def test_the_site_audit_is_sent_at_most_five_live_pages_with_the_rules_facts_and_known_addresses_and_no_real_name_of_an_anonymised_customer(api, db_session, studio):
    from gtm.modules.client_facts.models import ClientFactRecord
    from gtm.modules.marketing_assets.models import AssetRecord

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/site", json={"enabled": True}, headers=ceo)
    first = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert first["status"] == "succeeded" and "the site map has no pages" in first["summary"] and not studio.calls  # no live page: no paid call, in the mock's words
    secret = await make_account(db_session, name="Secretco Pay", domain="secretco.com")
    for n in range(7):
        db_session.add(AssetRecord(asset_key=f"a{n}", title=f"Page {n}", kind="blog" if n else "roi_calculator", url=f"https://beacon.li/p{n}", status="posted"))
    db_session.add(ClientFactRecord(account_id=secret, named=False, anonymised_name="a UK payroll provider", kind="number", claim="Secretco Pay cut cycle time by 40%", status="approved"))
    await db_session.commit()
    await _site_default_meta(db_session)
    await api.post(f"{BASE}/audits/callback", json=_answer(first["id"], []), headers=TOKEN)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert run["status"] == "running"
    sent = studio.calls[-1]["query"]["data"]
    assert 1 <= len(sent["pages"]) <= 3 and all(p["url"].startswith("https://beacon.li/") and p["page_id"] and p["page_type"] in ("blog", "roi_calculator") for p in sent["pages"])
    assert len(sent["known_urls"]) == 7 and sent["max_link_checks"] == 50
    assert sent["naming_rules"]["anonymised"] == [{"label": "a UK payroll provider", "aliases": []}]
    assert sent["approved_facts"] and "Secretco" not in json.dumps(sent)


async def test_the_community_scout_is_sent_the_text_of_the_watched_pages_and_not_run_when_none_can_be_read(api, db_session, studio, monkeypatch):
    from gtm.modules.marketing_plan import audits_in_community_scout as scout_in
    from gtm.modules.marketing_plan import page_text

    assert scout_in.address("r/ERP") == "https://www.reddit.com/r/ERP/new/" and scout_in.address("forum.example.com") == "https://forum.example.com" and scout_in.address("http://a.io/x") == "https://a.io/x" and scout_in.address("not a link") == ""
    assert not await page_text.public_ok("https://127.0.0.1/") and not await page_text.public_ok("http://example.com/") and not await page_text.public_ok("https://localhost/") and not await page_text.public_ok("https://user@example.com/")
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/community_scout", json={"agent_id": "scout1", "enabled": True, "watch": "r/ERP\nforum.example.com"}, headers=ceo)
    seen = []

    async def fake(url, hosts=(), client=None, public=False):
        seen.append((url, public))
        return {"item_id": url, "url": url, "text": "How do you cut implementation time?"} if "reddit" in url else {"item_id": url, "url": url, "text": "", "error": "page answered 403"}

    monkeypatch.setattr(page_text, "fetch", fake)
    run = (await api.post(f"{BASE}/audits/community_scout/run", headers=ceo)).json()
    assert run["status"] == "running" and all(p for _, p in seen)
    sent = studio.calls[-1]["query"]
    assert [p["url"] for p in sent["pages"]] == ["https://www.reddit.com/r/ERP/new/", "https://forum.example.com"] and sent["pages"][0]["text"].startswith("How do you") and sent["pages"][1]["error"] == "page answered 403"
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], []), headers=TOKEN)
    await db_session.commit()

    async def none(url, hosts=(), client=None, public=False):
        return {"item_id": url, "url": url, "text": "", "error": "page answered 403"}

    monkeypatch.setattr(page_text, "fetch", none)
    calls = len(studio.calls)
    run = (await api.post(f"{BASE}/audits/community_scout/run", headers=ceo)).json()
    assert run["status"] == "succeeded" and "none of the watched pages could be read" in run["summary"] and len(studio.calls) == calls


async def test_the_watch_list_fetcher_follows_a_redirect_only_to_another_watched_public_host(monkeypatch):
    import httpx

    from gtm.modules.marketing_plan import page_text

    async def dns(host):  # no DNS in the test: a name is public unless it is a private address
        return [host] if host.startswith("10.") else ["127.0.0.1"] if host == "localhost" else ["93.184.216.34"]

    monkeypatch.setattr(page_text, "resolve", dns)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("user-agent"))
        if request.url.path == "/to-other":
            return httpx.Response(302, headers={"location": "https://other.example/ok"})
        if request.url.path == "/to-stranger":
            return httpx.Response(302, headers={"location": "https://stranger.example/ok"})
        if request.url.path == "/to-private":
            return httpx.Response(302, headers={"location": "https://10.0.0.5/ok"})
        return httpx.Response(200, html="<p>Question here</p>")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    hosts = {"forum.example", "other.example", "10.0.0.5"}
    assert (await page_text.fetch("https://forum.example/to-other", hosts=hosts, client=client, public=True))["text"] == "Question here"
    assert "off the allowed" in (await page_text.fetch("https://forum.example/to-stranger", hosts=hosts, client=client, public=True))["error"]  # a public host that is not on the watch list
    assert "off the allowed" in (await page_text.fetch("https://forum.example/to-private", hosts=hosts, client=client, public=True))["error"]  # on the list or not, a private address is never fetched
    assert (await page_text.fetch("https://localhost/x", hosts={"localhost"}, client=client, public=True))["error"] and all(ua == "BeaconCRM-PageReader/1.0" for ua in seen)
    await client.aclose()


async def test_the_fetcher_connects_to_the_address_it_checked_so_a_name_that_answers_differently_the_second_time_changes_nothing(monkeypatch):
    import httpx

    from gtm.modules.marketing_plan import page_text

    answers = {"rebind.example": [["93.184.216.34"], ["10.0.0.5"]], "hop.example": [["10.0.0.7"]]}  # public first, then private; the redirect target is private at once
    asked = []

    async def dns(host):
        asked.append(host)
        found = answers.get(host) or [["93.184.216.34"]]
        return found.pop(0) if len(found) > 1 else found[0]

    monkeypatch.setattr(page_text, "resolve", dns)
    connected = []

    def handler(request: httpx.Request) -> httpx.Response:
        connected.append((request.url.host, request.headers.get("host"), request.extensions.get("sni_hostname")))
        if request.url.path == "/hop":
            return httpx.Response(302, headers={"location": "https://hop.example/in"})
        return httpx.Response(200, html="<p>Open question</p>")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    got = await page_text.fetch("https://rebind.example/page", hosts={"rebind.example", "hop.example"}, client=client, public=True)
    assert got["text"] == "Open question" and connected == [("93.184.216.34", "rebind.example", "rebind.example")] and asked == ["rebind.example"]  # one lookup; the connection went to the checked address, name kept for Host and TLS
    connected.clear()
    hop = await page_text.fetch("https://other.example/hop", hosts={"other.example", "hop.example"}, client=client, public=True)
    assert "off the allowed" in hop["error"] and connected == [("93.184.216.34", "other.example", "other.example")]  # the redirect target resolves private: refused before any request to it
    assert (await page_text.fetch("https://rebind.example/x", hosts={"rebind.example"}, client=httpx.AsyncClient(follow_redirects=True), public=True))["error"].startswith("the client must not follow")
    await client.aclose()


async def test_website_sanity_is_sent_the_site_audit_payload_and_an_answer_that_is_not_findings_json_needs_input_with_what_it_said(api, db_session, studio):
    from gtm.modules.marketing_assets.models import AssetRecord

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/website_sanity", json={"agent_id": "san1", "enabled": True}, headers=ceo)
    for n in range(8):
        db_session.add(AssetRecord(asset_key=f"w{n}", title=f"W{n}", kind="comparison", url=f"https://beacon.li/w{n}", status="posted"))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).json()
    sent = studio.calls[-1]["query"]["data"]
    assert len(sent["pages"]) == 3 and all(p["page_id"] and p["page_type"] == "comparison" for p in sent["pages"]) and len(sent["known_urls"]) == 8 and sent["max_link_checks"] == 50 and "naming_rules" in sent and "expected" not in sent["pages"][0]
    body = _answer(run["id"], [])
    body["agent_response"]["result"] = "Here is my report:\n\n## Findings\n- Broken link on /w1\n\n```json\n{\"a\": 1}\n``` and ```json\n{\"b\": 2}\n```" + " x" * 300
    await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)
    await db_session.commit()
    row = (await db_session.execute(text("SELECT status, error, output FROM mp_audit_run WHERE id = :i"), {"i": run["id"]})).one()
    assert row[0] == "failed" and row[1].startswith("Needs input: the agent did not answer in the findings format. It said: Here is my report:") and len(row[1].split("It said: ")[1]) <= 300 and "Broken link" in json.dumps(row[2])  # the body is kept
    assert (await db_session.execute(text("SELECT count(*) FROM mp_finding"))).scalar() == 0  # nothing guessed from prose
    other = (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).json()
    empty = {"requestMetadata": {"metadata": {"crm_run_id": other["id"]}}, "status": "completed"}
    await api.post(f"{BASE}/audits/callback", json=empty, headers=TOKEN)
    await db_session.commit()
    assert (await db_session.execute(text("SELECT error FROM mp_audit_run WHERE id = :i"), {"i": other["id"]})).scalar().endswith("It sent no answer text.")


async def test_an_answer_cut_off_mid_string_keeps_the_findings_that_arrived_whole_as_a_partial_run_and_closes_nothing(api, db_session, studio):
    from gtm.modules.marketing_plan import audits_callback

    whole = '{"crm_run_id":"x","findings":[{"title":"Stray a","detail":"alone.a","severity":"medium","fingerprint":"t:1","asset_ref":"https://beacon.li/w1"},{"title":"Spacing","detail":"inannual","severity":"low","fingerprint":"t:2","asset_ref":"https://beacon.li/w2"}],'
    cut = whole + '"summary":"ok","checked":["https://beacon.li/a","https://beacon.li/b","https://beac'
    assert [f["title"] for f in audits_callback.salvage(cut)] == ["Stray a", "Spacing"]
    assert [f["title"] for f in audits_callback.salvage(whole[:-1].rsplit('},{', 1)[0] + '},{"title":"Cu')] == ["Stray a"]  # a finding cut in half is dropped, never completed
    assert audits_callback.salvage("no json here") == [] and audits_callback.salvage(None) == []
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/website_sanity", json={"agent_id": "san1", "enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).json()
    first = _answer(run["id"], [{"title": "Old issue", "detail": "d", "severity": "low", "fingerprint": "t:old", "asset_ref": "https://beacon.li/old"}])
    await api.post(f"{BASE}/audits/callback", json=first, headers=TOKEN)
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).json()
    body = _answer(run["id"], [])
    body["agent_response"]["result"] = cut
    await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)
    await db_session.commit()
    row = (await db_session.execute(text("SELECT status, summary, error, output FROM mp_audit_run WHERE id = :i"), {"i": run["id"]})).one()
    assert row[0] == "succeeded" and row[1] == "Partial: the answer was cut off (2 findings kept); re-run with fewer pages." and row[2] is None and "beac" in json.dumps(row[3])  # the body is kept
    states = dict((await db_session.execute(text("SELECT fingerprint, status FROM mp_finding"))).all())
    assert states == {"t:old": "open", "t:1": "open", "t:2": "open"}  # the earlier finding is not closed by a cut-off answer


async def test_the_same_finding_on_two_pages_makes_two_tasks_that_each_name_their_page(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/website_sanity", json={"agent_id": "san1", "enabled": True}, headers=ceo)
    await _show_findings_at_least(db_session, "low")  # the page-naming of tasks is checked for low findings too
    run = (await api.post(f"{BASE}/audits/website_sanity/run", headers=ceo)).json()
    same = "Remove the publishing-preview placeholder"
    rows = [{"title": same, "detail": "Paste headings above to preview.", "channel": "Blog articles", "severity": "medium", "fingerprint": "t:a", "asset_ref": "https://www.beacon.li/blog/a"},
            {"title": same, "detail": "Paste headings above to preview.", "channel": "Blog articles", "severity": "medium", "fingerprint": "t:b", "url": "https://beacon.li/blog/b/"},
            {"title": "No address given", "detail": "words", "channel": "Blog articles", "severity": "low", "fingerprint": "t:c"},
            {"title": "Check beacon.li/blog/d now", "channel": "Blog articles", "severity": "low", "fingerprint": "t:d", "asset_ref": "beacon.li/blog/d"},
            {"title": "An asset id", "channel": "Blog articles", "severity": "low", "fingerprint": "t:e", "asset_ref": "asset-123"}]
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], rows), headers=TOKEN)
    await db_session.commit()
    got = {r[0]: (r[1], r[2]) for r in (await db_session.execute(text("SELECT f.fingerprint, t.title, t.description FROM mp_finding f JOIN tasks t ON t.id = f.task_id"))).all()}
    assert got["t:a"] == (f"Website sanity check: {same} (/blog/a)", "Page: https://beacon.li/blog/a\n\nPaste headings above to preview.")
    assert got["t:b"][0] == f"Website sanity check: {same} (/blog/b)" and got["t:b"][1].startswith("Page: https://beacon.li/blog/b")
    assert got["t:c"] == ("Website sanity check: No address given", "words")  # no address: as before
    assert got["t:d"] == ("Website sanity check: Check beacon.li/blog/d now", "Page: https://beacon.li/blog/d")  # the title already names the page
    assert got["t:e"] == ("Website sanity check: An asset id", None)  # an asset id is not a page address
    shown = {f["title"] + f["asset_ref"]: f for f in (await api.get(f"{BASE}/audits/website_sanity/findings", headers=ceo)).json() if f["asset_ref"]}
    assert shown[same + "beacon.li/blog/a"]["asset_ref"] == "beacon.li/blog/a"


async def test_only_an_admin_sets_an_audits_agent_id_and_mode_a_marketing_admin_still_saves_the_rest(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)  # a marketing admin by a personal grant: not a system admin
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    refused = await api.patch(f"{BASE}/audits/links", json={"agent_id": "abc123"}, headers=raghav)
    assert refused.status_code == 403 and "Only an admin sets which Studio agent runs an audit" in refused.text
    assert (await api.patch(f"{BASE}/audits/links", json={"mode": "AUDIT"}, headers=raghav)).status_code == 403
    assert (await api.patch(f"{BASE}/audits/links", json={"agent_id": "abc123", "channel": "Site"}, headers=raghav)).status_code == 403  # nothing is half-saved
    kept = next(r for r in (await api.get(f"{BASE}/audits", headers=raghav)).json()["audits"] if r["key"] == "links")
    assert kept["agent_id"] != "abc123" and kept["channel"] != "Site"
    saved = await api.patch(f"{BASE}/audits/links", json={"channel": "Site", "enabled": False, "schedule": "weekly", "schedule_day": 2}, headers=raghav)
    assert saved.status_code == 200 and saved.json()["channel"] == "Site" and saved.json()["enabled"] is False and saved.json()["schedule"] == "weekly"
    done = await api.patch(f"{BASE}/audits/links", json={"agent_id": "abc123", "mode": "AUDIT"}, headers=ceo)
    assert done.status_code == 200 and done.json()["agent_id"] == "abc123" and done.json()["mode"] == "AUDIT"
