"""Notifications: which rules an event reaches, what they say, who hears, and how it gets there."""
from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text, update

from gtm.integrations import google_chat
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent import results, watchlist
from gtm.modules.intent.models import IntentAlertRecord
from gtm.modules.notifications import events, render, rules, schedule, service
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.schemas import RuleAudience, RuleBody, SettingsBody, SpaceBody
from gtm.modules.notifications.vocabulary import EVENTS
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.secrets import seal, unseal
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio, output, account as research_account

NOW = datetime(2026, 10, 29, 12, 0)
WEBHOOK = "https://chat.googleapis.com/v1/spaces/AAAAhigh/messages?key=k&token=t"
_s = NotificationSendRecord


async def sends(session, **filters: Any) -> list[NotificationSendRecord]:
    return list((await session.scalars(select(_s).filter_by(**filters).order_by(_s.channel, _s.created_at).execution_options(populate_existing=True))).all())


async def rule_named(session, key: str) -> NotificationRuleRecord:
    return await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == key).execution_options(populate_existing=True))


async def deal_with_owner(session, *, domain: str = "acme.com", stage: str = "cold", role: str = "ae", **columns: Any):
    owner = await make_user(session, role=role, name="Olu Owner", email=f"olu.{uuid.uuid4().hex[:6]}@beacon.li")
    name = domain.split(".")[0].title()
    company = await make_account(session, name=name, domain=domain)
    deal = await make_deal(session, company, name=f"{name} - Beacon", stage=stage, stage_entered_at=NOW - timedelta(days=12), assigned_to_id=owner, **columns)
    await watchlist.reconcile(session, NOW)
    return owner, company, deal


def trigger(domain: str = "acme.com", deal_id: Any = None, **alert: Any) -> dict[str, Any]:
    return {
        "event": "intent.high_trigger", "idempotency_key": f"high:{domain}:{uuid.uuid4().hex[:6]}", "domain": domain, "deal_id": str(deal_id) if deal_id else None, "intent_score": 9, "trend": "rising", "triggers": [{"title": "New VP", "type": "leadership"}],
        "alert": {
            "title": "New VP of Implementation", "kind": "buying_signal", "why_now": "Started this week", "past_context": "Went cold on timing", "suggested_next_step": "Email the new VP", "evidence": [{"url": "https://example.org/post"}, "javascript:alert(1)"],
            "contacts": [{"name": "Dana Lee", "title": "VP", "phone": "+1 555", "email": "dana@acme.example", "linkedin_url": "https://linkedin.com/in/dana"}], **alert,
        },
    }  # fmt: skip


async def apply(session, *events_: dict[str, Any], now: datetime = NOW) -> None:
    run = StudioRunRecord(job_slot="intent.tracking", status="running", is_test=False, queued_at=now, counts={}, skipped=[])
    await results.apply(session, run, {"events": list(events_)}, now)
    await session.flush()


async def email_of(session, user_id) -> str:
    return (await session.execute(text("select email from users where id = :id"), {"id": user_id})).scalar()


@pytest.fixture(autouse=True)
async def intent_isnt_silent(db_session):
    """Silent mode (spec 31.3) has its own tests. These are about what happens with it off."""
    (await notification_settings.load(db_session)).intent_silent_mode = False
    await db_session.flush()


@pytest.fixture(autouse=True)
def default_webhook(monkeypatch):
    monkeypatch.setattr(get_settings(), "google_chat_webhook_url", "")
    monkeypatch.setattr(get_settings(), "token_encryption_key", "")


async def test_the_starting_rules_and_spaces_are_there(db_session):
    found = {rule.key: rule for rule in (await db_session.scalars(select(NotificationRuleRecord))).all()}
    assert set(found) == {"market_intel", "feedback_received", "feedback_needs_you", "feedback_live", "feedback_roadmap", "deal_highlights", "deal_nudge", "deal_escalation", "deal_day_review", "deal_alerts", "library_links", "training_outstanding", "migration_stopped", "migration_summary_am", "migration_summary_pm", "inbox_paused", "inbox_resumed", "linkedin_paused", "linkedin_resumed", "capacity_short", "contacts_thin", "contacts_to_review", "champion_moved", "active_deal_alert", "high_intent_no_owner", "high_intent_alert", "demos_tomorrow", "pre_event_list", "research_ready", "run_failed_or_short", "run_issues", "backlog_below_floor", "watchtower_calibration", "campaign_missing_data", "event_approval_request", "audit_findings", "content_backlog_low", "marketing_lead_received", "partner_lead_received", "website_lead_new", "partner_lead_late_24h"}
    spaces = {space.key: space for space in (await db_session.scalars(select(ChatSpaceRecord))).all()}
    assert {space.name for space in spaces.values()} == {"High Intent Leads", "Demos tomorrow", "AE daily briefing", "Partner Leads", "Marketing leads", "Partnership leads"}  # Partner Leads: Partnerships (46.10); Marketing leads: lead automation (off, no webhook); Partnership leads: the 24-hour alert (off, no webhook)
    assert found["demos_tomorrow"].chat_space_id == spaces["demos_tomorrow"].id and found["demos_tomorrow"].schedule["time"] == "18:00" and found["demos_tomorrow"].schedule["timezone"] == "Asia/Kolkata"
    assert (found["high_intent_alert"].dedupe_hours, found["high_intent_alert"].followup_hours, found["active_deal_alert"].dedupe_hours) == (336, 48, 168)
    assert found["run_issues"].recipients["emails"] == ["rakesh@beacon.li", "dk@beacon.li"]
    assert found["run_issues"].email_subject == "Sourcing issues: {motion} run {run_id}"
    assert found["backlog_below_floor"].schedule["weekday"] == 0
    assert found["deal_alerts"].enabled is False and found["deal_alerts"].filters == {"dry_run": True} and found["deal_alerts"].chat_space_id == spaces["ae_daily_briefing"].id  # off, and a dry run when it is switched on
    settings = await notification_settings.load(db_session)
    assert "rakesh@beacon.li" in settings.fallback_emails and settings.paused is False


def test_a_line_with_nothing_to_say_goes():
    template = "Why now: {why_now}\nPast context: {past_context}\nOpen: {url}\nPlain line\nNothing behind {nope} goes"
    assert render.fill(template, {"why_now": "Now", "past_context": "", "url": "https://x"}) == "Why now: Now\nOpen: https://x\nPlain line"
    assert render.subject_of("High intent: {company}\n— {trigger}", {"company": "Acme", "trigger": "New VP"}) == "High intent: Acme — New VP"


def test_outside_text_cant_tag_everyone_in_chat_or_inject_html():
    assert render.chat_safe("Hi <users/all> and <https://evil.example|click>") == "Hi ‹users/all› and ‹https://evil.example|click›"
    html = render.email_html("<script>x</script> see https://ok.example/a?b=1 and javascript:alert(1)", "https://crm.example/deals/1", "<b>Why</b>")
    assert "<script>" not in html and "&lt;script&gt;" in html and 'href="https://ok.example/a?b=1"' in html and 'href="javascript' not in html
    assert "Open in CRM" in html and "&lt;b&gt;Why&lt;/b&gt;" in html
    assert "Open in CRM" not in render.email_html("Body", "javascript:alert(1)", None)


