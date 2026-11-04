"""Prospecting at the backlog (spec section 20): runs, what they write, Annie's review, and the backfill."""
from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from gtm.integrations.studio import StudioNotConnected
from gtm.modules.accounts import repo as accounts_repo
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.notifications import render, schedule
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.vocabulary import EVENTS
from gtm.modules.prospect_runs import payload as prospect_payload
from gtm.modules.prospect_runs import planning, queueing, readiness, review
from gtm.modules.prospect_runs.schemas import ContactReview
from gtm.modules.prospects.commands import mark_provenance
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import rules as sequence_rules
from gtm.modules.sourcing import backlog, runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import wire_agents, NOW, FakeStudio

SALES = {"sales", "partner"}


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


@pytest.fixture
def allowed(monkeypatch):
    monkeypatch.setattr(runs, "schedule_allowed", lambda: True)
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: True)


async def set_slot(session, studio_id: str | None = "wf-prospect", enabled: bool = True) -> None:
    slot = await session.get(StudioJobSlotRecord, "prospecting")
    slot.webhook_sealed, slot.enabled = f"https://external.beacon.li/api/v1/webhook/{studio_id}/runWorkflow?apiKey=test" if studio_id else None, enabled
    fix = await session.get(StudioJobSlotRecord, "prospecting.fix")
    fix.studio_id, fix.enabled = studio_id, enabled
    await wire_agents(session)
    await session.flush()


def person(first: str = "Dana", last: str = "Lee", **fields: Any) -> dict[str, Any]:
    slug = f"{first}-{last}".lower()
    return {
        "action": "create", "contact_id": None, "first_name": first, "last_name": last, "title": "VP Implementation", "seniority": "vp", "linkedin_url": f"https://www.linkedin.com/in/{slug}/",
        "email": f"{slug}@acme.com", "email_grade": "A", "email_source": "moltsets", "phone": "+15550100", "phone_type": "mobile", "phone_source": "fullenrich", "location": "Austin, TX", "timezone": "America/Chicago",
        "buying_role": "champion", "persona_match": "core", "rank": 1, "why_this_person": "Runs implementation", "role_verified_at": "2026-10-29T10:00:00Z", "evidence_url": "https://example.org/dana", **fields,
    }  # fmt: skip


def result(*contacts: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {"company_id": "", "contacts": list(contacts), "thin": False, "missing_roles": [], "notes": "", **fields}


async def backlog_row(session, domain: str = "acme.com", *, company_id: uuid.UUID | None = None, status: str = "approved", section: str = "sales", motion: str = "M1", **columns: Any) -> SourcingAccountRecord:
    reviewer = await make_user(session, role="sdr", name="Annie")
    row = SourcingAccountRecord(
        section=section, motion=motion, domain=domain, company_name=domain.split(".")[0].title(), status=status, company_id=company_id, reviewed_by_id=reviewer, backlog_at=NOW - timedelta(minutes=5), lead_package="P1",
        research={"personas": ["VP Implementation"], "bucket": "core"}, research_history=[], routing_notes=[], review_loop_state="none", **columns,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row


async def run_of(session, company_id: uuid.UUID, mode: str | None = None) -> StudioRunRecord:
    conditions = [StudioRunRecord.job_slot.in_(("prospecting", "prospecting.fix")), StudioRunRecord.request["company_id"].astext == str(company_id)]
    if mode:
        conditions.append(StudioRunRecord.request["mode"].astext == mode)
    return await session.scalar(select(StudioRunRecord).where(*conditions).order_by(StudioRunRecord.queued_at.desc()).execution_options(populate_existing=True).limit(1))


async def contacts_at(session, company_id: uuid.UUID) -> dict[str, ProspectRecord]:
    rows = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == company_id).execution_options(populate_existing=True))).all()
    return {row.name: row for row in rows}


async def run_mode(session, studio: FakeStudio, company_id: uuid.UUID, output: dict[str, Any], *, mode: str = "new", contact_id: uuid.UUID | None = None, now: datetime = NOW) -> StudioRunRecord:
    slot = await queueing.usable_slot(session)
    run = await queueing.queue_run(session, slot, company_id, mode, now, section="sales", contact_id=contact_id)
    assert run is not None
    await session.flush()
    await runs.tick(session, studio, now)
    await session.refresh(run)
    assert run.status == "running", run.error
    studio.finish(run.execution_id, output)
    await runs.tick(session, studio, now + timedelta(minutes=5))
    await session.refresh(run)
    return run


