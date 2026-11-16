"""The web look as a backup for the AI domain check (Rakesh, 16 Nov 2026): only pairs the first agent called unsure, once, on a second slot seeded off."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.prospect_runs import domain_fit, domain_fit_web
from gtm.modules.prospect_runs.domain_fit_models import AcceptedEmailDomainRecord as Row
from gtm.modules.sourcing import run_failures, runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.sourcing_helpers import wire_agents
from tests.gtm.test_gtm_domain_fit import NOW, answered, doubts_of, flag, said, scene

LATER = NOW + timedelta(minutes=1)
FOUND = "SS&C Technologies' site lists sscinc.com as its corporate domain."


async def backup_on(session) -> None:
    await wire_agents(session, domain_fit_web.SLOT)
    await session.commit()


async def web_run(session, now=LATER) -> tuple[StudioRunRecord, list[dict]]:
    assert await domain_fit_web.plan(session, now, allowed=True) >= 1
    run = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == domain_fit_web.SLOT, StudioRunRecord.status == "queued"))).first()
    return run, (await runs._payload_for(session, run, now))["pairs"]


async def web_answered(session, now=LATER, source: str = "web", **answer) -> Row:
    run, pairs = await web_run(session, now)
    await runs.finish(session, run, status="succeeded", output={"pairs": [{**said(pairs[0]["pair_id"], **answer), "source": source}]}, error=None, now=now)
    await session.commit()
    return await session.scalar(select(Row).where(Row.id == uuid.UUID(pairs[0]["pair_id"])).execution_options(populate_existing=True))


async def test_the_migration_seeds_the_backup_slot_off_with_an_admin_note(db_session):
    slot = await db_session.get(StudioJobSlotRecord, domain_fit_web.SLOT)
    assert (slot.kind, slot.enabled, slot.studio_id, slot.ready) == ("agent", False, None, False)
    release = (await db_session.execute(text("SELECT notes_by_persona, simulation_personas FROM release WHERE version = 'v5.48-domainweb'"))).one()
    assert set(release[0]) == {"admin"} and release[1] == {"admin-domain-web-backup": ["admin"]} and "OFF until" in release[0]["admin"]


async def test_with_the_backup_slot_off_an_unsure_pair_goes_nowhere(db_session):
    await scene(db_session)
    row = await answered(db_session, answer="unsure", confidence="low")
    assert domain_fit.wants_web(row)
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    assert await domain_fit_web.plan_both(db_session, LATER, allowed=True) == 0
    assert await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == domain_fit_web.SLOT)) is None


async def test_an_unsure_pair_goes_once_to_the_web_agent_with_the_same_payload(db_session):
    _, company, _, _ = await scene(db_session)
    await backup_on(db_session)
    first = await answered(db_session, answer="unsure", confidence="low")
    assert first.source == "reasoning"
    run, pairs = await web_run(db_session)
    assert run.workflow_id == f"agent-{domain_fit_web.SLOT}" and run.request["backup"] == "web" and run.request["run_type"] == "domain_fit"
    assert [(pair["pair_id"], pair["company_name"], pair["email_domain"]) for pair in pairs] == [(str(first.id), company.name, "sscinc.com")]
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0  # in flight: not asked twice
    assert await domain_fit.plan(db_session, LATER, allowed=True) == 0


async def test_the_web_answer_is_kept_on_the_pair_and_a_confident_yes_clears_the_flag(db_session):
    _, company, contact, _ = await scene(db_session)
    await backup_on(db_session)
    await answered(db_session, answer="unsure", confidence="low")
    assert (await doubts_of(db_session, contact, company))[0].startswith(flag(company))
    row = await web_answered(db_session, reason=FOUND)
    assert (row.verdict, row.confidence, row.source, row.reason) == ("plausible", "high", "web", FOUND)
    assert await doubts_of(db_session, contact, company) == []
    assert await domain_fit_web.plan(db_session, LATER + timedelta(hours=2), allowed=True) == 0


async def test_a_web_answer_that_is_still_unsure_stays_flagged_and_isnt_sent_again(db_session):
    _, company, contact, _ = await scene(db_session)
    await backup_on(db_session)
    await answered(db_session, answer="unsure", confidence="low")
    row = await web_answered(db_session, source="reasoning", answer="unsure", confidence="low")
    assert (row.verdict, row.source) == ("unsure", "reasoning") and not domain_fit.wants_web(row)
    assert (await doubts_of(db_session, contact, company))[0].startswith(flag(company))
    assert await domain_fit_web.plan(db_session, LATER + timedelta(days=30), allowed=True) == 0
    assert await domain_fit.plan(db_session, LATER + timedelta(days=30), allowed=True) == 0  # the first agent's 90 days still apply


async def test_a_not_plausible_from_the_web_stays_flagged_with_its_reason(db_session):
    _, company, contact, _ = await scene(db_session)
    await backup_on(db_session)
    await answered(db_session, answer="unsure", confidence="low")
    row = await web_answered(db_session, answer="not_plausible", confidence="high", reason="sscinc.com is a different company.", relation="none")
    assert (row.verdict, row.source) == ("not_plausible", "web")
    assert await doubts_of(db_session, contact, company) == [f"{flag(company)} AI check: sscinc.com is a different company."]


async def test_a_pair_the_first_agent_decided_or_whose_run_failed_never_goes_to_the_web(db_session):
    _, company, _, _ = await scene(db_session)
    await backup_on(db_session)
    decided = await answered(db_session, answer="not_plausible", confidence="high")
    assert not domain_fit.wants_web(decided) and await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    decided.verdict, decided.confidence = "plausible", "low"
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    decided.verdict, decided.confidence = "unsure", None  # no usable answer: the first agent is asked again the next day instead
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0


async def test_a_removed_pair_a_backfilled_row_and_a_closed_campaign_are_left_alone(db_session):
    rep, company, contact, sequence = await scene(db_session)
    await backup_on(db_session)
    row = await answered(db_session, answer="unsure", confidence="low")
    row.removed_at = NOW
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    row.removed_at, row.asked_at = None, None  # as the backfill sheet writes it
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    row.asked_at = NOW
    await db_session.execute(text("UPDATE enrollments SET status = 'completed' WHERE contact_id = :id"), {"id": contact.id})
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0  # nobody on that domain is in an open campaign any more


async def test_the_switch_off_or_the_first_agent_off_stops_the_backup(db_session):
    await scene(db_session)
    await backup_on(db_session)
    await answered(db_session, answer="unsure", confidence="low")
    assert await domain_fit_web.plan(db_session, LATER, allowed=False) == 0
    await domain_fit.set_on(db_session, False)
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    await domain_fit.set_on(db_session, True)
    (await db_session.get(StudioJobSlotRecord, domain_fit.SLOT)).enabled = False
    await db_session.commit()
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0


async def test_a_failed_web_run_leaves_the_pair_unsure_and_the_first_agent_asks_again_next_day(db_session):
    _, company, contact, _ = await scene(db_session)
    await backup_on(db_session)
    await answered(db_session, answer="unsure", confidence="low")
    run, pairs = await web_run(db_session)
    run.status, run.error = "failed", "Studio said no."
    await run_failures.after_failure(db_session, run, LATER)
    await db_session.commit()
    row = await db_session.scalar(select(Row).where(Row.id == uuid.UUID(pairs[0]["pair_id"])).execution_options(populate_existing=True))
    assert (row.verdict, row.confidence, row.source) == ("unsure", None, None)
    assert await doubts_of(db_session, contact, company) == [flag(company)]
    assert await domain_fit_web.plan(db_session, LATER + timedelta(hours=2), allowed=True) == 0
    assert await domain_fit.plan(db_session, LATER + timedelta(days=1), allowed=True) == 1
    row = await db_session.scalar(select(Row).where(Row.id == row.id).execution_options(populate_existing=True))
    assert row.web_asked_at is None  # a fresh start: unsure again would go to the web again


async def test_the_backup_has_its_own_hourly_cap_and_doesnt_eat_the_first_agents(db_session):
    _, company, _, _ = await scene(db_session)
    await backup_on(db_session)
    await answered(db_session, answer="unsure", confidence="low")
    db_session.add_all([Row(company_id=company.id, domain=f"w{n}.example", asked_at=NOW, web_asked_at=LATER - timedelta(minutes=30), answered_at=NOW, verdict="unsure", confidence="low") for n in range(domain_fit_web.HOURLY_CAP)])
    await db_session.commit()
    assert await domain_fit.asked_since(db_session, NOW - timedelta(hours=1)) == 1  # web asks aren't counted against the first agent
    assert await domain_fit_web.plan(db_session, LATER, allowed=True) == 0
    assert await domain_fit_web.plan(db_session, LATER + timedelta(minutes=31), allowed=True) == 1


async def test_a_paid_check_waits_while_the_backup_has_still_to_answer(db_session, monkeypatch):
    rep, company, contact, sequence = await scene(db_session)
    await backup_on(db_session)
    monkeypatch.setattr(domain_fit, "may_run", lambda: True)
    await answered(db_session, answer="unsure", confidence="low")
    assert await domain_fit.waiting(db_session, [(contact, company)], NOW) == {contact.id}  # the web agent is still to be asked
    await web_run(db_session)
    assert await domain_fit.waiting(db_session, [(contact, company)], LATER) == {contact.id}  # and then to answer
    (await db_session.get(StudioJobSlotRecord, domain_fit_web.SLOT)).enabled = False
    await db_session.commit()


async def test_with_no_backup_set_up_an_unsure_answer_holds_no_paid_check(db_session, monkeypatch):
    rep, company, contact, sequence = await scene(db_session)
    monkeypatch.setattr(domain_fit, "may_run", lambda: True)
    await answered(db_session, answer="unsure", confidence="low")
    assert await domain_fit.waiting(db_session, [(contact, company)], NOW) == set()
    await backup_on(db_session)
    await web_answered(db_session, source="reasoning", answer="unsure", confidence="low")
    assert await domain_fit.waiting(db_session, [(contact, company)], LATER) == set()  # both have answered: unsure is final for now
