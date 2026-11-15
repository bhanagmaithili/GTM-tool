"""Check email domains with AI before flagging (R25): the switch, who is asked about, the accept rule, a person's word, and every screen agreeing."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import domain_check_settings
from gtm.modules.prospect_runs import domain_fit, email_check, email_views
from gtm.modules.prospect_runs.domain_fit_models import AcceptedEmailDomainRecord as Row
from gtm.modules.prospects import service as prospects
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing import run_failures, runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.tools import domain_fit_backfill
from tests.gtm.factories import bearer, make_account, token_for
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents
from tests.gtm.test_gtm_outreach import admin_actor, email_step, enrolled, person, rep_actor, sequence_with

NOW = datetime(2026, 11, 2, 16, 0)
REASON = "SS&C Technologies sends its mail from sscinc.com."


async def scene(session, *, email: str = "dana.lee@sscinc.com", on: bool = True, name: str = "SSC Tech") -> tuple[Actor, AccountRecord, ProspectRecord, uuid.UUID]:
    """A rep, an account, and one person in an open campaign whose address is on another domain. The agent is set up; the switch as asked."""
    rep = await rep_actor(session)
    await wire_agents(session, domain_fit.SLOT, "prospecting.fix")
    company = await make_account(session, name=name, domain=f"ssctech{uuid.uuid4().hex[:5]}.com", assigned_to_id=rep.user_id)
    contact = await person(session, rep, company, "Dana", email=email)
    sequence = await sequence_with(session, rep, [email_step()])
    await enrolled(session, rep, sequence, contact)
    await domain_fit.set_on(session, on)
    await session.commit()
    return rep, await session.get(AccountRecord, company), await session.get(ProspectRecord, contact), sequence


def said(pair_id: str, answer: str = "plausible", confidence: str = "high", reason: str = REASON, relation: str = "alias") -> dict[str, Any]:
    return {"pair_id": pair_id, "answer": answer, "confidence": confidence, "reason": reason, "relation": relation, "source": "reasoning"}


async def asked(session, now: datetime = NOW) -> tuple[StudioRunRecord, list[dict[str, Any]]]:
    assert await domain_fit.plan(session, now, allowed=True) >= 1
    run = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == domain_fit.SLOT, StudioRunRecord.status == "queued").order_by(StudioRunRecord.queued_at.desc()))).first()
    return run, (await domain_fit.build(session, run, now))["pairs"]


async def answered(session, now: datetime = NOW, **answer: Any) -> Row:
    run, pairs = await asked(session, now)
    await runs.finish(session, run, status="succeeded", output={"pairs": [said(pairs[0]["pair_id"], **answer)]}, error=None, now=now)
    await session.commit()
    return await session.scalar(select(Row).where(Row.id == uuid.UUID(pairs[0]["pair_id"])).execution_options(populate_existing=True))


async def doubts_of(session, contact: ProspectRecord, company: AccountRecord) -> list[str]:
    return (await email_views.for_person(session, contact, company, NOW)).doubts


def flag(company: AccountRecord, domain: str = "sscinc.com") -> str:
    return f"It's on {domain}, which isn't {company.domain}."


async def test_the_migration_seeds_the_slot_off_as_an_agent_and_the_switch_starts_off(db_session):
    slot = await db_session.get(StudioJobSlotRecord, domain_fit.SLOT)
    assert (slot.kind, slot.enabled, slot.studio_id, slot.ready) == ("agent", False, None, False)
    assert await domain_fit.is_on(db_session) is False
    release = (await db_session.execute(text("SELECT notes_by_persona, simulation_personas FROM release WHERE version = 'v5.24-ai-domains'"))).one()
    assert set(release[0]) == {"ae", "sdr", "partner", "admin"} and release[1] == {"rep-ai-domain-check": ["ae", "sdr", "partner"], "admin-ai-domain-check": ["admin"]}
    assert all("off until" in note.lower() for note in release[0].values())


async def test_with_the_switch_off_everything_is_exactly_as_today_even_with_an_accepted_row(db_session, api):
    rep, company, contact, sequence = await scene(db_session, on=False)
    db_session.add(Row(company_id=company.id, domain="sscinc.com", verdict="plausible", confidence="high", reason=REASON, answered_at=NOW))
    await person(db_session, rep, company.id, "Sam", email="sam@twice.com")
    await person(db_session, rep, company.id, "Sue", email="sue@twice.com")
    await db_session.commit()
    assert await domain_fit.lookup(db_session, [company.id]) is domain_fit.EMPTY
    assert await doubts_of(db_session, contact, company) == [flag(company)]
    assert (await prospects.get_prospect(db_session, contact.id)).domain_mismatch is True
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0
    assert await domain_fit.waiting(db_session, [(contact, company)], NOW) == set()
    assert await domain_check_settings.accepted_for(db_session, company.id) == []
    started = await email_check.check_flagged(db_session, rep, sequence, NOW)
    assert (started.started, started.waiting_for_ai) == (1, 0)


async def test_nothing_is_asked_until_the_agent_is_set_up_or_where_studio_isnt_called(db_session):
    _, company, contact, _ = await scene(db_session)
    assert await domain_fit.plan(db_session, NOW, allowed=False) == 0
    slot = await db_session.get(StudioJobSlotRecord, domain_fit.SLOT)
    slot.enabled = False
    await db_session.flush()
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0
    assert await doubts_of(db_session, contact, company) == [flag(company)]  # until an answer arrives the flag shows as today


async def test_the_payload_is_the_agreed_one_and_goes_to_the_agent(db_session):
    _, company, _, _ = await scene(db_session)
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 1
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == domain_fit.SLOT))
    assert run.request["run_type"] == "domain_fit" and run.status == "queued"
    studio = FakeStudio()
    await runs._start(db_session, await runs._claim(db_session, run.id, "queued"), studio, NOW)
    target, sent = studio.started[-1]
    assert target == f"agent-{domain_fit.SLOT}" and len(studio.agent_calls) == 1
    assert set(sent) == {"run_type", "pairs", "crm_run_id", "data"} and sent["run_type"] == "domain_fit" and sent["crm_run_id"] == str(run.id)
    row = await db_session.scalar(select(Row))
    assert sent["pairs"] == [{"pair_id": str(row.id), "company_name": "SSC Tech", "known_domains": [company.domain], "website": company.domain, "email_domain": "sscinc.com", "people_on_it": 1}]
    assert row.asked_at == NOW and row.verdict is None and row.run_id == run.id
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0  # a pair that's out isn't asked twice


async def test_an_accepted_pair_isnt_flagged_on_any_screen(db_session, api):
    rep, company, contact, _ = await scene(db_session)
    row = await answered(db_session)
    assert (row.verdict, row.confidence, row.relation, row.reason, row.answered_at) == ("plausible", "high", "alias", REASON, NOW)
    assert await doubts_of(db_session, contact, company) == []
    assert (await prospects.get_prospect(db_session, contact.id)).domain_mismatch is False
    listed = (await api.get("/api/v2/prospects", params={"limit": 100}, headers=bearer(token_for(rep.user_id, "ae")))).json()
    assert next(item for item in listed["items"] if item["id"] == str(contact.id))["domain_mismatch"] is False
    run = StudioRunRecord(job_slot="prospecting.fix", status="queued", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"contact_id": str(contact.id), "company_id": str(company.id), "email": contact.email})
    assert (await email_check.payload(db_session, run, NOW))["doubt_reasons"] == []
    assert [found.domain for found in await domain_check_settings.accepted_for(db_session, company.id)] == ["sscinc.com"]


async def test_medium_confidence_is_accepted_too(db_session):
    _, company, contact, _ = await scene(db_session)
    await answered(db_session, confidence="medium")
    assert await doubts_of(db_session, contact, company) == []


@pytest.mark.parametrize("answer", [{"answer": "not_plausible"}, {"answer": "unsure", "confidence": "medium"}, {"answer": "plausible", "confidence": "low"}])
async def test_anything_but_a_confident_yes_stays_flagged_with_the_ais_reason(db_session, api, answer):
    rep, company, contact, _ = await scene(db_session)
    await answered(db_session, reason="Globex is a different firm.", **answer)
    assert await doubts_of(db_session, contact, company) == [f"{flag(company)} AI check: Globex is a different firm."]
    assert (await prospects.get_prospect(db_session, contact.id)).domain_mismatch is True
    assert await domain_check_settings.accepted_for(db_session, company.id) == []
    assert await domain_fit.plan(db_session, NOW + timedelta(days=1), allowed=True) == 0  # answered, so not asked again


@pytest.mark.parametrize("item", [None, {"answer": "yes", "confidence": "high"}, {"answer": "plausible", "confidence": "certain"}, {"answer": "plausible"}, "plausible"])
def test_a_missing_or_unknown_answer_is_unsure(item):
    assert domain_fit.read_answer(item)[:2] == ("unsure", None)


async def test_a_pair_the_result_leaves_out_or_a_failed_run_is_unsure_and_flagged_as_today(db_session):
    rep, company, contact, _ = await scene(db_session)
    other = await person(db_session, rep, company.id, "Omar", email="omar@elsewhere.io")
    await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step()], name="Second"), other)
    run, pairs = await asked(db_session)
    assert len(pairs) == 2
    await runs.finish(db_session, run, status="succeeded", output={"pairs": [said("not-a-pair")]}, error=None, now=NOW)
    await db_session.commit()
    rows = (await db_session.scalars(select(Row).execution_options(populate_existing=True))).all()
    assert {(row.verdict, row.confidence, row.answered_at) for row in rows} == {("unsure", None, NOW)}
    assert await doubts_of(db_session, contact, company) == [flag(company)]
    # A run that never answers: the same, through the failure path, so nothing stays "waiting".
    await db_session.execute(text("DELETE FROM accepted_email_domains"))
    await db_session.commit()
    run, _ = await asked(db_session)
    run.status = "failed"
    await run_failures.after_failure(db_session, run, NOW)
    await db_session.commit()
    assert {row.verdict for row in (await db_session.scalars(select(Row).execution_options(populate_existing=True))).all()} == {"unsure"}
    assert await domain_fit.waiting(db_session, [(contact, company)], NOW) == set()


async def test_a_persons_removal_flags_them_again_at_once_and_is_final(db_session, api, monkeypatch):
    rep, company, contact, _ = await scene(db_session)
    await answered(db_session)
    stranger = await rep_actor(db_session)
    with pytest.raises(Forbidden):
        await domain_check_settings.remove(db_session, stranger, company.id, "sscinc.com", NOW)
    path = f"/api/v2/outreach/domain-check/accounts/{company.id}"
    headers = bearer(token_for(rep.user_id, "ae"))
    assert [found["domain"] for found in (await api.get(path, headers=headers)).json()] == ["sscinc.com"]
    removed = await api.delete(f"{path}/sscinc.com", headers=headers)
    assert removed.status_code == 200 and removed.json() == []
    row = await db_session.scalar(select(Row).execution_options(populate_existing=True))
    assert row.removed_at is not None and row.removed_by == rep.user_id
    assert await doubts_of(db_session, contact, company) == [flag(company)]
    assert (await prospects.get_prospect(db_session, contact.id)).domain_mismatch is True
    # Never asked again, however old the answer or whatever the account's domains become.
    company.additional_domains = ["another-own.com"]
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW + timedelta(days=400), allowed=True) == 0
    monkeypatch.setattr(domain_fit, "may_run", lambda: True)
    assert await domain_fit.waiting(db_session, [(contact, company)], NOW) == set()
    # Never accepted again: not by a late answer, not by the free rule, not by the backfill sheet.
    row.asked_at, row.run_id = NOW, uuid.uuid4()
    late = StudioRunRecord(id=row.run_id, job_slot=domain_fit.SLOT, status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "domain_fit", "pair_ids": [str(row.id)]})
    db_session.add(late)
    await runs.finish(db_session, late, status="succeeded", output={"pairs": [said(str(row.id))]}, error=None, now=NOW + timedelta(minutes=1))
    await person(db_session, rep, company.id, "Sam", email="sam@sscinc.com")
    await db_session.commit()
    assert await doubts_of(db_session, contact, company) == [flag(company)]
    with pytest.raises(NotFound):
        await domain_check_settings.remove(db_session, rep, company.id, "sscinc.com", NOW)


async def test_a_reps_decision_and_a_bounce_are_left_exactly_as_they_were(db_session):
    rep, company, contact, _ = await scene(db_session)
    decided = {"email_check": {"email": contact.email, "verdict": "unverified", "checked_at": NOW.isoformat(), "decision": "send_anyway", "decided_by": str(rep.user_id)}}
    contact.enrichment_data = decided
    bounced = await db_session.get(ProspectRecord, await person(db_session, rep, company.id, "Bo", email="bo@sscinc.com", email_status="bounced"))
    held = await db_session.get(ProspectRecord, await person(db_session, rep, company.id, "Hal", email="hal@thirdfirm.com"))
    await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step()], name="Third"), held.id)
    held.email_status = "elsewhere"  # Studio prospecting's own hold
    await db_session.commit()
    run, pairs = await asked(db_session)  # sscinc.com is in use by two people, so only thirdfirm.com is asked
    assert [pair["email_domain"] for pair in pairs] == ["thirdfirm.com"]
    await runs.finish(db_session, run, status="succeeded", output={"pairs": [said(pairs[0]["pair_id"], answer="not_plausible", reason="A different firm.")]}, error=None, now=NOW)
    await db_session.commit()
    for found in (contact, bounced, held):
        await db_session.refresh(found)
    assert contact.enrichment_data == decided and await doubts_of(db_session, contact, company) == []  # send anyway still wins
    assert bounced.email_status == "bounced" and await doubts_of(db_session, bounced, company) == ["It bounced before."]
    # An accepted domain doesn't lift Studio's own "at another company" hold: only the word-for-word flag changes.
    (await db_session.scalar(select(Row).where(Row.domain == "thirdfirm.com"))).verdict = "plausible"
    (await db_session.scalar(select(Row).where(Row.domain == "thirdfirm.com"))).confidence = "high"
    await db_session.commit()
    await db_session.refresh(held)
    assert held.email_status == "elsewhere" and await doubts_of(db_session, held, company) == ["They may have left: prospecting found this address at another company."]


async def test_personal_mail_and_another_accounts_domain_are_never_asked_and_never_accepted(db_session, monkeypatch):
    monkeypatch.setattr(domain_fit, "may_run", lambda: True)
    rep, company, contact, sequence = await scene(db_session, email="dana.lee@gmail.com")
    other = await db_session.get(AccountRecord, await make_account(db_session, name="Globex", domain="globex-other.com"))
    other.additional_domains = ["globex-alias.io"]
    theirs = await db_session.get(ProspectRecord, await person(db_session, rep, company.id, "Theo", email="theo@mail.globex-alias.io"))
    proton = await db_session.get(ProspectRecord, await person(db_session, rep, company.id, "Pru", email="pru@proton.me"))
    for found in (theirs, proton):
        await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step()], name=found.first_name), found.id)
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0
    assert await db_session.scalar(select(Row)) is None
    # Even if such a pair were out and the answer said plausible, it is stored as a no.
    rows = [Row(id=uuid.uuid4(), company_id=company.id, domain=domain, asked_at=NOW) for domain in ("gmail.com", "mail.globex-alias.io", "proton.me")]
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=domain_fit.SLOT, status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "domain_fit", "pair_ids": [str(row.id) for row in rows]})
    for row in rows:
        row.run_id = run.id
    db_session.add_all([*rows, run])
    await db_session.flush()
    await runs.finish(db_session, run, status="succeeded", output={"pairs": [said(str(row.id)) for row in rows]}, error=None, now=NOW)
    await db_session.commit()
    assert {row.domain: (row.verdict, row.reason) for row in rows} == {"gmail.com": ("not_plausible", domain_fit.PERSONAL), "proton.me": ("not_plausible", domain_fit.PERSONAL), "mail.globex-alias.io": ("not_plausible", domain_fit.OTHER_ACCOUNT)}
    assert (await domain_fit.lookup(db_session, [company.id])).aliases(company.id) == frozenset()
    assert await doubts_of(db_session, contact, company) == ["It's a personal mailbox."]
    assert await doubts_of(db_session, theirs, company) == [f"{flag(company, 'mail.globex-alias.io')} AI check: {domain_fit.OTHER_ACCOUNT}"]
    assert other is not None and (await email_check.check_flagged(db_session, rep, sequence, NOW)).waiting_for_ai == 0


async def test_a_domain_two_of_the_accounts_people_use_is_known_with_no_run(db_session):
    rep, company, contact, _ = await scene(db_session)
    second = await db_session.get(ProspectRecord, await person(db_session, rep, company.id, "Sam", email="sam@sscinc.com"))
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0 and await db_session.scalar(select(Row)) is None
    assert await doubts_of(db_session, contact, company) == [] and await doubts_of(db_session, second, company) == []
    assert (await prospects.get_prospect(db_session, contact.id)).domain_mismatch is False
    await domain_fit.set_on(db_session, False)
    await db_session.commit()
    assert await doubts_of(db_session, contact, company) == [flag(company)]  # the free rule too is behind the switch


async def test_another_accounts_domain_is_never_known_for_free(db_session):
    rep, company, contact, _ = await scene(db_session)
    await person(db_session, rep, company.id, "Sam", email="sam@sscinc.com")
    await make_account(db_session, name="SS&C Inc", domain="sscinc.com")
    await db_session.commit()
    assert await doubts_of(db_session, contact, company) == [flag(company)]
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0  # and it is never asked


async def test_a_pair_with_no_usable_answer_is_asked_again_the_next_day(db_session):
    _, company, _, _ = await scene(db_session)
    db_session.add(Row(company_id=company.id, domain="sscinc.com", asked_at=NOW, answered_at=NOW, verdict="unsure", domains_hash=domain_fit.domains_hash(company.domain, company.additional_domains)))
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW + timedelta(hours=23), allowed=True) == 0
    assert await domain_fit.plan(db_session, NOW + timedelta(days=1), allowed=True) == 1


async def test_the_hourly_cap_stops_planning(db_session):
    _, company, _, _ = await scene(db_session)
    db_session.add_all([Row(company_id=company.id, domain=f"d{n}.example", asked_at=NOW - timedelta(minutes=30), answered_at=NOW, verdict="unsure") for n in range(domain_fit.HOURLY_CAP)])
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 0
    assert await domain_fit.plan(db_session, NOW + timedelta(minutes=31), allowed=True) == 1  # the hour has moved on


async def test_a_run_takes_at_most_twenty_pairs(db_session):
    rep, company, _, sequence = await scene(db_session)
    for n in range(domain_fit.BATCH + 2):
        await enrolled(db_session, rep, sequence, await person(db_session, rep, company.id, f"Pat{n}", email=f"pat@firm{n}.io"))
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW, allowed=True) == domain_fit.BATCH
    assert await domain_fit.plan(db_session, NOW, allowed=True) == 3


async def test_an_answer_is_asked_again_after_90_days_or_when_the_accounts_domains_change(db_session):
    _, company, contact, _ = await scene(db_session)
    await answered(db_session, answer="not_plausible")
    assert await domain_fit.plan(db_session, NOW + timedelta(days=89), allowed=True) == 0
    again = await answered(db_session, NOW + timedelta(days=90))
    assert again.verdict == "plausible" and again.answered_at == NOW + timedelta(days=90)
    assert await domain_fit.plan(db_session, NOW + timedelta(days=91), allowed=True) == 0
    company.additional_domains = ["ssc-newbrand.com"]
    await db_session.commit()
    assert await domain_fit.plan(db_session, NOW + timedelta(days=91), allowed=True) == 1
    # While it is out again, the last answer still stands.
    assert await doubts_of(db_session, contact, company) == []


async def test_validate_flagged_leaves_out_people_whose_pair_is_waiting_for_the_ai(db_session, monkeypatch):
    rep, company, contact, sequence = await scene(db_session)
    await enrolled(db_session, rep, sequence, await person(db_session, rep, company.id, "Gil", email=f"info@{company.domain}"))
    monkeypatch.setattr(domain_fit, "may_run", lambda: True)
    started = await email_check.check_flagged(db_session, rep, sequence, NOW)
    assert (started.started, started.waiting_for_ai) == (1, 1)  # the shared address is checked; the domain pair waits
    assert await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["contact_id"].astext == str(contact.id))) is None
    await answered(db_session, answer="not_plausible")
    started = await email_check.check_flagged(db_session, rep, sequence, NOW)
    assert (started.started, started.waiting_for_ai) == (1, 0)


async def test_a_partner_workspace_company_behaves_the_same(db_session):
    rep, company, contact, _ = await scene(db_session, on=True, name="Infosys Partner")
    await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, now(), now())"), {"id": uuid.uuid4(), "company": company.id, "ae": rep.user_id})
    await db_session.execute(text("UPDATE enrollments SET workspace = 'partner' WHERE contact_id = :id"), {"id": contact.id})
    await db_session.commit()
    admin = await admin_actor(db_session)
    await answered(db_session)  # the tick works in Sales and asks about every open campaign's people, whichever workspace the campaign is in
    workspace.scope(db_session, workspace.PARTNER)
    try:
        assert await doubts_of(db_session, contact, company) == []
        assert (await prospects.get_prospect(db_session, contact.id)).domain_mismatch is False
        assert [found.domain for found in await domain_check_settings.accepted_for(db_session, company.id)] == ["sscinc.com"]
        await domain_check_settings.remove(db_session, admin, company.id, "sscinc.com", NOW)
        assert await doubts_of(db_session, contact, company) == [flag(company)]
    finally:
        workspace.scope(db_session, workspace.SALES)


async def test_the_settings_card_is_admin_only_starts_off_and_counts_the_last_day(db_session, api):
    rep, company, _, _ = await scene(db_session, on=False)
    admin = await admin_actor(db_session)
    slot = await db_session.get(StudioJobSlotRecord, domain_fit.SLOT)
    slot.studio_id = None
    await db_session.commit()
    first = await domain_check_settings.status(db_session, admin, NOW)
    assert (first.on, first.can_edit, first.cap_per_hour, first.per_run, first.agent_ready) == (False, True, 200, 20, False) and "isn't set up yet" in first.note
    with pytest.raises(Forbidden):
        await domain_check_settings.switch(db_session, rep, True, NOW)
    assert (await api.put("/api/v2/outreach/domain-check", json={"on": True}, headers=bearer(token_for(rep.user_id, "ae")))).status_code == 403
    slot.studio_id = "agent-x"
    await db_session.commit()
    on = (await api.put("/api/v2/outreach/domain-check", json={"on": True}, headers=bearer(token_for(admin.user_id, "admin")))).json()
    assert on["on"] is True and on["agent_ready"] is True and on["note"] is None
    db_session.add_all([
        Row(company_id=company.id, domain="yes.io", asked_at=NOW - timedelta(hours=2), answered_at=NOW, verdict="plausible", confidence="high"),
        Row(company_id=company.id, domain="no.io", asked_at=NOW - timedelta(hours=2), answered_at=NOW, verdict="not_plausible", confidence="high"),
        Row(company_id=company.id, domain="out.io", asked_at=NOW - timedelta(hours=2)),
        Row(company_id=company.id, domain="old.io", asked_at=NOW - timedelta(hours=30), answered_at=NOW - timedelta(hours=30), verdict="plausible", confidence="high"),
    ])  # fmt: skip
    await db_session.commit()
    status = await domain_check_settings.status(db_session, rep, NOW)
    assert (status.checks_24h, status.accepted_24h, status.flagged_24h, status.waiting_24h, status.can_edit) == (3, 1, 1, 1, False)


def _person(company: uuid.UUID, name: str, domain: str, email: str, in_campaign: bool = True) -> domain_fit_backfill.Person:
    return domain_fit_backfill.Person(company, name, domain, None, email, in_campaign)


def test_the_backfill_sheet_groups_by_company_and_domain_with_ssc_first():
    acme, ssc, globex = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    people = [
        _person(acme, "Acme", "acme.com", "a@acme.com"),  # not flagged
        _person(acme, "Acme", "acme.com", "b@globex.com"),
        _person(acme, "Acme", "acme.com", "c@gmail.com"),
        _person(acme, "Acme", "acme.com", "d@quiet.io", in_campaign=False),  # nobody on it is in a campaign: left out
        _person(ssc, "SSC Tech", "ssctech.com", "x@sscinc.com"),
        _person(ssc, "SSC Tech", "ssctech.com", "y@sscinc.com", in_campaign=False),
        _person(ssc, "SSC Tech", "ssctech.com", "z@advent.com"),
    ]
    answers = {(ssc, "advent.com"): SimpleNamespace(verdict="plausible", confidence="medium", reason="Advent is part of SS&C.", removed_at=None), (acme, "globex.com"): SimpleNamespace(verdict="plausible", confidence="high", reason="Wrong.", removed_at=None)}
    rows = domain_fit_backfill.group(people, {"globex.com": {globex}}, answers)
    assert domain_fit_backfill.HEAD[:11] == ["Company", "Domain", "People", "In campaigns", "Another account's domain", "Personal mail", "Used by 2+ people (free rule)", "AI answer", "Confidence", "Reason", "Apply"]
    assert [row[:11] for row in rows] == [
        ["SSC Tech", "sscinc.com", 2, 1, "n", "n", "y", None, None, None, "no"],
        ["Acme", "globex.com", 1, 1, "y", "n", "n", "plausible", "high", "Wrong.", "no"],  # another account's: never applied
        ["Acme", "gmail.com", 1, 1, "n", "y", "n", None, None, None, "no"],
        ["SSC Tech", "advent.com", 1, 1, "n", "n", "n", "plausible", "medium", "Advent is part of SS&C.", "yes"],
    ]
    assert rows[0][11] == str(ssc)


async def test_applying_the_sheet_writes_only_rows_marked_apply_into_its_own_table(db_session, tmp_path):
    from openpyxl import Workbook

    _, company, contact, _ = await scene(db_session)
    other = await make_account(db_session, name="Globex", domain="globex-own.com")
    book = Workbook()
    book.active.append(domain_fit_backfill.HEAD)
    for domain, answer, apply in (("sscinc.com", "plausible", "yes"), ("skipped.io", "plausible", "no"), ("globex-own.com", "plausible", "yes"), ("gmail.com", "plausible", "yes"), ("blank.io", None, "yes")):
        book.active.append(["SSC Tech", domain, 1, 1, "n", "n", "n", answer, "high" if answer else None, "From the test sheet.", apply, str(company.id)])
    path = str(tmp_path / "sheet.xlsx")
    book.save(path)
    before = (company.domain, company.additional_domains, contact.enrichment_data, contact.email_status)
    assert await domain_fit_backfill.apply(db_session, path, NOW) == 1
    rows = (await db_session.scalars(select(Row))).all()
    assert [(row.domain, row.verdict, row.confidence, row.asked_at, row.answered_at) for row in rows] == [("sscinc.com", "plausible", "high", None, NOW)]
    await db_session.refresh(company)
    await db_session.refresh(contact)
    assert (company.domain, company.additional_domains, contact.enrichment_data, contact.email_status) == before and other is not None
    assert await doubts_of(db_session, contact, company) == []