async def test_an_account_entering_the_backlog_gets_its_contacts_with_nobody_touching_it(db_session, studio, allowed):
    await set_slot(db_session)
    row = await backlog_row(db_session)

    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(row)
    assert row.company_id is not None and row.prospect_requested_at == NOW
    workflow, payload = studio.started[-1]
    assert workflow == "wf-prospect"
    assert payload["mode"] == "new" and payload["company_id"] == str(row.company_id) and payload["domain"] == "acme.com" and payload["company_name"] == "Acme"
    assert payload["motion"] == "M1" and payload["lead_package"] == "P1" and payload["personas"] == ["VP Implementation"] and payload["bucket"] == "core"
    assert payload["target_count"] == 8 and payload["min_count"] == 3 and payload["existing_contacts"] == [] and payload["contact_id"] is None
    # Studio's workflow reads its accounts list, as in a batch: one entry, the account itself (no list made every run fail, 3 Nov).
    [account] = payload["accounts"]
    assert account["mode"] == "new" and account["company_id"] == str(row.company_id) and account["domain"] == "acme.com" and account["existing_contacts"] == [] and "accounts" not in account

    run = await run_of(db_session, row.company_id)
    studio.finish(run.execution_id, result(
        person("Bea", "Buyer", buying_role="economic_buyer", rank=1), person("Cam", "Champion", rank=2), person("Sam", "Signer", buying_role="signer", rank=3), person("Ada", "Adjacent", buying_role="adjacent", persona_match="adjacent", rank=4),
    ))  # fmt: skip
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))

    people = await contacts_at(db_session, row.company_id)
    assert {name: contact.prospect_status for name, contact in people.items()} == {"Bea Buyer": "ready", "Cam Champion": "ready", "Sam Signer": "ready", "Ada Adjacent": "pending_review"}
    bea = people["Bea Buyer"]
    assert bea.email_grade == "A" and bea.email_status == "valid" and bea.email_verified and bea.phone_type == "mobile" and bea.timezone == "America/Chicago" and bea.rank == 1
    assert bea.prospected_at == NOW + timedelta(minutes=5) and bea.prospect_run_id == run.id and bea.role_verified_at == datetime(2026, 10, 29, 10, 0) and bea.evidence_url == "https://example.org/dana"
    assert bea.enrichment_data["prospecting"]["location"] == "Austin, TX"
    state = (await readiness.for_companies(db_session, [row.company_id]))[row.company_id]
    assert state.ready == 3 and state.pending == 1 and state.complete
    company = await db_session.get(AccountRecord, row.company_id)
    assert company.prospect_state == "done" and company.prospected_at == NOW + timedelta(minutes=5)
    run = await run_of(db_session, row.company_id)
    assert run.status == "succeeded" and run.counts["created"] == 4 and run.counts["to_review"] == 1 and run.counts["thin"] is False


@pytest.mark.parametrize("studio_id,enabled,is_allowed", [(None, True, True), ("wf", False, True), ("wf", True, False)])
async def test_nothing_starts_until_the_slot_is_set_up_and_this_environment_may_run_it(db_session, studio, monkeypatch, studio_id, enabled, is_allowed):
    monkeypatch.setattr(runs, "schedule_allowed", lambda: is_allowed)
    await set_slot(db_session, studio_id, enabled)
    row = await backlog_row(db_session)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(row)
    assert studio.started == [] and row.prospect_requested_at is None and row.company_id is None


async def test_a_company_made_for_the_backlog_stays_off_the_accounts_list_until_assigned(db_session, studio, allowed):
    await set_slot(db_session)
    row = await backlog_row(db_session)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(row)
    visible = lambda: db_session.scalars(accounts_repo.visible_accounts().where(AccountRecord.id == row.company_id))  # noqa: E731
    assert (await visible()).first() is None
    company = await db_session.get(AccountRecord, row.company_id)
    company.assigned_to_id = await make_user(db_session, role="ae")
    await db_session.flush()
    assert (await visible()).first() is not None


async def test_one_record_per_person_however_they_are_found(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    by_slug = await make_prospect(db_session, company, first_name="Lin", last_name="Kedin", email=None, linkedin_url="https://linkedin.com/in/Lin-Kedin")
    by_email = await make_prospect(db_session, company, first_name="Em", last_name="Ail", email="EM@acme.com")
    by_name = await make_prospect(db_session, company, first_name="Nia", last_name="Name", email=None)

    await run_mode(db_session, studio, company, result(
        person("Lindsay", "Kedin", linkedin_url="https://www.linkedin.com/in/lin-kedin/", email=None), person("Emily", "Ail", linkedin_url=None, email="em@acme.com"), person("Nia", "Name", linkedin_url=None, email=None), person("Brand", "New"),
    ))  # fmt: skip

    people = (await db_session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == company).execution_options(populate_existing=True))).all()
    assert len(people) == 4
    assert {by_slug, by_email, by_name} <= {contact.id for contact in people}