def test_only_google_chats_own_addresses_are_webhooks():
    assert google_chat.is_webhook(WEBHOOK)
    assert google_chat.space_id(WEBHOOK) == "AAAAhigh"
    for url in ("https://evil.example/v1/spaces/AAA/messages", "http://chat.googleapis.com/v1/spaces/AAA/messages", "https://chat.googleapis.com/other", "", None):
        assert not google_chat.is_webhook(url)


def test_outside_production_only_allowlisted_spaces_hear(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "staging")
    monkeypatch.setattr(settings, "ae_meeting_reminder_nonprod_chat_spaces", "")
    assert not google_chat.allowed_here(WEBHOOK)
    monkeypatch.setattr(settings, "ae_meeting_reminder_nonprod_chat_spaces", "AAAAother, AAAAhigh")
    assert google_chat.allowed_here(WEBHOOK)
    monkeypatch.setattr(settings, "ae_meeting_reminder_nonprod_chat_spaces", "")
    monkeypatch.setattr(settings, "environment", "production")
    assert google_chat.allowed_here(WEBHOOK)


def test_secrets_are_sealed_with_the_key_and_read_back(monkeypatch):
    from cryptography.fernet import Fernet

    monkeypatch.setattr(get_settings(), "token_encryption_key", Fernet.generate_key().decode())
    sealed = seal(WEBHOOK)
    assert "chat.googleapis" not in sealed and unseal(sealed) == WEBHOOK
    monkeypatch.setattr(get_settings(), "token_encryption_key", Fernet.generate_key().decode())
    assert unseal(sealed) is None
    assert unseal(None) is None and unseal("plain") == "plain"


async def test_a_trigger_on_an_owned_deal_tells_the_space_and_emails_the_owner(db_session):
    owner, _, deal = await deal_with_owner(db_session)
    owner_email = await email_of(db_session, owner)
    await apply(db_session, trigger(deal_id=deal))
    chat = await sends(db_session, channel="chat")
    email = await sends(db_session, channel="email")
    assert [row.rule_name for row in chat] == ["High-intent alert"]
    body = chat[0].body
    assert body.startswith("🔥 HIGH INTENT: Acme — New VP of Implementation\n")
    assert "Owner: Olu Owner · 12 days in stage · Intent 9/10 (rising)" in body and "needs an owner" not in body
    assert "Why now: Started this week" in body and "Past context: Went cold on timing" in body and "Next step: Email the new VP" in body
    assert "Who to contact: Dana Lee, VP · +1 555 · dana@acme.example · https://linkedin.com/in/dana" in body
    assert "Evidence: https://example.org/post\n" in body and "javascript" not in body and f"/deals/{deal}" in body
    assert chat[0].recipients == [owner_email] and chat[0].followup_due_at == NOW + timedelta(hours=48)
    assert [row.recipients for row in email] == [[owner_email]]
    assert email[0].subject == "High intent: Acme — New VP of Implementation"
    assert "You own this." in email[0].body and "Open in CRM" in email[0].html and "Olu Owner" in email[0].body


async def test_the_sdr_hears_when_theres_no_ae_and_an_inactive_owner_doesnt_count(db_session):
    sdr = await make_user(db_session, role="sdr", name="Sam Sdr", email="sam.sdr@beacon.li")
    gone = await make_user(db_session, role="ae", name="Gone", email="gone@beacon.li", is_active=False)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    deal = await make_deal(db_session, company, name="Acme - Beacon", stage="cold", stage_entered_at=NOW - timedelta(days=2), assigned_to_id=gone, sdr_id=sdr)
    await watchlist.reconcile(db_session, NOW)
    await apply(db_session, trigger(deal_id=deal))
    email = await sends(db_session, channel="email")
    assert [row.recipients for row in email] == [["sam.sdr@beacon.li"]] and "SDR" in email[0].body


