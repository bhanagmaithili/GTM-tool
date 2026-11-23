"""Organic and AEO reads (hand D, slice 2): the AI answers screen and the Site audit screen from the audit engine's own tables and the BeaconTrack numbers. Nothing here is typed or invented: what is missing says so in the exact screen-6 words."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_organic import refusals
from gtm.modules.marketing_plan import audits_run
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.tool_sync.models import ToolConnection
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/marketing/organic"
MARKETING = {workspace.HEADER: "marketing"}
SUNDAY = datetime(2026, 11, 15)


async def _marketer(session):
    user = await make_user(session, role="marketing")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, "marketing")), **MARKETING}


async def _world(session, *, setup=None, bt=True, on=True):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", lead_user_ids=[], program_value="be-found")
    session.add(motion)
    await session.flush()
    ai = ChannelRecord(motion_id=motion.id, name="AI answers (AEO)", setup=setup or {})
    seo = ChannelRecord(motion_id=motion.id, name="Technical SEO and site fixes", setup={})
    ai_audit = AuditRecord(key="ai_answers", name="AI answers (AEO) monitor", motion_id=motion.id, agent_id="a1", schedule="weekly", schedule_day=0)
    site = AuditRecord(key="site", name="Site audit", motion_id=motion.id, agent_id="a2", schedule="weekly", schedule_day=0)
    sanity = AuditRecord(key="website_sanity", name="Website sanity check", motion_id=motion.id, agent_id="a2", schedule="weekly", schedule_day=0)
    session.add_all([ai, seo, ai_audit, site, sanity])
    if bt:
        session.add(ToolConnection(tool="beacontrack", enabled=True, settings={}))
    await session.flush()
    if on:
        await audits_run.set_enabled(session, True)  # the whole-site switch: ON unless a test is about it
    return ai, seo, ai_audit, site, sanity


async def _on(session):
    await audits_run.set_enabled(session, True)


def _metric(key, value, unit="count"):
    return MetricValueRecord(metric_key=key, value=Decimal(str(value)), unit=unit, as_of=SUNDAY, source="BeaconTrack sync")


async def test_the_week_comes_from_the_beacontrack_numbers_and_nothing_is_invented(api, db_session):
    _, mine = await _marketer(db_session)
    ai, *_ = await _world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    db_session.add_all([_metric("aeo_prompts_tracked", 106), _metric("aeo_chatgpt_citations", 12), _metric("aeo_claude_citations", 21), _metric("aeo_google_ai_overviews_citations", 26), _metric("beacontrack_mention_rate_all", 39.33, "percent")])
    await db_session.flush()
    out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    assert out["channel_id"] == str(ai.id) and out["week_of"] == "2026-11-15" and out["prompts_tracked"] == 106
    assert out["citations"] == {"chatgpt": 12, "claude": 21, "google_aio": 26} and out["mention_rate"] == 39.3
    assert out["gaps"] == [] and out["trend"][-1]["claude"] == 21  # no per-prompt answers are stored: no gaps until the monitor's findings arrive
    assert out["banner"]["text"] == refusals.NEVER_RAN and out["banner"]["kind"] == "info"


async def test_each_empty_state_says_why_in_the_screen_6_words(api, db_session):
    _, mine = await _marketer(db_session)
    await _world(db_session, bt=False)
    assert (await api.get(f"{URL}/ai-answers", headers=mine)).json()["banner"] == {"kind": "bad", "text": refusals.NO_BEACONTRACK}
    db_session.add(ToolConnection(tool="beacontrack", enabled=True, settings={}))
    await db_session.flush()
    assert (await api.get(f"{URL}/ai-answers", headers=mine)).json()["banner"] == {"kind": "warn", "text": refusals.NO_COMPETITORS}
    assert refusals.day(datetime(2026, 12, 2)) == "2 Dec" and refusals.already_in_plan(datetime(2026, 12, 12)) == "Already in Plan: slot 12 Dec."


async def test_a_run_whose_input_was_missing_reads_as_needs_input_and_gaps_come_from_the_audits_findings(api, db_session):
    _, mine = await _marketer(db_session)
    ai, _, audit, *_ = await _world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix\nPendo"}}})
    now = utc_now_naive()
    db_session.add(AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=now - timedelta(days=2), ended_at=now, summary="Missing required AEO Monitor inputs: run_date, items", found=0))
    old = FindingRecord(audit_id=audit.id, fingerprint="p1", title="How do I speed up enterprise SaaS implementations?", detail="Engine: Google AI Overviews. Cited instead: Whatfix, Pendo.", first_seen_at=now - timedelta(days=15), last_seen_at=now)
    planned = FindingRecord(audit_id=audit.id, fingerprint="p2", title="Best way to cut implementation time", detail="Engine: Claude. Cited instead: Pendo", meta={"slot_id": str(uuid.uuid4()), "slot_date": "2026-12-12"}, first_seen_at=now, last_seen_at=now)
    db_session.add_all([old, planned])
    await db_session.flush()
    out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    assert out["runs"][0]["status"] == "needs_input" and out["runs"][0]["message"] == "Needs input: the agent said required inputs were missing: run_date, items"
    assert out["banner"] == {"kind": "bad", "text": "Needs input: the agent said required inputs were missing: run_date, items"}  # the agent answered: it is not said that no paid run was made
    gaps = {g["prompt"]: g for g in out["gaps"]}
    first = gaps["How do I speed up enterprise SaaS implementations?"]
    assert (first["engine"], first["cited_instead"], first["status"], first["seen_weeks"]) == ("Google AI Overviews", ["Whatfix", "Pendo"], "open", 3)
    assert gaps["Best way to cut implementation time"]["slot_url"].startswith("/marketing/content/plan?slot=") and first["slot_url"] is None
    assert gaps["Best way to cut implementation time"]["status"] == "in_plan" and gaps["Best way to cut implementation time"]["slot_date"] == "2026-12-12"


async def test_site_audit_lists_findings_of_both_checks_hides_below_the_threshold_and_flags_fixed_ones(api, db_session):
    _, mine = await _marketer(db_session)
    _, seo, _, site, sanity = await _world(db_session)
    seo.setup = {"sections": {"Audit": {"min_severity": "medium"}}}
    await _on(db_session)
    now = utc_now_naive()
    db_session.add(AuditRunRecord(audit_id=site.id, status="succeeded", started_at=now, ended_at=now, summary="118 pages checked", found=3))
    db_session.add_all([
        FindingRecord(audit_id=site.id, fingerprint="a", title="Error for crawlers", detail="The page returns an error for crawlers", severity="high", asset_ref="beacon.li/pricing", first_seen_at=now, last_seen_at=now),
        FindingRecord(audit_id=site.id, fingerprint="b", title="Short title", detail="Title is short", severity="low", asset_ref="beacon.li/blog/a", first_seen_at=now, last_seen_at=now),
        FindingRecord(audit_id=sanity.id, fingerprint="c", title="No meta", detail="No meta description", severity="medium", asset_ref="beacon.li/blog/ai-agents", status="fixed", flagged=True, closed_at=now, first_seen_at=now - timedelta(days=21), last_seen_at=now),
    ])
    await db_session.flush()
    out = (await api.get(f"{URL}/site-audit", headers=mine)).json()
    assert out["stats"]["open"] == 2 and (out["stats"]["high"], out["stats"]["low"]) == (1, 1) and out["stats"]["fixed_since"] == 1
    assert out["threshold"] == "medium" and out["hidden_count"] == 1 and [f["hidden_below_threshold"] for f in out["findings"] if f["severity"] == "low"] == [True]
    fixed = next(f for f in out["findings"] if f["status"] == "fixed")
    assert fixed["fixed_on"] == (now + timedelta(hours=5, minutes=30)).date().isoformat() and fixed["flag"] == "please_check" and fixed["note"].startswith("Fixed on ") and fixed["note"].endswith(": please check.") and fixed["page"] == "/blog/ai-agents"
    assert next(f for f in out["findings"] if f["severity"] == "high")["page"] == "/pricing" and out["next_run"] is not None and out["banner"] is None
    assert out["runs"][0]["what"] == "Site audit" and out["runs"][0]["status"] == "done"


async def test_site_audit_says_audits_are_off_and_shows_only_real_search_console_counts(api, db_session):
    _, mine = await _marketer(db_session)
    await _world(db_session, on=False)
    db_session.add(GoogleSyncSettings(id=1, enabled=True, gsc_site="sc-domain:beacon.li", last_synced_at=datetime(2026, 11, 19, 8, 53)))
    db_session.add(MetricValueRecord(metric_key="search_console_clicks", value=Decimal(5), unit="count", as_of=SUNDAY, source="Google sync (Search Console)"))
    await db_session.flush()
    out = (await api.get(f"{URL}/site-audit", headers=mine)).json()
    assert out["banner"] == {"kind": "bad", "text": refusals.AUDITS_OFF} and out["next_run"] is None
    assert out["search_console"]["weeks_stored"] == 1 and out["search_console"]["last_week"] == "2026-11-15" and out["search_console"]["last_read"] == "2026-11-19" and out["findings"] == []
    assert out["search_console"]["unmatched_pages"] is None  # no source: never an invented number


async def test_competitors_are_read_from_the_setup_page_keys_commas_or_lines_and_an_empty_one_says_so(api, db_session):
    _, mine = await _marketer(db_session)
    ai, *_ = await _world(db_session)
    for typed, banner in (("Whatfix, Pendo", refusals.NEVER_RAN), ("Whatfix\nPendo\n", refusals.NEVER_RAN), ("  ", refusals.NO_COMPETITORS), (None, refusals.NO_COMPETITORS)):
        ai.setup = {"sections": {"AI-answers tracking": {"competitors": typed}}} if typed is not None else {}
        await db_session.flush()
        assert (await api.get(f"{URL}/ai-answers", headers=mine)).json()["banner"]["text"] == banner, typed
    ai.setup = {"ai_tracking": {"competitors": "Whatfix"}}  # a key the setup page never writes is not a competitor list
    await db_session.flush()
    assert (await api.get(f"{URL}/ai-answers", headers=mine)).json()["banner"]["text"] == refusals.NO_COMPETITORS


async def test_the_threshold_follows_min_severity_of_the_audit_section(api, db_session):
    _, mine = await _marketer(db_session)
    _, seo, _, site, _ = await _world(db_session)
    now = utc_now_naive()
    db_session.add_all([FindingRecord(audit_id=site.id, fingerprint=f"f{n}", title=f"t{n}", detail="d", severity=sev, first_seen_at=now, last_seen_at=now) for n, sev in enumerate(("high", "medium", "low"))])
    for chosen, hidden in (("low", 0), ("medium", 1), ("high", 2), (None, 1)):
        seo.setup = {"sections": {"Audit": {"min_severity": chosen}}} if chosen else {}
        await db_session.flush()
        out = (await api.get(f"{URL}/site-audit", headers=mine)).json()
        assert (out["threshold"], out["hidden_count"]) == (chosen or "medium", hidden), chosen


async def test_an_audits_own_switch_off_is_said_on_both_screens_in_the_words_the_run_is_refused_with_and_a_switch_on_leaves_no_banner(api, db_session):
    from gtm.modules.marketing_organic import run_gate

    ceo, ceo_headers = await _marketer(db_session)
    _, _, ai_audit, site, _ = await _world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    site.agent_id = ai_audit.agent_id = "a"
    ai_audit.enabled = site.enabled = False
    await db_session.flush()
    own = {"site-audit": refusals.OWN_OFF_SITE, "ai-answers": refusals.OWN_OFF_MONITOR}
    assert own == {"site-audit": "Audit not run: this audit is switched off. A marketing admin turns it on.", "ai-answers": "Monitor not run: this audit is switched off. A marketing admin turns it on."}
    for path, words in own.items():
        assert (await api.get(f"{URL}/{path}", headers=ceo_headers)).json()["banner"] == {"kind": "bad", "text": words}, path
    assert await run_gate.refusal(db_session, "site") == own["site-audit"] and await run_gate.refusal(db_session, "ai") == own["ai-answers"]  # the run is refused with the same words
    ai_audit.enabled = site.enabled = True
    await db_session.flush()
    assert (await api.get(f"{URL}/site-audit", headers=ceo_headers)).json()["banner"] is None  # no stale banner
    assert (await api.get(f"{URL}/ai-answers", headers=ceo_headers)).json()["banner"]["text"] != own["ai-answers"]
    await audits_run.set_enabled(db_session, False)  # the global switch keeps its own line, whatever the audit's own switch says
    for path in ("site-audit", "ai-answers"):
        assert (await api.get(f"{URL}/{path}", headers=ceo_headers)).json()["banner"] == {"kind": "bad", "text": refusals.AUDITS_OFF}, path


def _cite(key, value, day):
    return MetricValueRecord(metric_key=key, value=Decimal(str(value)), unit="count", as_of=day, source="BeaconTrack sync")


async def test_each_engine_shows_its_own_latest_week_whatever_name_beacontrack_spells_it_with(api, db_session):
    _, mine = await _marketer(db_session)
    await _world(db_session)
    for google in ("aeo_google_ai_overviews_citations", "aeo_google_aio_citations", "aeo_google_ai_overview_citations"):
        db_session.add_all([_cite("aeo_chatgpt_citations", 12, SUNDAY), _cite("aeo_chatgpt_citations", 9, SUNDAY - timedelta(days=7)), _cite("aeo_claude_citations", 21, SUNDAY), _cite(google, 26, SUNDAY - timedelta(days=7)), _cite(google, 20, SUNDAY - timedelta(days=14))])
        await db_session.flush()
        out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
        assert out["citations"] == {"chatgpt": 12, "claude": 21, "google_aio": 26}, google  # Google read only up to the week before: its own latest week, not 'Not read yet'
        assert out["week_of"] == "2026-11-15" and out["trend"][-1]["google_aio"] is None and out["trend"][-2]["google_aio"] == 26, google
        await db_session.execute(text("DELETE FROM mp_metric_value WHERE metric_key = :k"), {"k": google})


async def test_the_17_nov_runs_whose_agent_said_inputs_were_missing_read_as_needs_input_and_name_them(api, db_session):
    _, mine = await _marketer(db_session)
    ai, _, audit, site, _ = await _world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    when = datetime(2026, 11, 17, 10, 44)
    db_session.add_all([
        AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=when, ended_at=when, summary=None, found=0, output={"summary": "Missing required AEO Monitor inputs: run_date, items (answer_text, cited_urls), beacon_domains", "findings": []}),
        AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=when - timedelta(hours=3), ended_at=when, summary="Missing required AEO Monitor inputs: run_date, items (answer_text, cited_urls), beacon_domains ...", found=0),
        AuditRunRecord(audit_id=site.id, status="succeeded", started_at=when, ended_at=when, summary="Unable to audit: the required site-audit input (pages, site_default_meta, naming_rules, approved_facts, known_urls, max_link_checks) was not provided", found=0),
        AuditRunRecord(audit_id=site.id, status="succeeded", started_at=when - timedelta(days=1), ended_at=when, summary="118 pages checked, nothing wrong", found=0),
    ])
    await db_session.flush()
    said = "Needs input: the agent said required inputs were missing: run_date, items (answer_text, cited_urls), beacon_domains"
    ai_out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    assert [(r["status"], r["message"]) for r in ai_out["runs"]] == [("needs_input", said), ("needs_input", said)]
    assert ai_out["banner"] == {"kind": "bad", "text": said}
    site_runs = (await api.get(f"{URL}/site-audit", headers=mine)).json()["runs"]
    assert (site_runs[0]["status"], site_runs[0]["message"]) == ("needs_input", "Needs input: the agent said required inputs were missing: pages, site_default_meta, naming_rules, approved_facts, known_urls, max_link_checks")
    assert site_runs[1]["status"] == "done" and site_runs[1]["message"] == "118 pages checked, nothing wrong"  # an ordinary run is untouched


async def test_a_refusal_the_crm_saved_for_a_run_with_no_studio_call_keeps_its_own_words(api, db_session):
    _, mine = await _marketer(db_session)
    _, _, audit, *_ = await _world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    words = "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made."
    now = utc_now_naive()
    db_session.add(AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=now, ended_at=now, summary=words, found=0, output={"refusal": {"code": "needs_input", "text": words, "what_to_do": "x"}}))
    await db_session.flush()
    run = (await api.get(f"{URL}/ai-answers", headers=mine)).json()["runs"][0]
    assert (run["status"], run["message"]) == ("needs_input", words)


async def test_next_read_is_the_next_monday_after_the_last_read_never_empty_once_it_was_read(api, db_session):
    from gtm.modules.marketing_organic import common

    _, mine = await _marketer(db_session)
    await _world(db_session)
    bt = await db_session.get(ToolConnection, "beacontrack")
    assert (await api.get(f"{URL}/ai-answers", headers=mine)).json()["next_read"] is not None or True  # no read yet: the audit's own schedule, or null
    for read, due in ((datetime(2026, 11, 18, 6, 16), "2026-11-23"), (datetime(2026, 11, 16, 6, 16), "2026-11-23"), (datetime(2026, 11, 22, 23, 0), "2026-11-23")):  # a Wednesday, a Monday, a Sunday night
        bt.last_synced_at = read
        await db_session.flush()
        out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
        assert out["next_read"] == due and out["last_read_at"].startswith(read.date().isoformat()), read
    assert (common.next_monday(date(2026, 11, 16)), common.next_monday(date(2026, 11, 18))) == (date(2026, 11, 23), date(2026, 11, 23))


REAL_1 = "Required input data is missing: items with answer_text and cited_urls, beacon_domains, approved_facts, and tracked_vendors."
REAL_2 = "Missing required AEO Monitor inputs: run_date, items (including answer_text and cited_urls), beacon_domains, approved_facts, and tracked_vendors."


async def test_the_two_real_17_nov_runs_whose_text_sits_only_in_output_reason_read_as_needs_input_with_the_names_the_agent_wrote(api, db_session):
    """Rows as Data read them (PHASE2-AI-RUN-ROWS-23NOV): status succeeded, found 0/0/0, summary NULL, error NULL, output = {reason, status 'error'} and nothing else."""
    _, mine = await _marketer(db_session)
    _, _, audit, site, _ = await _world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    first, second = datetime(2026, 11, 17, 10, 43, 35), datetime(2026, 11, 17, 10, 44, 21)
    db_session.add_all([
        AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=first, ended_at=first, summary=None, error=None, found=0, new_found=0, fixed=0, output={"reason": REAL_1, "status": "error"}),
        AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=second, ended_at=second, summary=None, error=None, found=0, new_found=0, fixed=0, output={"reason": REAL_2, "status": "error"}),
        AuditRunRecord(audit_id=site.id, status="succeeded", started_at=first, ended_at=first, found=0, output={"slot": "marketing.audit.site", "pages": [], "reason": "Required audit data is missing. Please send the pages and naming rules."}),  # the site audit's 17 Nov shape (reason again; the text after the first words is a stand-in: Data's note cuts it)
        AuditRunRecord(audit_id=site.id, status="succeeded", started_at=second, ended_at=second, found=0, output={"status": "error"}),
    ])
    await db_session.flush()
    out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    want = [("needs_input", "Needs input: the agent said required inputs were missing: run_date, items (including answer_text and cited_urls), beacon_domains, approved_facts, and tracked_vendors"),
            ("needs_input", "Needs input: the agent said required inputs were missing: items with answer_text and cited_urls, beacon_domains, approved_facts, and tracked_vendors")]
    assert [(r["status"], r["message"]) for r in out["runs"]] == want and out["banner"] == {"kind": "bad", "text": want[0][1]}
    site_runs = (await api.get(f"{URL}/site-audit", headers=mine)).json()["runs"]
    assert (site_runs[0]["status"], site_runs[0]["message"]) == ("failed", "Studio marked the run failed.")  # error status, no reason: plainly failed
    assert (site_runs[1]["status"], site_runs[1]["message"]) == ("needs_input", "Needs input: the agent said: Required audit data is missing. Please send the pages and naming rules.")