async def test_a_second_run_with_the_same_people_creates_nobody(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    first = await run_mode(db_session, studio, company, result(person()))
    second = await run_mode(db_session, studio, company, result(person(rank=4)), mode="reverify", now=NOW + timedelta(days=1))
    assert first.counts["created"] == 1 and second.counts["created"] == 0
    assert (await contacts_at(db_session, company))["Dana Lee"].rank == 4


async def test_a_persons_edit_is_never_overwritten_and_studios_value_waits_beside_it(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await run_mode(db_session, studio, company, result(person(title="VP Services")))
    dana = (await contacts_at(db_session, company))["Dana Lee"]
    dana.title = "SVP Services"
    mark_provenance(dana, ["title"], "manual")
    # An edit through the classic app, which leaves no mark, counts too.
    dana.phone = "+15559999"
    await db_session.flush()

    run = await run_mode(db_session, studio, company, result(person(title="Director", phone="+15551111", seniority="director")), mode="reverify", now=NOW + timedelta(days=1))

    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.title == "SVP Services" and dana.phone == "+15559999" and dana.seniority == "director"
    conflicts = dana.enrichment_data["prospecting_conflicts"]
    assert conflicts["title"]["studio"] == "Director" and conflicts["title"]["ours"] == "SVP Services" and conflicts["phone"]["studio"] == "+15551111"
    assert run.counts["conflicts"] == 2
    # Once the two agree there's nothing left to check.
    await run_mode(db_session, studio, company, result(person(title="SVP Services", phone="+15559999", seniority="director")), mode="reverify", now=NOW + timedelta(days=2))
    assert (await contacts_at(db_session, company))["Dana Lee"].enrichment_data["prospecting_conflicts"] == {}


async def test_a_value_from_before_prospecting_counts_as_someones(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.com", title="From a CSV")
    await run_mode(db_session, studio, company, result(person(email="dana@acme.com", title="VP Implementation")))
    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.title == "From a CSV" and dana.enrichment_data["prospecting_conflicts"]["title"]["studio"] == "VP Implementation"


async def test_what_annie_decided_stands_when_studio_looks_again(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await run_mode(db_session, studio, company, result(person(persona_match="adjacent", buying_role="adjacent")))
    dana = (await contacts_at(db_session, company))["Dana Lee"]
    dana.prospect_status, dana.buying_role = "ready", "champion"
    mark_provenance(dana, ["buying_role"], "manual")
    await db_session.flush()
    await run_mode(db_session, studio, company, result(person(persona_match="adjacent", buying_role="adjacent")), mode="reverify", now=NOW + timedelta(days=1))
    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.prospect_status == "ready" and dana.buying_role == "champion"


async def test_someone_who_said_no_or_was_rejected_stays_out(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    dnc = await make_prospect(db_session, company, first_name="Do", last_name="Not", email="do@acme.com", do_not_contact=True)
    legacy = await make_prospect(db_session, company, first_name="Old", last_name="Dnc", email="old@acme.com", call_disposition="do_not_contact_dnc")
    rejected = await make_prospect(db_session, company, first_name="Re", last_name="Jected", email="re@acme.com", prospect_status="rejected", prospect_suppressed_until=(NOW + timedelta(days=30)).date())
    expired = await make_prospect(db_session, company, first_name="Back", last_name="Again", email="back@acme.com", prospect_status="rejected", prospect_suppressed_until=(NOW - timedelta(days=1)).date())

    run = await run_mode(db_session, studio, company, result(
        person("Do", "Not", email="do@acme.com", linkedin_url=None, title="Changed"), person("Old", "Dnc", email="old@acme.com", linkedin_url=None, title="Changed"), person("Re", "Jected", email="re@acme.com", linkedin_url=None, title="Changed"),
        person("Back", "Again", email="back@acme.com", linkedin_url=None),
    ))  # fmt: skip

    _, payload = studio.started[-1]
    assert sorted(payload["suppressed_emails"]) == ["do@acme.com", "old@acme.com", "re@acme.com"]
    assert {item["contact_id"] for item in payload["existing_contacts"]} == {str(expired)}
    people = await contacts_at(db_session, company)
    assert people["Do Not"].title is None and people["Re Jected"].prospect_status == "rejected" and people["Back Again"].prospect_status == "pending_review"
    assert run.counts["suppressed"] == 3 and len(run.skipped) == 3 and {dnc, legacy, rejected}


async def test_someone_at_another_account_isnt_moved_or_duplicated(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    other = await make_account(db_session, name="Globex", domain="globex.com")
    theirs = await make_prospect(db_session, other, first_name="Dana", last_name="Lee", email="dana@globex.com", linkedin_url="https://linkedin.com/in/dana-lee")
    run = await run_mode(db_session, studio, company, result(person()))
    assert run.counts["elsewhere"] == 1 and await contacts_at(db_session, company) == {}
    assert (await db_session.get(ProspectRecord, theirs, populate_existing=True)).company_id == other


async def test_only_good_emails_can_be_sent_and_a_bad_address_stays_marked(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await run_mode(db_session, studio, company, result(person("Good", "Grade", email_grade="B"), person("Weak", "Grade", email_grade="C"), person("Not", "Graded", email_grade=None)))
    people = await contacts_at(db_session, company)
    assert review.sendable(people["Good Grade"]) and not review.sendable(people["Weak Grade"])
    # Studio found it and didn't grade it, which isn't the same as an email from before grades.
    assert people["Not Graded"].email_grade == "C" and not review.sendable(people["Not Graded"])
    older = await db_session.get(ProspectRecord, await make_prospect(db_session, company, first_name="Old", last_name="Timer", email="old-timer@acme.com"))
    assert older.email_grade is None and review.sendable(older)
    assert people["Weak Grade"].email_status == "unknown" and people["Weak Grade"].email == "weak-grade@acme.com"
    good = people["Good Grade"]
    good.email_status = "bounced"
    await db_session.flush()
    await run_mode(db_session, studio, company, result(person("Good", "Grade", email_grade="A")), mode="reverify", now=NOW + timedelta(days=1))
    assert (await contacts_at(db_session, company))["Good Grade"].email_status == "bounced"
    await run_mode(db_session, studio, company, result(person("Good", "Grade", email="better@acme.com", email_grade="A")), mode="reverify", now=NOW + timedelta(days=2))
    good = (await contacts_at(db_session, company))["Good Grade"]
    assert good.email == "better@acme.com" and good.email_status == "valid"


async def test_an_address_another_contact_has_isnt_taken_from_them(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await make_prospect(db_session, company, first_name="First", last_name="Owner", email="shared@acme.com")
    fixing = await make_prospect(db_session, company, first_name="Fix", last_name="Me", email=None)
    await run_mode(db_session, studio, company, result(person("Fix", "Me", contact_id=str(fixing), email="shared@acme.com", linkedin_url=None)), mode="fix_contact", contact_id=fixing)
    fixed = (await contacts_at(db_session, company))["Fix Me"]
    assert fixed.email is None and fixed.enrichment_data["prospecting_conflicts"]["email"]["studio"] == "shared@acme.com"


async def test_fix_contact_is_about_one_person_and_leaves_the_account_alone(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    fixing = await make_prospect(db_session, company, first_name="Fix", last_name="Me", email=None)
    run = await run_mode(db_session, studio, company, result(person("Fixed", "Name", email="fix@acme.com", linkedin_url=None)), mode="fix_contact", contact_id=fixing)
    fixed = await db_session.get(ProspectRecord, fixing, populate_existing=True)
    assert run.status == "succeeded" and fixed.email == "fix@acme.com"
    _, payload = studio.started[-1]
    assert payload["mode"] == "fix_contact" and payload["contact_id"] == str(fixing)
    company_row = await db_session.get(AccountRecord, company, populate_existing=True)
    assert company_row.prospected_at is None and company_row.prospect_state is None


async def test_a_thin_account_says_so_tells_the_reviewer_and_clears_when_enough_are_approved(db_session, studio):
    await set_slot(db_session)
    settings = await notification_settings.load(db_session)
    settings.sales_reviewers = ["annie@beacon.li"]
    company = await make_account(db_session, name="Acme", domain="acme.com")
    row = await backlog_row(db_session, company_id=company)
    await run_mode(db_session, studio, company, result(person("Bea", "Buyer", buying_role="economic_buyer"), person("Ada", "Adjacent", buying_role="champion", persona_match="adjacent"), person("Sam", "Signer", buying_role="signer", persona_match="adjacent"), notes="Small services team"))

    assert [(item.company_name, item.ready, item.pending) for item in await backlog.thin_accounts(db_session, "sales")] == [("Acme", 1, 2)]
    assert (await backlog.thin_accounts(db_session, "sales"))[0].missing == ["a champion", "2 more ready contacts"]
    emails = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "contacts.thin"))).all()
    assert len(emails) == 1 and emails[0].recipients == ["annie@beacon.li"] and emails[0].subject == "Thin account: Acme"
    assert "Still needs: a champion, 2 more ready contacts" in emails[0].body and "Small services team" in emails[0].body
    assert await backlog.action_item_count(db_session, "sales", NOW.date()) == 1
    listed, _ = await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 10, 0, NOW.date())
    assert listed[0].contacts_thin and listed[0].contacts_ready == 1 and listed[0].contacts_pending == 2 and listed[0].contacts_state == "done"

    actor = Actor(user_id=row.reviewed_by_id, role="sdr", name="Annie", email="annie@beacon.li")
    people = await contacts_at(db_session, company)
    await review.review_contact(db_session, actor, SALES, row.id, people["Ada Adjacent"].id, ContactReview(decision="approve"), NOW)
    view = await review.review_contact(db_session, actor, SALES, row.id, people["Sam Signer"].id, ContactReview(decision="approve"), NOW)
    assert view.thin is False and view.ready == 3 and view.missing == []
    assert await backlog.thin_accounts(db_session, "sales") == []


async def test_rejecting_keeps_them_out_for_180_days_and_a_chosen_role_stays(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    row = await backlog_row(db_session, company_id=company)
    await run_mode(db_session, studio, company, result(person(persona_match="adjacent", buying_role="adjacent")))
    dana = (await contacts_at(db_session, company))["Dana Lee"]
    actor = Actor(user_id=row.reviewed_by_id, role="sdr", name="Annie", email="annie@beacon.li")

    await review.review_contact(db_session, actor, SALES, row.id, dana.id, ContactReview(buying_role="champion"), NOW)
    assert dana.buying_role == "champion" and dana.enrichment_data["_provenance"]["buying_role"]["source"] == "manual"
    await review.review_contact(db_session, actor, SALES, row.id, dana.id, ContactReview(decision="reject"), NOW)
    assert dana.prospect_status == "rejected" and dana.prospect_suppressed_until == (NOW + timedelta(days=180)).date()
    dana.do_not_contact = True
    await db_session.flush()
    with pytest.raises(Conflict, match="asked not to be contacted"):
        await review.review_contact(db_session, actor, SALES, row.id, dana.id, ContactReview(decision="approve"), NOW)
    other = await make_prospect(db_session, await make_account(db_session, name="Globex", domain="globex.com"))
    with pytest.raises(NotFound):
        await review.review_contact(db_session, actor, SALES, row.id, other, ContactReview(decision="approve"), NOW)


async def test_adding_someone_by_linkedin_makes_them_ready_and_asks_studio_for_the_rest(db_session, studio):
    await set_slot(db_session)
    row = await backlog_row(db_session)
    actor = Actor(user_id=row.reviewed_by_id, role="sdr", name="Annie", email="annie@beacon.li")

    view = await review.add_by_linkedin(db_session, actor, SALES, row.id, "linkedin.com/in/jane-doe-12345", NOW)

    assert [(contact.name, contact.prospect_status) for contact in view.contacts] == [("Jane Doe", "ready")]
    await db_session.refresh(row)
    contact_id = view.contacts[0].id
    run = await run_of(db_session, row.company_id, "fix_contact")
    assert run.request["contact_id"] == str(contact_id)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    studio.finish(run.execution_id, result(person("Janet", "Doe-Smith", contact_id=str(contact_id), linkedin_url="https://www.linkedin.com/in/someone-else", email="janet@acme.com")))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))
    contact = await db_session.get(ProspectRecord, contact_id, populate_existing=True)
    # Studio's name replaces the guess, and the address a person gave stays.
    assert contact.name == "Janet Doe-Smith" and contact.email == "janet@acme.com" and contact.linkedin_url == "https://linkedin.com/in/jane-doe-12345"
    assert contact.prospect_status == "ready"

    with pytest.raises(Unprocessable):
        await review.add_by_linkedin(db_session, actor, SALES, row.id, "https://example.com/in/x", NOW)
    await make_prospect(db_session, await make_account(db_session, name="Globex", domain="globex.com"), linkedin_url="https://linkedin.com/in/taken")
    with pytest.raises(Conflict, match="another account"):
        await review.add_by_linkedin(db_session, actor, SALES, row.id, "https://www.linkedin.com/in/taken/", NOW)


async def test_finding_again_checks_a_prospected_account_and_doesnt_double_up(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    row = await backlog_row(db_session, company_id=company)
    actor = Actor(user_id=row.reviewed_by_id, role="sdr", name="Annie", email="annie@beacon.li")
    assert (await review.find_again(db_session, actor, SALES, row.id, NOW)).queued
    assert not (await review.find_again(db_session, actor, SALES, row.id, NOW)).queued
    run = await run_of(db_session, company)
    assert run.request["mode"] == "new" and (await db_session.get(AccountRecord, company)).prospect_state == "finding"
    with pytest.raises(Forbidden):
        await review.find_again(db_session, actor, {"partner"}, row.id, NOW)


async def test_backfill_goes_20_an_hour_and_skips_what_has_enough(db_session, studio):
    await set_slot(db_session)
    rich = await make_account(db_session, name="Rich", domain="rich.com")
    for index in range(3):
        await make_prospect(db_session, rich, first_name=f"P{index}", prospect_status="ready")
    actor_id = await make_user(db_session, role="admin", name="Rakesh", email=f"r{uuid.uuid4().hex[:6]}@beacon.li")
    actor = Actor(user_id=actor_id, role="admin", name="Rakesh", email="rakesh@beacon.li")
    await backlog_row(db_session, "rich.com", company_id=rich, prospect_requested_at=NOW)
    first = await backlog_row(db_session, "one.com", prospect_requested_at=NOW)
    second = await backlog_row(db_session, "two.com", status="assigned", company_id=await make_account(db_session, name="Two", domain="two.com"))
    third = await backlog_row(db_session, "three.com", status="snoozed")
    await backlog_row(db_session, "gone.com", status="dismissed")
    await backlog_row(db_session, "open.com", status="pending_review")

    assert await planning.backfill_count(db_session, SALES) == 3
    assert await planning.backfill(db_session, actor, SALES, NOW) == 3

    queued = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting").order_by(StudioRunRecord.queued_at))).all()
    assert [run.queued_at for run in queued] == [NOW, NOW + timedelta(minutes=3), NOW + timedelta(minutes=6)]
    await db_session.refresh(first)
    assert first.company_id is not None and third.status == "snoozed" and second.company_id is not None
    await runs.tick(db_session, studio, NOW)
    assert len(studio.started) == 1
    await runs.tick(db_session, studio, NOW + timedelta(minutes=3))
    assert len(studio.started) == 2
    # A second press lines up nothing that's already waiting, and whatever's new goes after them.
    assert await planning.backfill(db_session, actor, SALES, NOW + timedelta(minutes=3)) == 0


async def test_customers_are_only_prospected_when_a_rep_asks(db_session):
    await set_slot(db_session)
    slot = await queueing.usable_slot(db_session)
    customer = await make_account(db_session, name="Bought", domain="bought.com")
    await make_deal(db_session, customer, stage="closed_won")
    prospect = await make_account(db_session, name="Prospect", domain="prospect.com")
    await make_deal(db_session, prospect, stage="closed_lost")
    rep = await make_user(db_session, role="ae")
    actor_id = await make_user(db_session, role="admin", name="Rakesh", email=f"r{uuid.uuid4().hex[:6]}@beacon.li")
    await backlog_row(db_session, "bought.com", status="assigned", company_id=customer)
    await backlog_row(db_session, "prospect.com", status="assigned", company_id=prospect)

    assert await queueing.queue_run(db_session, slot, customer, "new", NOW) is None
    assert await planning.backfill_count(db_session, SALES) == 1
    assert await planning.backfill(db_session, Actor(user_id=actor_id, role="admin", name="Rakesh", email="rakesh@beacon.li"), SALES, NOW) == 1
    assert await queueing.queue_run(db_session, slot, customer, "new", NOW, started_by=rep) is not None


async def test_assigning_checks_again_what_was_prospected_long_ago_and_finds_what_never_was(db_session, allowed):
    await set_slot(db_session)
    ae = await make_user(db_session, role="ae")
    actor = Actor(user_id=ae, role="admin", name="Annie", email="annie@beacon.li")
    stale = await make_account(db_session, name="Stale", domain="stale.com", prospected_at=NOW - timedelta(days=61))
    fresh = await make_account(db_session, name="Fresh", domain="fresh.com", prospected_at=NOW - timedelta(days=59))
    never = await make_account(db_session, name="Never", domain="never.com")
    rows = [await backlog_row(db_session, "stale.com", company_id=stale, prospect_requested_at=NOW), await backlog_row(db_session, "fresh.com", company_id=fresh, prospect_requested_at=NOW), await backlog_row(db_session, "never.com", company_id=never, prospect_requested_at=NOW)]

    await backlog.assign(db_session, actor, SALES, [row.id for row in rows], ae, NOW)

    assert (await run_of(db_session, stale)).request["mode"] == "reverify"
    assert await run_of(db_session, fresh) is None
    assert (await run_of(db_session, never)).request["mode"] == "new"


async def test_a_run_that_fails_says_so_on_the_account(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    slot = await queueing.usable_slot(db_session)
    await queueing.queue_run(db_session, slot, company, "new", NOW, section="sales")
    await db_session.flush()
    studio.fail_start = StudioNotConnected("Studio isn't connected")
    await runs.tick(db_session, studio, NOW)
    row = await db_session.get(AccountRecord, company, populate_existing=True)
    assert row.prospect_state == "failed" and "isn't connected" in row.prospect_error
    studio.fail_start = None

    run = await queueing.queue_run(db_session, slot, company, "new", NOW, section="sales")
    await db_session.flush()
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    studio.finish(run.execution_id, {}, status="failed")
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))
    row = await db_session.get(AccountRecord, company, populate_existing=True)
    assert row.prospect_state == "failed" and row.prospected_at is None


async def test_do_not_contact_on_the_record_stops_a_sequence_too():
    record = lambda **fields: type("Row", (), {"call_disposition": None, "account_status": None, "sequence_status": None, "instantly_status": None, "linkedin_status": None, **fields})()  # noqa: E731
    assert sequence_rules.contact_stop(record(do_not_contact=True)) == "do_not_contact"
    assert sequence_rules.contact_stop(record(do_not_contact=False)) is None
    assert sequence_rules.contact_stop(record()) is None


async def test_contacts_waiting_for_review_get_one_email_a_day_per_section(db_session):
    settings = await notification_settings.load(db_session)
    settings.sales_reviewers, settings.partner_reviewers = ["annie@beacon.li"], ["shahrukh@beacon.li"]
    acme = await make_account(db_session, name="Acme", domain="acme.com")
    globex = await make_account(db_session, name="Globex", domain="globex.com")
    await backlog_row(db_session, "acme.com", company_id=acme)
    await backlog_row(db_session, "globex.com", company_id=globex, section="partner", motion="M3")
    await make_prospect(db_session, acme, first_name="One", prospect_status="pending_review")
    await make_prospect(db_session, acme, first_name="Two", prospect_status="pending_review")
    await make_prospect(db_session, globex, first_name="Three", prospect_status="pending_review")
    await make_prospect(db_session, acme, first_name="Ready", prospect_status="ready")
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "contacts_to_review"))
    at_nine = datetime(2026, 10, 30, 16, 0)  # 09:00 in Los Angeles.

    await schedule.run_due(db_session, at_nine)
    emails = {row.recipients[0]: row for row in (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "contacts.to_review"))).all()}
    assert set(emails) == {"annie@beacon.li", "shahrukh@beacon.li"}
    assert emails["annie@beacon.li"].subject == "Contacts to review: 2 in Sales Account Sourcing" and "Acme: 2" in emails["annie@beacon.li"].body
    await db_session.refresh(rule)
    assert rule.last_run_on == "2026-10-30"
    await schedule.run_due(db_session, at_nine + timedelta(minutes=1))
    assert len((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "contacts.to_review"))).all()) == 2