async def test_nobody_owning_it_tells_the_reviewer_and_tags_the_fallback_list(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    deal = await make_deal(db_session, company, name="Acme - Beacon", stage="cold", stage_entered_at=NOW - timedelta(days=2))
    await watchlist.reconcile(db_session, NOW)
    settings = await notification_settings.load(db_session)
    settings.fallback_emails, settings.sales_reviewers, settings.chat_user_ids = ["a@beacon.li", "b@beacon.li"], ["annie@beacon.li"], {"b@beacon.li": "1234"}
    await apply(db_session, trigger(deal_id=deal))
    chat = await sends(db_session, channel="chat")
    assert [row.rule_name for row in chat] == ["High intent, no owner"]
    assert "Owner: none" in chat[0].body and "needs an owner on priority a@beacon.li <users/1234>" in chat[0].body
    assert [row.recipients for row in await sends(db_session, channel="email")] == [["annie@beacon.li"]]


async def test_an_active_deals_risk_goes_to_its_ae_and_not_twice(db_session):
    owner, _, deal = await deal_with_owner(db_session, stage="demo_done")
    await apply(db_session, trigger(deal_id=deal, kind="deal_risk"))
    rows = await sends(db_session)
    assert {row.rule_name for row in rows} == {"Active deal alert"}
    chat = next(row for row in rows if row.channel == "chat")
    assert chat.body.startswith("⚠️ deal risk: Acme") and "Olu Owner" in chat.body and "<users/" not in chat.body
    assert next(row for row in rows if row.channel == "email").recipients == [await email_of(db_session, owner)]


async def test_a_buying_signal_on_an_active_deal_is_the_ordinary_alert(db_session):
    _, _, deal = await deal_with_owner(db_session, stage="demo_done")
    await apply(db_session, trigger(deal_id=deal))
    assert {row.rule_name for row in await sends(db_session)} == {"High-intent alert"}


async def test_a_champion_moving_emails_the_owner_rakesh_and_annie_only(db_session):
    owner, _, deal = await deal_with_owner(db_session, domain="client.com", stage="closed_won")
    await apply(db_session, trigger(domain="client.com", deal_id=deal, kind="champion_moved", new_account={"company": "Newco", "domain": "newco.io", "person": "Dana Lee", "title": "VP"}))
    rows = await sends(db_session)
    assert {row.channel for row in rows} == {"email"} and {row.rule_name for row in rows} == {"Champion moved"}
    assert {row.recipients[0] for row in rows} >= {await email_of(db_session, owner), "rakesh@beacon.li"}
    assert rows[0].subject == "Champion moved: Dana Lee — Client" and "now works at Newco as VP" in rows[0].body


async def test_the_same_trigger_type_stays_quiet_for_14_days(db_session):
    _, _, deal = await deal_with_owner(db_session)
    await apply(db_session, trigger(deal_id=deal))
    await apply(db_session, trigger(deal_id=deal), now=NOW + timedelta(days=13))
    assert len(await sends(db_session, channel="chat", status="pending")) == 1
    deduped = await sends(db_session, status="deduped")
    assert len(deduped) == 1 and "336 hours" in deduped[0].error
    await apply(db_session, trigger(deal_id=deal), now=NOW + timedelta(days=15))
    assert len(await sends(db_session, channel="chat", status="pending")) == 2


async def test_a_paused_workspace_logs_it_and_sends_nothing(db_session):
    _, _, deal = await deal_with_owner(db_session)
    (await notification_settings.load(db_session)).paused = True
    await apply(db_session, trigger(deal_id=deal))
    rows = await sends(db_session)
    assert [(row.status, row.error) for row in rows] == [("skipped", "Notifications are paused.")]


async def test_a_paused_rule_says_nothing(db_session):
    _, _, deal = await deal_with_owner(db_session)
    (await rule_named(db_session, "high_intent_alert")).enabled = False
    await apply(db_session, trigger(deal_id=deal))
    assert await sends(db_session) == []


async def test_nothing_is_ever_sent_for_do_not_target(db_session):
    assert await service.emit(db_session, "intent.high_trigger", {"do_not_target": True, "tokens": {}}, NOW) == 0
    assert await sends(db_session) == []


async def test_a_rule_filters_on_stage_score_motion_and_owner():
    rule = SimpleNamespace
    assert service.matches(rule(filters={}), {})
    assert not service.matches(rule(filters={"stages": ["cold"]}), {"stage_id": "demo_done"})
    assert service.matches(rule(filters={"stages": ["cold"]}), {"stage_id": "cold"})
    assert not service.matches(rule(filters={"min_score": 8}), {"score": 7})
    assert not service.matches(rule(filters={"min_score": 8}), {})
    assert service.matches(rule(filters={"min_score": 8}), {"score": 8})
    assert not service.matches(rule(filters={"motions": ["M1"]}), {"motion": "M2"})
    assert not service.matches(rule(filters={"owner": "has"}), {})
    assert not service.matches(rule(filters={"owner": "none"}), {"owner": {"email": "a"}})
    assert service.matches(rule(filters={"qualified_below": 12}), {"failed": True, "qualified": 50})
    assert not service.matches(rule(filters={"qualified_below": 12}), {"failed": False, "qualified": 12})
    assert service.matches(rule(filters={"qualified_below": 12}), {"failed": False, "qualified": 11})


async def a_run(session, studio: FakeStudio, result: dict, *, motion: str = "M1", status: str = "succeeded", **fields: Any) -> StudioRunRecord:
    run = await runs.queue_run(session, motion, **fields)
    await runs.tick(session, studio, NOW)
    await session.refresh(run)
    studio.finish(run.execution_id, result, status=status)
    await runs.tick(session, studio, NOW + timedelta(minutes=5))
    await session.refresh(run)
    return run


async def set_people(session, **fields: Any) -> None:
    settings = await notification_settings.load(session)
    for name, value in fields.items():
        setattr(settings, name, value)
    await session.flush()


async def test_a_finished_run_tells_the_reviewer_with_counts_per_motion(db_session):
    await set_people(db_session, sales_reviewers=["annie@beacon.li"])
    await a_run(db_session, FakeStudio(), output([research_account(f"co{index}.com", f"Co {index}") for index in range(14)]))
    rows = await sends(db_session, event="research.ready")
    assert [row.recipients for row in rows] == [["annie@beacon.li"]]
    assert rows[0].subject == "Research ready: Sales Account Sourcing, 14 waiting" and "M1 Enterprise: 14 waiting" in rows[0].body
    assert await sends(db_session, event="run.problem") == []


async def test_a_short_run_and_a_failed_one_tell_the_reviewer_but_never_rakesh_or_deepak(db_session):
    await set_people(db_session, sales_reviewers=["annie@beacon.li", "rakesh@beacon.li", "dk@beacon.li"])
    await a_run(db_session, FakeStudio(), output([research_account("one.com", "One")]))
    rows = await sends(db_session, event="run.problem")
    assert [row.recipients for row in rows] == [["annie@beacon.li"]]
    assert rows[0].subject == "Sourcing run came up short: M1 Enterprise" and "1 found of a target of 20" in rows[0].body

    studio = FakeStudio()
    run = await runs.queue_run(db_session, "M2")
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    studio.finish(run.execution_id, {}, status="failed", error="AI step timed out")
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))
    failed = [row for row in await sends(db_session, event="run.problem") if "failed" in (row.subject or "")]
    assert [row.recipients for row in failed] == [["annie@beacon.li"]] and "AI step timed out" in failed[0].body


async def test_a_run_with_issues_sends_one_email_to_rakesh_and_deepak(db_session):
    issues = [{"round": 2, "step": "research", "type": "output_cut_off", "source_id": "SRC-7", "error": "AI output cut off", "recovered": True}]
    run = await a_run(db_session, FakeStudio(), output([research_account("one.com", "One")], health={"ok": False, "issues": issues}))
    rows = await sends(db_session, event="run.issues")
    assert sorted(row.recipients[0] for row in rows) == ["dk@beacon.li", "rakesh@beacon.li"]
    assert rows[0].subject == f"Sourcing issues: M1 run {run.id}"
    assert "2, research, output_cut_off, SRC-7: AI output cut off" in rows[0].body and str(run.id) in rows[0].body


async def test_a_test_run_sets_nothing_off(db_session):
    await set_people(db_session, sales_reviewers=["annie@beacon.li"])
    await a_run(db_session, FakeStudio(), output([research_account("one.com", "One")]), mock_run=True)
    assert await sends(db_session) == []


async def test_several_runs_are_one_research_ready(db_session):
    await set_people(db_session, sales_reviewers=["annie@beacon.li"])
    studio = FakeStudio()
    first = await runs.queue_run(db_session, "M1")
    second = await runs.queue_run(db_session, "M2")
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(first)
    await db_session.refresh(second)
    studio.finish(first.execution_id, output([research_account("one.com", "One")]))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    assert await sends(db_session, event="research.ready") == []
    studio.finish(second.execution_id, output([research_account("two.com", "Two")]))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=2))
    rows = await sends(db_session, event="research.ready")
    assert len(rows) == 1 and "M1 Enterprise: 1 waiting\nM2 Mid-market & SMB: 1 waiting" in rows[0].body


async def test_a_rework_batch_tells_the_reviewer_once_nothing_is_still_with_studio(db_session):
    await set_people(db_session, sales_reviewers=["annie@beacon.li"])
    for domain, status in (("one.com", "resubmitted"), ("two.com", "rework_requested")):
        db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain=domain, company_name=domain, status=status, resubmitted_at=NOW if status == "resubmitted" else None, research={}, research_history=[], routing_notes=[], review_loop_state="none", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    await schedule.run_due(db_session, NOW + timedelta(hours=1))
    assert await sends(db_session, event="research.ready") == []
    await db_session.execute(update(SourcingAccountRecord).where(SourcingAccountRecord.domain == "two.com").values(status="resubmitted", resubmitted_at=NOW + timedelta(minutes=30)))
    await schedule.run_due(db_session, NOW + timedelta(hours=1))
    rows = await sends(db_session, event="research.ready")
    assert len(rows) == 1 and "A rework batch has come back." in rows[0].body
    await schedule.run_due(db_session, NOW + timedelta(hours=2))
    assert len(await sends(db_session, event="research.ready")) == 1
    # A later run touching a row (say, a routing note) isn't the rework coming back again.
    await db_session.execute(update(SourcingAccountRecord).values(updated_at=NOW + timedelta(hours=3)))
    await schedule.run_due(db_session, NOW + timedelta(hours=4))
    assert len(await sends(db_session, event="research.ready")) == 1


