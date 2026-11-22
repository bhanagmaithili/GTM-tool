# ruff: noqa: F811
"""Hand C slice 2: the Audit > Run setting drives the site audits' schedule, the next-run time, and the read model the Site audit screen is built on (stats, hidden line, runs with the mock's words)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, text

from gtm.modules.marketing_plan import audits_schedule, audits_setting, audits_view
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from tests.gtm.test_gtm_audit_site_input import ROWS, _ready, _site_finding_run
from tests.gtm.test_gtm_marketing_audits import BASE, TOKEN, _answer, _show_findings_at_least, studio  # noqa: F401 - the fixture

MON = datetime(2026, 11, 23, 3, 0)  # a Monday, 08:30 IST
WED = datetime(2026, 11, 25, 9, 0)


async def _site(db_session) -> AuditRecord:
    return await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))


async def _set_run(db_session, run):
    await db_session.execute(text("UPDATE mp_channel SET setup = jsonb_set(coalesce(setup, '{}'::jsonb), '{sections}', coalesce(setup->'sections', '{}'::jsonb) || jsonb_build_object('Audit', coalesce(setup->'sections'->'Audit', '{}'::jsonb) || jsonb_build_object('run', CAST(:r AS text))))"), {"r": run})
    await db_session.commit()


async def test_the_run_setting_is_weekly_by_default_and_monthly_when_the_channel_says_so(api, db_session, studio):
    await _ready(api, db_session)
    await _show_findings_at_least(db_session, "medium")
    site = await _site(db_session)
    assert (await audits_setting.read(db_session, site)).run == "weekly" and await audits_schedule.effective(db_session, site) == ("weekly", 0)
    await _set_run(db_session, "monthly")
    assert (await audits_setting.read(db_session, site)).run == "monthly" and await audits_schedule.effective(db_session, site) == ("monthly", None)


async def test_a_monthly_site_audit_is_due_once_a_month_and_other_audits_keep_their_own_schedule(api, db_session, studio):
    await _ready(api, db_session)
    await _show_findings_at_least(db_session, "medium")
    await _set_run(db_session, "monthly")
    site = await _site(db_session)
    await api.patch(f"{BASE}/audits/site", json={"schedule": "weekly", "schedule_day": 0}, headers=(await _person_headers(db_session)))  # the audit row still says weekly: the channel's Run wins
    due_on_wed = {a.key for a in await audits_schedule.due(db_session, WED)}
    assert "site" in due_on_wed  # nothing ran this month yet
    db_session.add(AuditRunRecord(audit_id=site.id, status="succeeded", started_at=datetime(2026, 11, 2, 1, 0), ended_at=datetime(2026, 11, 2, 1, 5)))
    await db_session.commit()
    assert "site" not in {a.key for a in await audits_schedule.due(db_session, WED)}  # a monthly audit that ran on the 2nd is not due on the 25th (a weekly one would be)
    assert await audits_schedule.next_run(db_session, site, WED) == datetime(2026, 12, 1)
    other = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "links"))
    assert await audits_schedule.effective(db_session, other) == (other.schedule, other.schedule_day)


async def _person_headers(db_session):
    from tests.gtm.test_gtm_marketing_control import _person

    _, ceo = await _person(db_session, "ceo")
    return ceo


async def test_next_run_is_this_mondays_start_until_something_ran_then_next_mondays(api, db_session, studio):
    await _ready(api, db_session)
    site = await _site(db_session)
    assert await audits_schedule.next_run(db_session, site, MON) == datetime(2026, 11, 23)  # nothing ran this week: due now
    db_session.add(AuditRunRecord(audit_id=site.id, status="succeeded", started_at=datetime(2026, 11, 23, 0, 40), ended_at=datetime(2026, 11, 23, 0, 45)))
    await db_session.commit()
    assert await audits_schedule.next_run(db_session, site, MON) == datetime(2026, 11, 30)
    site.enabled = False
    assert await audits_schedule.next_run(db_session, site, MON) is None  # off: it will not run by itself


async def test_the_summary_counts_what_a_person_is_shown_and_says_what_is_hidden(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    await _show_findings_at_least(db_session, "medium")
    await _site_finding_run(api, db_session, ceo, ROWS)  # one high, one medium, one low (hidden)
    summary = await audits_view.summary(db_session, MON)
    assert summary["stats"]["open"] == 2 and (summary["stats"]["high"], summary["stats"]["medium"], summary["stats"]["low"]) == (1, 1, 0)
    assert summary["hidden_count"] == 1 and summary["hidden_text"] == '1 finding is hidden by "Show findings at least: Medium".'
    hidden = await audits_view.finding_ids_hidden(db_session)
    low = await db_session.scalar(select(FindingRecord).where(FindingRecord.fingerprint == "s:l"))
    assert hidden == {low.id}
    assert summary["runs"][0]["status"] == "done" and summary["next_run"] is not None


async def test_the_runs_list_uses_the_stored_refusal_words_and_the_clean_run_line(api, db_session, studio):
    _, ceo = await _ready(api, db_session, meta=False)
    refused = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()  # no site_default_meta: Needs input
    summary = await audits_view.summary(db_session, MON)
    row = next(r for r in summary["runs"] if str(r["id"]) == refused["id"])
    assert row["status"] == "needs_input" and row["message"].startswith("Needs input: the site default meta description was not provided.") and row["what_to_do"]
    from tests.gtm.test_gtm_marketing_audits import _site_default_meta

    await _site_default_meta(db_session)
    await db_session.execute(text("UPDATE mp_audit_run SET started_at = started_at - interval '1 day'"))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    body = _answer(run["id"], [])
    body["agent_response"]["result"] = '{"findings": [], "summary": "ok", "complete": true, "checked": ["https://beacon.li/live-1", "https://beacon.li/a"]}'
    await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)
    await db_session.commit()
    summary = await audits_view.summary(db_session, MON)
    clean = next(r for r in summary["runs"] if str(r["id"]) == run["id"])
    assert clean["status"] == "done" and clean["message"].startswith("No findings: 2 pages checked on ") and clean["message"].endswith(", nothing wrong.")
    assert summary["stats"]["pages_checked"] == 2


async def test_a_problem_gone_on_the_next_complete_run_is_fixed_and_flagged_please_check_that_is_the_re_check(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    await _show_findings_at_least(db_session, "low")
    await _site_finding_run(api, db_session, ceo, ROWS[:1])
    await db_session.execute(text("UPDATE mp_audit_run SET status = 'succeeded'"))
    await db_session.commit()
    await _site_finding_run(api, db_session, ceo, [])  # the next scheduled run no longer finds it
    found = await db_session.scalar(select(FindingRecord))
    await db_session.refresh(found)
    assert found.status == "fixed" and found.flagged is True
    summary = await audits_view.summary(db_session, MON)
    assert summary["stats"]["open"] == 0 and summary["stats"]["fixed_since"] == 1