def test_the_new_rules_only_use_tokens_they_can_fill():
    path = next(Path(__file__).resolve().parents[2].glob("alembic/versions/191_*.py"))
    spec = importlib.util.spec_from_file_location("migration_191", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for rule in module.RULES:
        written = f"{rule['email_subject']}\n{rule['email_template']}"
        assert render.unknown_tokens(written, EVENTS[rule["event"]].tokens) == [], rule["key"]
        assert "{" not in render.fill(written, {}), rule["key"]


async def test_the_review_api_opens_only_to_its_section_and_the_backfill_only_to_who_sets_up_sourcing(api, db_session):
    await set_slot(db_session)
    reviewer = await make_user(db_session, role="sdr")
    db_session.add(UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True))
    outsider = await make_user(db_session, role="ae")
    admin = await make_user(db_session, role="admin", name="Rakesh", email=f"r{uuid.uuid4().hex[:6]}@beacon.li")
    await db_session.flush()
    headers, other, boss = bearer(token_for(reviewer, "sdr")), bearer(token_for(outsider, "ae")), bearer(token_for(admin, "admin"))
    company = await make_account(db_session, name="Acme", domain="acme.com")
    contact = await make_prospect(db_session, company, first_name="Dana", prospect_status="pending_review", why_this_person="Runs services", email_grade="C", enrichment_data={"prospecting_conflicts": {"title": {"ours": "A", "studio": "B"}}})
    row = await backlog_row(db_session, company_id=company, prospect_requested_at=NOW)
    await db_session.commit()
    path = f"/api/v2/sourcing/backlog/{row.id}/contacts"

    assert (await api.get(path, headers=other)).status_code == 403
    found = (await api.get(path, headers=headers)).json()
    assert found["pending"] == 1 and found["contacts"][0]["why_this_person"] == "Runs services" and found["contacts"][0]["email_sendable"] is False
    assert found["contacts"][0]["conflicts"] == [{"field": "title", "ours": "A", "studio": "B"}]
    changed = await api.patch(f"{path}/{contact}", json={"decision": "approve", "buying_role": "champion"}, headers=headers)
    assert changed.status_code == 200 and changed.json()["ready"] == 1 and changed.json()["contacts"][0]["buying_role"] == "champion"
    assert (await api.patch(f"{path}/{contact}", json={"buying_role": "boss"}, headers=headers)).status_code == 422
    assert (await api.post(path, json={"linkedin_url": "https://linkedin.com/in/ada"}, headers=headers)).status_code == 201
    assert (await api.post(f"{path}/find", headers=headers)).json()["queued"] is True

    assert (await api.get("/api/v2/sourcing/prospecting/backfill", headers=headers)).status_code == 403
    preview = (await api.get("/api/v2/sourcing/prospecting/backfill", headers=boss)).json()
    assert preview["connected"] is True and preview["accounts"] >= 1
    started = await api.post("/api/v2/sourcing/prospecting/backfill", headers=boss)
    assert started.status_code == 202