def monday_at(hour: int, minute: int = 5) -> datetime:
    return datetime(2026, 11, 2, hour, minute, tzinfo=ZoneInfo("America/Los_Angeles")).astimezone(timezone.utc).replace(tzinfo=None)


async def test_the_backlog_is_checked_on_monday_morning_and_only_when_short(db_session):
    await schedule.run_due(db_session, monday_at(7))
    assert await sends(db_session, event="backlog.below_floor") == []
    await schedule.run_due(db_session, monday_at(8))
    rows = await sends(db_session, event="backlog.below_floor")
    assert rows and rows[0].subject == "Account Backlog below its floor: 0 of 200" and "rakesh@beacon.li" in {row.recipients[0] for row in rows}
    count = len(rows)
    await schedule.run_due(db_session, monday_at(8, 30))
    assert len(await sends(db_session, event="backlog.below_floor")) == count
    await schedule.run_due(db_session, monday_at(8) + timedelta(days=1))
    assert len(await sends(db_session, event="backlog.below_floor")) == count


async def test_the_demos_digest_fires_at_its_time_once_and_not_while_paused(db_session):
    at_six = datetime(2026, 10, 29, 12, 30)  # 6 PM IST, when the beat schedule used to fire it.
    assert (await schedule.run_due(db_session, at_six - timedelta(minutes=1))).demos is False
    assert (await schedule.run_due(db_session, at_six)).demos is True
    assert (await schedule.run_due(db_session, at_six + timedelta(minutes=1))).demos is False
    (await rule_named(db_session, "demos_tomorrow")).enabled = False
    await db_session.flush()
    assert (await schedule.run_due(db_session, at_six + timedelta(days=1))).demos is False
    (await rule_named(db_session, "demos_tomorrow")).enabled = True
    (await notification_settings.load(db_session)).paused = True
    await db_session.flush()
    assert (await schedule.run_due(db_session, at_six + timedelta(days=2))).demos is False


async def test_the_digest_keeps_using_the_servers_webhook_until_one_is_pasted(db_session, monkeypatch):
    from gtm.modules.notifications.delivery import demos_webhook

    assert await demos_webhook(db_session) is None
    monkeypatch.setattr(get_settings(), "google_chat_webhook_url", WEBHOOK)
    assert await demos_webhook(db_session) == WEBHOOK
    pasted = "https://chat.googleapis.com/v1/spaces/AAAAdemos/messages?key=k&token=t"
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "demos_tomorrow"))
    await rules.change_space(db_session, space.id, SpaceBody(name=space.name, webhook_url=pasted), NOW)
    assert await demos_webhook(db_session) == pasted
    await rules.change_space(db_session, space.id, SpaceBody(name=space.name, enabled=False), NOW)
    assert await demos_webhook(db_session) is None


async def test_nobody_acting_for_48_hours_reposts_tagging_owner_and_fallback(db_session):
    owner, _, deal = await deal_with_owner(db_session)
    await set_people(db_session, fallback_emails=["rakesh@beacon.li"])
    await apply(db_session, trigger(deal_id=deal))
    await db_session.execute(update(_s).where(_s.channel == "chat").values(status="sent"))
    await db_session.commit()
    await schedule.run_due(db_session, NOW + timedelta(hours=47))
    assert len(await sends(db_session, channel="chat")) == 1
    await schedule.run_due(db_session, NOW + timedelta(hours=49))
    rows = await sends(db_session, channel="chat")
    assert len(rows) == 2
    repost = rows[1]
    assert repost.body.startswith("⏰ Nobody has acted on this in 48 hours.") and f"{await email_of(db_session, owner)} rakesh@beacon.li" in repost.body and "<users/" not in repost.body
    await schedule.run_due(db_session, NOW + timedelta(hours=50))
    assert len(await sends(db_session, channel="chat")) == 2


@pytest.mark.parametrize("acted", ["next_step", "activity", "assigned", "resolved", "snoozed"])
async def test_acting_on_the_alert_stops_the_repost(db_session, acted):
    _, _, deal = await deal_with_owner(db_session)
    await apply(db_session, trigger(deal_id=deal))
    await db_session.execute(update(_s).where(_s.channel == "chat").values(status="sent"))
    later = NOW + timedelta(hours=1)
    if acted == "next_step":
        await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(next_step_updated_at=later))
    if acted == "activity":
        await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(last_activity_at=later))
    if acted == "assigned":
        await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(assigned_to_id=await make_user(db_session, role="ae")))
    if acted == "resolved":
        await db_session.execute(update(IntentAlertRecord).where(IntentAlertRecord.deal_id == deal).values(status="resolved"))
    if acted == "snoozed":
        await db_session.execute(update(IntentAlertRecord).where(IntentAlertRecord.deal_id == deal).values(snoozed_until=(NOW + timedelta(days=9)).date()))
    await db_session.commit()
    await schedule.run_due(db_session, NOW + timedelta(hours=49))
    assert len(await sends(db_session, channel="chat")) == 1


async def test_a_digest_rule_holds_things_for_its_time_and_sends_them_as_one(db_session):
    _, _, deal = await deal_with_owner(db_session)
    rule = await rule_named(db_session, "high_intent_alert")
    rule.timing, rule.schedule, rule.dedupe_hours = "digest", {"time": "09:00", "timezone": "UTC", "weekday": 0}, 0
    await db_session.flush()
    await apply(db_session, trigger(deal_id=deal), trigger(deal_id=deal))
    assert {row.status for row in await sends(db_session)} == {"waiting"}
    await schedule.run_due(db_session, datetime(2026, 10, 30, 8, 59))
    assert {row.status for row in await sends(db_session)} == {"waiting"}
    await schedule.run_due(db_session, datetime(2026, 10, 30, 9, 1))
    chat = await sends(db_session, channel="chat", status="pending")
    assert len(chat) == 1 and chat[0].body.count("HIGH INTENT") == 2
    email = await sends(db_session, channel="email", status="pending")
    assert len(email) == 1 and email[0].subject == "High-intent alert: 2 updates"
    assert len(await sends(db_session, status="in_digest")) == 4


async def test_a_pre_event_alert_reaches_attendees_and_the_space(db_session):
    user = await make_user(db_session, role="ae", name="Gia Going", email="gia@beacon.li")
    fired = await events.pre_event(db_session, uuid.uuid4(), "TSIA World", 14, "2026-11-14", "Las Vegas", [user], ["Acme: Sponsor, Hot, owner Olu. We know Dana Lee (VP)"], NOW)
    assert fired == 2
    email = (await sends(db_session, channel="email"))[0]
    assert email.recipients == ["gia@beacon.li"] and email.subject == "TSIA World in 14 days: who's taking part" and "Acme: Sponsor, Hot, owner Olu. We know Dana Lee (VP)" in email.body and "You're going to this event." in email.body
    assert "📍 TSIA World is in 14 days (2026-11-14, Las Vegas)" in (await sends(db_session, channel="chat"))[0].body


