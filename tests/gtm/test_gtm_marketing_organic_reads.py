"""Organic and AEO reads (hand D, slice 2): the AI answers screen and the Site audit screen from the audit engine's own tables and the BeaconTrack numbers. Nothing here is typed or invented: what is missing says so in the exact screen-6 words."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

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


async def _world(session, *, setup=None, bt=True):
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
    assert out["runs"][0]["status"] == "needs_input" and "Missing required" in out["runs"][0]["message"]
    assert out["banner"]["kind"] == "bad" and out["banner"]["text"].startswith("Needs input:") and out["banner"]["text"].endswith("No paid run was made.")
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
    assert fixed["fixed_on"] == now.date().isoformat() and fixed["flag"] == "please_check" and fixed["note"].startswith("Fixed on ") and fixed["note"].endswith(": please check.") and fixed["page"] == "/blog/ai-agents"
    assert next(f for f in out["findings"] if f["severity"] == "high")["page"] == "/pricing" and out["next_run"] is not None and out["banner"] is None
    assert out["runs"][0]["what"] == "Site audit" and out["runs"][0]["status"] == "done"


async def test_site_audit_says_audits_are_off_and_shows_only_real_search_console_counts(api, db_session):
    _, mine = await _marketer(db_session)
    await _world(db_session)
    db_session.add(MetricValueRecord(metric_key="search_console_clicks", value=Decimal(5), unit="count", as_of=SUNDAY, source="Google sync (Search Console)"))
    await db_session.flush()
    out = (await api.get(f"{URL}/site-audit", headers=mine)).json()
    assert out["banner"] == {"kind": "bad", "text": refusals.AUDITS_OFF} and out["next_run"] is None
    assert out["search_console"]["weeks_stored"] == 1 and out["search_console"]["last_read"] == "2026-11-15" and out["findings"] == []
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