def elsewhere(first: str = "Dana", last: str = "Lee", **fields: Any) -> dict[str, Any]:
    """How Prospecting 1 reports someone whose email is at another company."""
    return person(first, last, email="dana@globex.com", email_status="other_company", email_other_company="dana@globex.com", left_company_suspected=True, **fields)


async def test_an_email_at_another_company_holds_them_for_review_and_is_never_theirs(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")

    run = await run_mode(db_session, studio, company, result(elsewhere()))

    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.email is None and dana.email_grade is None
    assert dana.email_status == "elsewhere" and dana.email_verified is False and dana.prospect_status == "pending_review"
    assert dana.enrichment_data["prospecting"] == {"location": "Austin, TX", "left_company_suspected": True, "email_other_company": "dana@globex.com"}
    assert not sequence_rules.can_be_emailed(dana) and not review.sendable(dana)
    assert run.status == "succeeded" and run.counts["left_company"] == 1 and run.counts["to_review"] == 1


async def test_someone_ready_with_a_good_email_stops_being_sendable_when_this_comes_back(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    person_id = await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.com", email_grade="A", email_status="valid", email_verified=True, prospect_status="ready", persona_match="core")

    # "keep" means Studio changes none of their fields, and this still has to land.
    await run_mode(db_session, studio, company, result(elsewhere(action="keep", contact_id=str(person_id))))

    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.email == "dana@acme.com" and dana.email_status == "elsewhere" and dana.prospect_status == "pending_review"
    assert not sequence_rules.can_be_emailed(dana)
    assert dana.enrichment_data["prospecting"]["email_other_company"] == "dana@globex.com"


async def test_being_flagged_twice_doesnt_slip_them_through_and_an_approval_stands(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await run_mode(db_session, studio, company, result(elsewhere()))
    # Waiting for review, and a core match: without the hold, the second run would make them ready.
    await run_mode(db_session, studio, company, result(elsewhere()), now=NOW + timedelta(hours=1))
    assert (await contacts_at(db_session, company))["Dana Lee"].prospect_status == "pending_review"

    (await contacts_at(db_session, company))["Dana Lee"].prospect_status = "ready"
    await db_session.flush()
    await run_mode(db_session, studio, company, result(elsewhere()), now=NOW + timedelta(hours=2))

    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.prospect_status == "ready" and not sequence_rules.can_be_emailed(dana)


async def test_someone_who_said_no_stays_out_and_a_bounce_stays_a_bounce(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await make_prospect(db_session, company, first_name="Rae", last_name="Kim", email="rae@acme.com", email_status="bounced", prospect_status="ready", persona_match="core", linkedin_url="https://www.linkedin.com/in/rae-kim/")
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", do_not_contact=True, prospect_status="ready", linkedin_url="https://www.linkedin.com/in/dana-lee/")

    run = await run_mode(db_session, studio, company, result(elsewhere(), elsewhere("Rae", "Kim")))

    people = await contacts_at(db_session, company)
    assert people["Dana Lee"].email_status != "elsewhere" and run.counts["suppressed"] == 1
    assert people["Rae Kim"].email_status == "bounced" and people["Rae Kim"].prospect_status == "pending_review"
    assert people["Rae Kim"].enrichment_data["prospecting"]["left_company_suspected"] is True


async def test_a_good_email_later_clears_it_and_they_go_back_to_ready(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await run_mode(db_session, studio, company, result(elsewhere()))

    await run_mode(db_session, studio, company, result(person()), now=NOW + timedelta(hours=1))

    dana = (await contacts_at(db_session, company))["Dana Lee"]
    assert dana.email == "dana-lee@acme.com" and dana.email_status == "valid" and dana.prospect_status == "ready" and sequence_rules.can_be_emailed(dana)
    assert "left_company_suspected" not in dana.enrichment_data["prospecting"] and "email_other_company" not in dana.enrichment_data["prospecting"]
    assert dana.enrichment_data["prospecting"]["location"] == "Austin, TX"


async def test_a_flag_on_only_one_field_still_counts_and_studio_hears_its_own_word_back(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await run_mode(db_session, studio, company, result(person(email_status="other_company"), person("Rae", "Kim", email="rae@globex.com", left_company_suspected=True)))
    people = await contacts_at(db_session, company)
    assert people["Dana Lee"].email is None and people["Dana Lee"].email_status == "elsewhere"
    # With no separate field, the address they sent is the one kept aside.
    assert people["Rae Kim"].email is None and people["Rae Kim"].enrichment_data["prospecting"]["email_other_company"] == "rae@globex.com"

    built = await prospect_payload.account_payload(db_session, await db_session.get(AccountRecord, company), "new", None, NOW)

    assert {row["email_status"] for row in built["existing_contacts"]} == {"other_company"}


async def test_one_accounts_run_takes_its_people_when_studio_answers_with_an_accounts_list(db_session, studio):
    await set_slot(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    other = str(uuid.uuid4())
    answer = {"accounts": [result(person("Not", "Ours"), company_id=other), result(person("Bea", "Buyer"), company_id=str(company))]}

    run = await run_mode(db_session, studio, company, answer)

    assert run.status == "succeeded" and run.counts["created"] == 1
    assert set(await contacts_at(db_session, company)) == {"Bea Buyer"}