async def test_the_marketing_alert_rules_start_off_and_send_nothing_until_switched_on(db_session):
    keys = ("audit_findings", "content_backlog_low")
    for key in keys:
        rule = await rule_named(db_session, key)
        assert rule.enabled is False and rule.chat_space_id is None and not rule.recipients
        assert render.unknown_tokens("\n".join([rule.chat_template or ""]), EVENTS[rule.event].tokens) == []
    assert await events.audit_findings(db_session, "AI answers monitor", uuid.uuid4(), ["Beacon missing"], "Vinay", NOW) == 0
    assert await events.content_backlog_low(db_session, 3, 6, 5, NOW) == 0
    assert await sends(db_session) == []


async def test_an_audit_with_no_findings_tells_nobody_even_when_its_rule_is_on(db_session):
    (await rule_named(db_session, "audit_findings")).send_email = False
    (await rule_named(db_session, "audit_findings")).enabled = True
    assert await events.audit_findings(db_session, "Site audit", uuid.uuid4(), [], None, NOW) == 0


async def test_a_calibration_emails_rakesh(db_session):
    await events.calibration(db_session, "Pravalika", uuid.uuid4(), NOW)
    rows = await sends(db_session)
    assert [row.recipients for row in rows] == [["rakesh@beacon.li"]] and rows[0].subject == "Watchtower calibration from Pravalika"


async def chat_row(session, *, space: ChatSpaceRecord | None = None, status: str = "pending", **fields: Any) -> NotificationSendRecord:
    row = _s(id=uuid.uuid4(), rule_name="Rule", event="intent.high_trigger", channel="chat", chat_space_id=space.id if space else None, recipients=[], body="Hello", payload={}, status=status, created_at=NOW, **fields)
    session.add(row)
    await session.flush()
    return row


async def space_with(session, *, webhook: str | None = WEBHOOK, enabled: bool = True) -> ChatSpaceRecord:
    space = ChatSpaceRecord(id=uuid.uuid4(), name="Space", webhook_sealed=seal(webhook) if webhook else None, enabled=enabled, created_at=NOW, updated_at=NOW)
    session.add(space)
    await session.flush()
    return space


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    from app.config import settings

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")


async def test_the_tick_posts_what_is_queued_once(db_session, production, monkeypatch):
    from app.tasks.notifications import deliver_pending

    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    row = await chat_row(db_session, space=await space_with(db_session))
    assert await deliver_pending(db_session) == 1
    posted.assert_awaited_once_with(WEBHOOK, "Hello")
    await db_session.refresh(row)
    assert row.status == "sent" and row.sent_at is not None
    assert await deliver_pending(db_session) == 0
    posted.assert_awaited_once()


async def test_a_pause_stops_what_is_already_queued_but_not_a_test(db_session, production, monkeypatch):
    from app.tasks.notifications import deliver_pending

    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    space = await space_with(db_session)
    queued = await chat_row(db_session, space=space)
    test = await chat_row(db_session, space=space)
    test.is_test = True
    (await notification_settings.load(db_session)).paused = True
    await db_session.flush()
    assert await deliver_pending(db_session) == 1
    posted.assert_awaited_once()
    await db_session.refresh(queued)
    await db_session.refresh(test)
    assert (queued.status, queued.error) == ("skipped", "Notifications are paused.") and test.status == "sent"


async def test_a_chat_failure_retries_then_gives_up_and_never_leaks_the_address(db_session, production, monkeypatch):
    from app.tasks.notifications import deliver_pending

    monkeypatch.setattr(google_chat, "post", AsyncMock(side_effect=google_chat.ChatError("Google Chat answered 500.")))
    row = await chat_row(db_session, space=await space_with(db_session))
    for expected in ("pending", "pending", "failed"):
        await deliver_pending(db_session)
        await db_session.refresh(row)
        assert row.status == expected
    assert row.attempts == 3 and row.error == "Google Chat answered 500."


@pytest.mark.parametrize(("kwargs", "problem"), [({"webhook": None}, "no webhook"), ({"enabled": False}, "switched off")])
async def test_a_space_that_cant_be_posted_to_says_why(db_session, production, monkeypatch, kwargs, problem):
    from app.tasks.notifications import deliver_pending

    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    row = await chat_row(db_session, space=await space_with(db_session, **kwargs))
    await deliver_pending(db_session)
    await db_session.refresh(row)
    assert row.status == "skipped" and problem in row.error
    posted.assert_not_awaited()


async def test_staging_doesnt_post_to_a_real_space(db_session, monkeypatch):
    from app.tasks.notifications import deliver_pending

    monkeypatch.setattr(get_settings(), "environment", "staging")
    monkeypatch.setattr(get_settings(), "ae_meeting_reminder_nonprod_chat_spaces", "")
    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    row = await chat_row(db_session, space=await space_with(db_session))
    await deliver_pending(db_session)
    await db_session.refresh(row)
    assert row.status == "skipped" and "allowlisted" in row.error
    posted.assert_not_awaited()


def email_row(to: str = "olu@beacon.li") -> NotificationSendRecord:
    return _s(id=uuid.uuid4(), rule_name="Rule", event="intent.high_trigger", channel="email", recipients=[to], subject="Subject", body="Text", html="<p>Text</p>", payload={}, status="pending", created_at=NOW)


async def test_email_goes_through_the_report_sender(db_session, production, monkeypatch):
    import app.services.report_delivery as report_delivery
    from app.tasks.notifications import deliver_pending

    sent = AsyncMock(return_value=[{"to": "olu@beacon.li", "status": "sent"}])
    monkeypatch.setattr(report_delivery, "deliver_report", sent)
    row = email_row()
    db_session.add(row)
    await db_session.flush()
    assert await deliver_pending(db_session) == 1
    assert sent.await_args.kwargs == {"recipients": ["olu@beacon.li"], "subject": "Subject", "body": "Text", "html_body": "<p>Text</p>", "from_name": "Beacon CRM"}
    await db_session.refresh(row)
    assert row.status == "sent"


async def test_a_report_sender_not_connected_is_a_failure_that_says_so(db_session, production, monkeypatch):
    import app.services.report_delivery as report_delivery
    from app.tasks.notifications import deliver_pending

    monkeypatch.setattr(report_delivery, "deliver_report", AsyncMock(return_value=[{"status": "not_configured", "error": "Report sender Gmail account is not connected in Settings."}]))
    row = email_row()
    db_session.add(row)
    await db_session.flush()
    await deliver_pending(db_session)
    await db_session.refresh(row)
    assert (row.status, row.error) == ("pending", "Report sender Gmail account is not connected in Settings.")


async def test_staging_only_emails_allowlisted_addresses(db_session, monkeypatch):
    import app.services.report_delivery as report_delivery
    from app.config import settings
    from app.tasks.notifications import deliver_pending

    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "SALES_REPORT_NONPROD_RECIPIENTS", "tester@beacon.li")
    sent = AsyncMock(return_value=[{"to": "tester@beacon.li", "status": "sent"}])
    monkeypatch.setattr(report_delivery, "deliver_report", sent)
    real, tester = email_row("real@beacon.li"), email_row("tester@beacon.li")
    db_session.add_all([real, tester])
    await db_session.flush()
    await deliver_pending(db_session)
    await db_session.refresh(real)
    await db_session.refresh(tester)
    assert real.status == "skipped" and "allowlisted" in real.error and tester.status == "sent"
    sent.assert_awaited_once()


async def test_a_chosen_mailbox_sends_instead_of_the_report_sender(db_session, production, monkeypatch):
    import app.services.report_delivery as report_delivery
    import app.tasks.notifications as tasks

    report = AsyncMock()
    monkeypatch.setattr(report_delivery, "deliver_report", report)
    mailbox = AsyncMock(return_value={"status": "sent"})
    monkeypatch.setattr(tasks, "_send_from_mailbox", mailbox)
    await set_people(db_session, sender_mailbox="annie@beacon.li")
    row = email_row()
    db_session.add(row)
    await db_session.flush()
    await tasks.deliver_pending(db_session)
    mailbox.assert_awaited_once()
    assert mailbox.await_args.args[1:3] == ("annie@beacon.li", "olu@beacon.li")
    report.assert_not_awaited()


async def test_a_lost_send_isnt_sent_again(db_session, production, monkeypatch):
    from app.tasks.notifications import deliver_pending

    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    row = await chat_row(db_session, space=await space_with(db_session), status="sending")
    await db_session.execute(update(_s).where(_s.id == row.id).values(created_at=datetime.utcnow() - timedelta(hours=1)))
    await db_session.commit()
    await deliver_pending(db_session)
    await db_session.refresh(row)
    assert row.status == "failed" and "may or may not" in row.error
    posted.assert_not_awaited()


def test_the_digest_left_the_beat_schedule_and_the_tick_joined_it():
    from app.celery_app import celery_app

    schedule_ = celery_app.conf.beat_schedule
    assert "send-ae-meeting-reminder-daily" not in schedule_
    assert schedule_["notifications-tick"]["task"] == "app.tasks.notifications.notifications_tick"


def body_for(**fields: Any) -> RuleBody:
    return RuleBody(**{"name": "New rule", "event": "research.ready", "send_email": True, "email_subject": "Subject {section}", "email_template": "Body", "recipients": RuleAudience(emails=["A@Beacon.li"]), **fields})


def _migration():
    path = next(Path(__file__).resolve().parents[2].glob("alembic/versions/190_*.py"))
    spec = importlib.util.spec_from_file_location("migration_190", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_starting_rule_only_uses_tokens_it_can_fill():
    for rule in _migration()._rules("annie@beacon.li", "john@beacon.li"):
        text_of_rule = "\n".join(rule.get(field) or "" for field in ("chat_template", "email_subject", "email_template"))
        assert render.unknown_tokens(text_of_rule, EVENTS[rule["event"]].tokens) == [], rule["key"]
        assert "{" not in render.fill(text_of_rule, {}), rule["key"]


@pytest.mark.asyncio
async def test_a_template_token_the_rule_cant_fill_is_refused(db_session):
    with pytest.raises(Unprocessable, match=r"\{note\} isn't something this rule can fill in"):
        await rules.add_rule(db_session, body_for(event="research.ready", email_template="Research: {note}"), NOW)
    with pytest.raises(Unprocessable, match=r"\{company\} isn't"):
        await rules.add_rule(db_session, body_for(event="research.ready", email_subject="About {company}"), NOW)
    await rules.add_rule(db_session, body_for(event="research.ready", email_template="Research for {section}: {counts}", email_subject="{section}", name="Allowed"), NOW)


async def test_rules_are_checked_when_saved(db_session):
    for fields, problem in (
        ({"event": "nope"}, "sets this rule off"), ({"send_email": False}, "chat space, email"), ({"email_subject": " "}, "subject"), ({"chat_space_id": uuid.uuid4(), "chat_template": "x"}, "doesn't exist"), ({"chat_space_id": uuid.uuid4()}, "chat message is empty"),
        ({"recipients": RuleAudience(emails=["not an email"])}, "isn't an email"), ({"schedule": {"time": "9am"}}, "look like 09:00"), ({"schedule": {"time": "09:00", "timezone": "Mars/Base"}}, "isn't a time zone"),
    ):  # fmt: skip
        with pytest.raises(Unprocessable, match=problem):
            await rules.add_rule(db_session, body_for(**fields), NOW)
    await rules.add_rule(db_session, body_for(), NOW)
    saved = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.name == "New rule"))
    assert saved.recipients == {"emails": ["a@beacon.li"]} and saved.key is None


async def test_a_starting_rule_can_be_paused_but_not_deleted_or_repurposed(db_session):
    rule = await rule_named(db_session, "research_ready")
    with pytest.raises(Conflict, match="paused"):
        await rules.delete_rule(db_session, rule.id)
    with pytest.raises(Conflict, match="keeps its trigger"):
        await rules.change_rule(db_session, rule.id, body_for(event="run.problem", email_subject="Run {motion}"), NOW)
    await rules.switch_rule(db_session, rule.id, False, NOW)
    assert (await rule_named(db_session, "research_ready")).enabled is False


async def test_a_custom_rule_runs_beside_the_exclusive_ones_and_can_be_deleted(db_session):
    await rules.add_rule(db_session, body_for(name="Tell finance", event="intent.high_trigger", email_template="{company}", email_subject="{company}"), NOW)
    _, _, deal = await deal_with_owner(db_session)
    await apply(db_session, trigger(deal_id=deal))
    assert {row.rule_name for row in await sends(db_session)} == {"High-intent alert", "Tell finance"}
    custom = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.name == "Tell finance"))
    await rules.delete_rule(db_session, custom.id)
    assert await db_session.get(NotificationRuleRecord, custom.id) is None


async def test_a_space_can_only_save_a_real_webhook_and_never_reads_it_back(db_session):
    with pytest.raises(Unprocessable, match="Google Chat webhook"):
        await rules.add_space(db_session, SpaceBody(name="Bad", webhook_url="https://evil.example/hook"), NOW)
    await rules.add_space(db_session, SpaceBody(name="Good", webhook_url=WEBHOOK), NOW)
    view = await rules.overview(db_session, can_edit=True, now=NOW)
    good = next(space for space in view.spaces if space.name == "Good")
    assert good.has_webhook and not good.uses_server_webhook and WEBHOOK not in view.model_dump_json()
    await rules.change_space(db_session, good.id, SpaceBody(name="Renamed"), NOW)  # No address sent: the saved one stays.
    assert unseal((await db_session.get(ChatSpaceRecord, good.id)).webhook_sealed) == WEBHOOK


async def test_a_space_a_rule_uses_or_relies_on_cant_be_deleted(db_session):
    seeded = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "high_intent"))
    with pytest.raises(Conflict, match="Switch it off"):
        await rules.delete_space(db_session, seeded.id)
    space = await space_with(db_session)
    await rules.add_rule(db_session, body_for(chat_space_id=space.id, chat_template="Hi"), NOW)
    with pytest.raises(Conflict, match="still posts here"):
        await rules.delete_space(db_session, space.id)


async def test_a_test_send_goes_to_whoever_pressed_it_and_tags_nobody(db_session):
    rule = await rule_named(db_session, "high_intent_alert")
    result = await rules.test_rule(db_session, rule.id, "me@beacon.li", NOW)
    assert result.queued == 2
    rows = await sends(db_session)
    assert all(row.is_test for row in rows)
    email = next(row for row in rows if row.channel == "email")
    assert email.recipients == ["me@beacon.li"] and email.subject.startswith("[Test] High intent: Acme Example")
    chat = next(row for row in rows if row.channel == "chat")
    assert chat.body.startswith("[Test] 🔥 HIGH INTENT: Acme Example") and "<users/" not in chat.body and "Sample Owner" in chat.body and chat.followup_due_at is None


async def test_every_rule_can_be_test_sent(db_session):
    for rule in (await db_session.scalars(select(NotificationRuleRecord))).all():
        if rule.event not in EVENTS:
            continue  # the old LinkedIn pause rules: see the orphan test below
        if EVENTS[rule.event].built_in and rule.event != "demos.digest":
            continue  # the CRM writes these lead posts itself; their test is the chat space's Test (see the starting lead rules test)
        assert (await rules.test_rule(db_session, rule.id, "me@beacon.li", NOW)).queued >= 1, rule.key


async def test_a_rule_for_an_event_that_no_longer_exists_still_lists_saves_and_switches_off(db_session):
    """14 Nov: the LinkedIn pause and resume events left the code, but their rule rows (migrations 216 and 451) stay in the database until a clean-up.
    The Notifications screen must still list them, save the other rules, switch the orphans off, and the scheduler must not trip on them."""
    orphans = [await rule_named(db_session, key) for key in ("linkedin_paused", "linkedin_resumed")]
    assert all(rule.event not in EVENTS for rule in orphans)
    view = await rules.overview(db_session, can_edit=True, now=NOW)
    assert {rule.key for rule in view.rules} >= {"linkedin_paused", "linkedin_resumed", "research_ready"}
    assert not {event.key for event in view.events} & {rule.event for rule in orphans}
    # Another rule still saves, and so does a switch on an orphan.
    other = await rule_named(db_session, "research_ready")
    await rules.change_rule(db_session, other.id, body_for(event="research.ready", name="Renamed"), NOW)
    assert (await rule_named(db_session, "research_ready")).name == "Renamed"
    await rules.switch_rule(db_session, orphans[0].id, False, NOW)
    assert (await rule_named(db_session, "linkedin_paused")).enabled is False
    # Editing or testing an orphan itself says plainly why not, rather than failing.
    with pytest.raises(Unprocessable, match="no longer sends"):
        await rules.test_rule(db_session, orphans[1].id, "me@beacon.li", NOW)
    with pytest.raises(Unprocessable, match="switch it off"):
        await rules.change_rule(db_session, orphans[1].id, body_for(event=orphans[1].event), NOW)
    # An orphan is never due, even as an enabled digest rule on the scheduler's tick, and nothing is sent for it.
    orphans[1].enabled, orphans[1].timing = True, "digest"
    await db_session.flush()
    assert schedule.due_on(orphans[1], NOW) is None
    await schedule.run_due(db_session, NOW + timedelta(hours=1))
    assert not [row for row in await sends(db_session) if row.rule_name == orphans[1].name]


async def test_a_rule_that_can_reach_nobody_says_so(db_session):
    await set_people(db_session, partner_reviewers=[], sales_reviewers=[], fallback_emails=[])
    view = {rule.key: rule for rule in (await rules.overview(db_session, can_edit=True, now=NOW)).rules}
    assert "no webhook" in view["high_intent_alert"].problem
    assert "No reviewers" in view["research_ready"].problem
    assert "fallback list is empty" in view["champion_moved"].problem
    assert view["run_issues"].problem is None


async def test_settings_are_for_people_who_manage_alerts(api, db_session):
    ae = await make_user(db_session, role="ae")
    admin = await make_user(db_session, role="admin", email="ada@beacon.li")
    await db_session.commit()
    assert (await api.get("/api/v2/notifications", headers=bearer(token_for(ae, role="ae")))).status_code == 403
    headers = bearer(token_for(admin, role="admin"))
    view = (await api.get("/api/v2/notifications", headers=headers)).json()
    assert view["can_edit"] is True and len(view["rules"]) == 41 and {event["key"] for event in view["events"]} >= {"intent.high_trigger", "demos.digest"}

    body = {**view["settings"], "paused": True, "fallback_emails": ["Annie@Beacon.li", "annie@beacon.li"]}
    saved = await api.put("/api/v2/notifications/settings", json=body, headers=headers)
    assert saved.json()["settings"]["paused"] is True and saved.json()["settings"]["fallback_emails"] == ["annie@beacon.li"]
    bad = {**view["settings"], "fallback_emails": ["nope"]}
    assert (await api.put("/api/v2/notifications/settings", json=bad, headers=headers)).status_code == 422

    rule = next(item for item in view["rules"] if item["key"] == "research_ready")
    assert (await api.patch(f"/api/v2/notifications/rules/{rule['id']}", json={"enabled": False}, headers=headers)).status_code == 200
    tested = await api.post(f"/api/v2/notifications/rules/{rule['id']}/test", headers=headers)
    assert tested.status_code == 202
    log = (await api.get("/api/v2/notifications/sends", headers=headers)).json()
    assert log["total"] == 1 and log["items"][0]["recipients"] == ["ada@beacon.li"] and log["items"][0]["is_test"] is True
    assert (await api.get("/api/v2/notifications/sends?send_status=failed", headers=headers)).json()["total"] == 0


async def test_testing_a_space_posts_now_and_says_how_it_went(api, db_session, monkeypatch):
    admin = await make_user(db_session, role="admin", name="Ada")
    space = await space_with(db_session)
    bare = await space_with(db_session, webhook=None)
    await db_session.commit()
    headers = bearer(token_for(admin, role="admin"))
    monkeypatch.setattr(get_settings(), "environment", "production")
    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    good = (await api.post(f"/api/v2/notifications/spaces/{space.id}/test", headers=headers)).json()
    assert good["ok"] is True and "Ada" in posted.await_args.args[1]
    assert (await api.post(f"/api/v2/notifications/spaces/{bare.id}/test", headers=headers)).json()["ok"] is False
    monkeypatch.setattr(google_chat, "post", AsyncMock(side_effect=google_chat.ChatError("Google Chat answered 404.")))
    assert (await api.post(f"/api/v2/notifications/spaces/{space.id}/test", headers=headers)).json() == {"ok": False, "detail": "Google Chat answered 404."}
    monkeypatch.setattr(get_settings(), "environment", "staging")
    assert "allowlisted" in (await api.post(f"/api/v2/notifications/spaces/{space.id}/test", headers=headers)).json()["detail"]


async def test_settings_saved_keep_the_shape(db_session):
    await rules.save_settings(db_session, SettingsBody(sender_mailbox=" Annie@Beacon.li ", chat_user_ids={" A@B.co ": " 123 ", "c@d.co": " "}), NOW)
    settings = await notification_settings.load(db_session)
    assert settings.sender_mailbox == "annie@beacon.li" and settings.chat_user_ids == {"a@b.co": "123"}


async def test_a_high_intent_alert_reaches_the_ae_and_the_accounts_sdr_one_each(db_session):
    """Spec 48.6: only one of the pair has Sales Navigator, and both act on what it finds."""
    owner, company, deal = await deal_with_owner(db_session)
    sdr = await make_user(db_session, role="sdr", name="Sam Sdr", email=f"sam.{uuid.uuid4().hex[:6]}@beacon.li")
    await db_session.execute(text("UPDATE companies SET sdr_id = :sdr WHERE id = :id"), {"sdr": sdr, "id": company})
    await apply(db_session, trigger(deal_id=deal))
    email = await sends(db_session, channel="email")
    assert sorted(row.recipients[0] for row in email) == sorted([await email_of(db_session, owner), await email_of(db_session, sdr)])
    assert all(len(row.recipients) == 1 for row in email)


async def test_the_lead_posts_are_starting_rules_pointing_where_they_always_went(db_session):
    spaces = {space.key: space for space in (await db_session.scalars(select(ChatSpaceRecord))).all() if space.key}
    found = {key: await rule_named(db_session, key) for key in ("marketing_lead_received", "partner_lead_received", "website_lead_new", "partner_lead_late_24h")}
    assert all(rule.enabled and rule.chat_template == "" and not rule.send_email for rule in found.values())
    assert found["marketing_lead_received"].chat_space_id == spaces["marketing_leads"].id
    assert found["partner_lead_received"].chat_space_id == spaces["partner_leads"].id
    assert found["partner_lead_late_24h"].chat_space_id == spaces["partnership_leads"].id
    assert found["website_lead_new"].chat_space_id == spaces["marketing_leads"].id and found["website_lead_new"].chat_space_by_workspace == {"partner": str(spaces["partner_leads"].id)}
    assert (await rule_named(db_session, "deal_highlights")).chat_space_by_workspace == {}  # no 'Partner Briefs' space with a webhook here: highlights keep going to Partner Leads
    with pytest.raises(Unprocessable, match="Test on the chat space"):
        await rules.test_rule(db_session, found["partner_lead_received"].id, "me@beacon.li", NOW)


async def _highlights(session, workspace_name: str):
    await service.emit(session, "deal.highlights", {"workspace": workspace_name, "owner": None, "dedupe": uuid.uuid4().hex, "tokens": {"highlights": "Acme Tue 10:00", "meeting": "Acme and Beacon", "url": "https://x"}}, NOW)
    await session.flush()
    return [row for row in await sends(session, channel="chat") if row.event == "deal.highlights"]


async def _partner_picker(session, *, webhook: str | None = WEBHOOK, enabled: bool = True):
    leads = await session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partner_leads"))
    leads.webhook_sealed, leads.enabled = seal(WEBHOOK), True
    briefs = await space_with(session, webhook=webhook, enabled=enabled)
    briefs.name = "Partner Briefs"
    rule = await rule_named(session, "deal_highlights")
    rule.chat_space_by_workspace = {"partner": str(briefs.id)}
    await session.flush()
    return leads, briefs


async def test_a_partner_side_space_chosen_on_a_rule_takes_that_sides_chat_only(db_session):
    leads, briefs = await _partner_picker(db_session)
    rows = await _highlights(db_session, "partner")
    assert [row.chat_space_id for row in rows] == [briefs.id]


async def test_an_unchosen_partner_side_still_posts_to_partner_leads(db_session):
    leads = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partner_leads"))
    leads.webhook_sealed, leads.enabled = seal(WEBHOOK), True
    await db_session.flush()
    assert [row.chat_space_id for row in await _highlights(db_session, "partner")] == [leads.id]


@pytest.mark.parametrize("kwargs", [{"webhook": None}, {"enabled": False}])
async def test_a_chosen_space_that_cant_be_posted_to_falls_back_to_partner_leads(db_session, kwargs):
    leads, _ = await _partner_picker(db_session, **kwargs)
    assert [row.chat_space_id for row in await _highlights(db_session, "partner")] == [leads.id]


async def test_the_sales_side_ignores_the_partner_pick(db_session):
    _, briefs = await _partner_picker(db_session)
    sales_space = (await rule_named(db_session, "deal_highlights")).chat_space_id
    rows = await _highlights(db_session, "sales")
    assert briefs.id not in [row.chat_space_id for row in rows] and [row.chat_space_id for row in rows] == [sales_space]


async def test_a_rule_saves_per_side_spaces_only_for_events_that_have_sides_and_needs_no_template_for_a_built_in_post(db_session):
    space = await space_with(db_session)
    quiet = {"send_email": False, "email_subject": "", "email_template": ""}
    await rules.add_rule(db_session, body_for(event="deal.highlights", chat_space_id=space.id, chat_template="{highlights}", chat_space_by_workspace={"partner": space.id}, **quiet), NOW)
    await rules.add_rule(db_session, body_for(event="research.ready", chat_space_id=space.id, chat_template="{section}", chat_space_by_workspace={"partner": space.id}, **quiet), NOW)
    by_event = {rule.event: rule for rule in (await db_session.scalars(select(NotificationRuleRecord).where(NotificationRuleRecord.name == "New rule"))).all()}
    assert by_event["deal.highlights"].chat_space_by_workspace == {"partner": str(space.id)} and by_event["research.ready"].chat_space_by_workspace == {}
    await rules.add_rule(db_session, body_for(event="lead.partner_received", chat_space_id=space.id, **quiet), NOW)  # no message to write: the CRM words it
    with pytest.raises(Unprocessable, match="chat message is empty"):
        await rules.add_rule(db_session, body_for(event="deal.nudge", chat_space_id=space.id, **quiet), NOW)
    with pytest.raises(Unprocessable, match="doesn't exist"):
        await rules.add_rule(db_session, body_for(event="deal.highlights", chat_template="{url}", chat_space_by_workspace={"partner": uuid.uuid4()}, **quiet), NOW)


async def test_the_posts_the_crm_writes_follow_their_rules_choice_and_switch(db_session):
    from gtm.modules.intake import side

    leads = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partner_leads"))
    leads.webhook_sealed, leads.enabled = seal(WEBHOOK), True
    elsewhere = await space_with(db_session)
    rule = await rule_named(db_session, "partner_lead_received")
    space, on = await service.post_space(db_session, "partner_lead_received", None, side.PARTNER_SPACE)
    assert on and space.id == leads.id  # the seeded choice is the space it has always used
    rule.chat_space_id = elsewhere.id
    space, on = await service.post_space(db_session, "partner_lead_received", None, side.PARTNER_SPACE)
    assert on and space.id == elsewhere.id  # chosen in Settings
    elsewhere.enabled = False
    space, on = await service.post_space(db_session, "partner_lead_received", None, side.PARTNER_SPACE)
    assert on and space.id == leads.id  # chosen space off: today's behaviour
    rule.enabled = False
    assert await service.post_space(db_session, "partner_lead_received", None, side.PARTNER_SPACE) == (None, False)
    website = await rule_named(db_session, "website_lead_new")
    website.chat_space_by_workspace = {"partner": str(await _usable_space(db_session))}
    space, _ = await service.post_space(db_session, "website_lead_new", "partner", side.PARTNER_SPACE)
    assert str(space.id) == website.chat_space_by_workspace["partner"]


async def _usable_space(session):
    return (await space_with(session)).id
