"""The email check before sending (spec 38): the flag, the Validate email button, and what a rep does with the answer."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select

from gtm.modules.outreach import actions, page
from gtm.modules.outreach.vocabulary import ELSEWHERE_HOLD
from gtm.modules.prospect_runs import email_check, email_doubts, email_views
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.service import domain_mismatch
from gtm.modules.sequences import rules
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents
from tests.gtm.test_gtm_outreach import connect_step, draft_of, email_step, enrolled, person, rep_actor, sequence_with, written

NOW = datetime(2026, 11, 2, 16, 0)


def contact(email: str = "dana.lee@acme.com", **fields: Any) -> SimpleNamespace:
    values = {"email": email, "first_name": "Dana", "last_name": "Lee", "email_status": "unknown", "email_grade": None, "email_source": None, "source": None, "sequence_status": None, "instantly_status": None, "enrichment_data": {}, "prospected_at": None}
    return SimpleNamespace(**{**values, **fields})


def doubts(person_: SimpleNamespace, domain: str | None = "acme.com", aliases: Any = None, **kwargs: Any) -> list[str]:
    return email_doubts.doubts_of(person_, domain, aliases, now=NOW, **kwargs)


@pytest.mark.parametrize("fields", [{}, {"email_status": "unknown"}, {"email_grade": "A"}, {"email_grade": "B", "email_status": "valid"}])
def test_unknown_status_or_no_grade_is_no_reason_on_its_own(fields):
    assert doubts(contact(**fields)) == []


@pytest.mark.parametrize(("email", "domain", "aliases"), [
    ("brian.scheer@ice.com", "mortgagetech.ice.com", None),  # A parent's address.
    ("dana.lee@mortgagetech.ice.com", "ice.com", None),  # A subdomain's.
    ("dana.lee@us.ice.com", "mortgagetech.ice.com", None),  # A sibling's.
    ("dana.lee@acme.com", "www.acme.com", "null"),
    ("dana.lee@acme.io", "acme.com", ["acme.io"]),
    ("dana.lee@reward360.co", "reward360.ai", None),  # The same name on another ending.
    ("dana.lee@fr.esker.com.au", "esker.com.au", None),
    ("dana.lee@anything.com", "acme.unknown", None),  # Nothing to judge it by.
    ("dana.lee@anything.com", None, None),
])
def test_a_parent_subdomain_or_alias_is_the_same_company(email, domain, aliases):
    assert doubts(contact(email), domain, aliases) == []
    assert domain_mismatch(email, domain, aliases if isinstance(aliases, list) else None) is False


@pytest.mark.parametrize(("email", "domain"), [("dana.lee@globex.com", "acme.com"), ("dana.lee@ice.co.uk", "mortgagetech.ice.com"), ("dana.lee@other.com.au", "esker.com.au")])
def test_a_different_company_is_flagged_and_says_so(email, domain):
    reasons = doubts(contact(email), domain)
    assert len(reasons) == 1 and email.split("@")[1] in reasons[0] and domain in reasons[0]
    assert domain_mismatch(email, domain, None) is True


def test_a_domain_the_ai_check_accepted_passes_and_one_it_didnt_carries_its_reason():
    """The AI domain check (prospect_runs/domain_fit.py) hands these in. With nothing handed in, the flag is word for word as before."""
    found = contact("dana.lee@sscinc.com")
    assert doubts(found, "ssctech.com") == ["It's on sscinc.com, which isn't ssctech.com."]
    assert doubts(found, "ssctech.com", accepted={"sscinc.com"}) == [] and domain_mismatch(found.email, "ssctech.com", None, frozenset({"sscinc.com"})) is False
    assert doubts(found, "ssctech.com", ai_reasons={"sscinc.com": "A different firm."}) == ["It's on sscinc.com, which isn't ssctech.com. AI check: A different firm."]
    assert doubts(contact("dana@gmail.com"), "ssctech.com", accepted={"gmail.com"}) == ["It's a personal mailbox."]
    assert "It bounced before." in doubts(contact("dana.lee@sscinc.com", email_status="bounced"), "ssctech.com", accepted={"sscinc.com"})
    assert doubts(found, "acme.unknown", accepted={"other.com"}) == []  # still nothing to judge by


@pytest.mark.parametrize(("fields", "word"), [
    ({"email_status": "bounced"}, "bounced"),
    ({"sequence_status": "bounced"}, "bounced"),
    ({"instantly_status": "bounced"}, "bounced"),
    ({"email_status": "elsewhere"}, "left"),
    ({"enrichment_data": {"prospecting": {"left_company_suspected": True}}}, "left"),
    ({"email_grade": "C"}, "graded C"),
    ({"email_grade": "D"}, "graded D"),
    ({"email_grade": "F"}, "graded F"),
    ({"email_status": "risky"}, "risky"),
    ({"email_status": "catch_all"}, "catch-all"),
])
def test_each_reason_in_plain_words(fields, word):
    reasons = doubts(contact(**fields))
    assert len(reasons) == 1 and word in reasons[0]


@pytest.mark.parametrize("email", ["dana.lee@gmail.com", "dana@yahoo.com", "dana@outlook.com", "dana@hotmail.com", "dana@icloud.com"])
def test_a_personal_mailbox_is_flagged_once(email):
    assert doubts(contact(email)) == ["It's a personal mailbox."]


@pytest.mark.parametrize("local", ["info", "sales", "support", "hello", "admin", "hr", "careers"])
def test_a_shared_address_is_flagged(local):
    assert doubts(contact(f"{local}@acme.com")) == ["It's a shared address, not a person's."]


@pytest.mark.parametrize(("local", "first", "last", "ok"), [
    ("dana.lee", "Dana", "Lee", True),
    ("dlee", "Dana", "Lee", True),
    ("dl", "Dana", "Lee", True),
    ("alex", "Alexander", "Roth", True),
    ("jose", "José", "Núñez", True),
    ("mary-anne", "Mary Anne", "Fox", True),
    ("zz99", "Dana", "Lee", False),
    ("procurement", "Dana", "Lee", False),
])
def test_a_name_match_looks_for_any_trace_of_them(local, first, last, ok):
    assert email_doubts.looks_like_their_name(local, first, last) is ok


@pytest.mark.parametrize(("fields", "flagged"), [
    ({"source": "rep_sheet"}, True),
    ({"email_source": "rep_sheet"}, True),
    ({"enrichment_data": {"source": "personal_email_sync"}}, True),
    ({"enrichment_data": {"source": "prospect_csv_upload"}}, True),
    ({"enrichment_data": {"source": "prospect_csv_upload"}, "email_source": "moltsets"}, False),  # MoltSets returned them together.
    ({"email_source": "moltsets"}, False),
    ({}, False),
])
def test_a_name_mismatch_only_counts_for_gmail_sync_and_sheets(fields, flagged):
    assert bool(doubts(contact("zz99@acme.com", **fields))) is flagged


def test_a_job_change_counts_only_if_it_came_in_after_the_email_was_found():
    found = contact(prospected_at=NOW - timedelta(days=5))
    assert "job change" in doubts(found, moved_at=NOW - timedelta(days=1))[0]
    assert doubts(found, moved_at=NOW - timedelta(days=9)) == []


def test_a_test_prospect_isnt_flagged_for_its_domain_or_name():
    assert doubts(contact("rakesh+tp1@beacon.li", source="rep_sheet")) == []
    assert "bounced" in doubts(contact("rakesh+tp1@beacon.li", email_status="bounced"))[0]


def test_a_check_clears_the_flag_for_that_address_only():
    verified = {"email_check": {"email": "dana@globex.com", "verdict": "verified", "checked_at": NOW.isoformat()}}
    assert doubts(contact("dana@globex.com", enrichment_data=verified)) == []
    assert doubts(contact("dana@another.com", enrichment_data=verified)) != []
    assert "It bounced before." in doubts(contact("dana@globex.com", enrichment_data=verified, email_status="bounced"))


# The check itself


async def setup(session, *, email: str | None = None, domain: str = "acme.com", **fields: Any) -> tuple[Actor, ProspectRecord]:
    rep = await rep_actor(session)
    await wire_agents(session, "prospecting.fix")
    company = await make_account(session, name="Acme", domain=f"{uuid.uuid4().hex[:5]}.{domain}", assigned_to_id=rep.user_id)
    address = email or f"dana.{uuid.uuid4().hex[:5]}@{domain}"
    contact_id = await person(session, rep, company, "Dana", email=address, **fields)
    return rep, await session.get(ProspectRecord, contact_id)


async def check(session, studio: FakeStudio, rep: Actor, found: ProspectRecord, answer: dict[str, Any] | None = None, now: datetime = NOW) -> StudioRunRecord:
    run = await email_check.start(session, rep, found.id, now)
    assert run is not None
    claimed = await runs._claim(session, run.id, "queued")
    await runs._start(session, claimed, studio, now)
    await session.commit()
    if answer is not None:
        studio.finish(str(run.id), {"mode": "verify_email", "contact_id": str(found.id), "contacts": [], "usage": {"moltsets_calls": 1, "email_lookups": 1}, **answer})
        await studio.post_pending(session, now + timedelta(seconds=8))
    await session.refresh(found)
    await session.refresh(run)
    return run


async def state(session, rep: Actor, found: ProspectRecord, now: datetime = NOW):
    return await email_check.view(session, rep, found.id, now)


async def test_a_check_tells_the_contact_fixer_what_the_spec_lists_and_shows_checking(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    studio = FakeStudio()
    run = await check(db_session, studio, rep, found)
    target, sent = studio.started[0]
    assert target == "agent-prospecting.fix" and run.status == "running" and run.started_by_id == rep.user_id
    assert {"mode", "contact_id", "first_name", "last_name", "title", "email", "linkedin_url", "company_name", "domain", "account_domains", "doubt_reasons"} <= set(sent)
    assert sent["mode"] == "verify_email" and sent["email"] == "dana@globex.com" and sent["crm_run_id"] == str(run.id) and "globex.com" in sent["doubt_reasons"][0]
    assert (await state(db_session, rep, found)).state == "checking"
    # Nobody double-spends by clicking twice.
    assert await email_check.start(db_session, rep, found.id, NOW) is None


async def test_verified_clears_the_flag_and_makes_the_address_valid(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", email_status="unknown", grade="C")
    assert not rules.can_be_emailed(found) and (await state(db_session, rep, found)).doubts
    run = await check(db_session, FakeStudio(), rep, found, {"verdict": "verified", "email_grade": "A", "note": "Same address."})
    seen = await state(db_session, rep, found)
    assert (seen.state, seen.grade, seen.doubts, seen.can_check) == ("verified", "A", [], False)
    assert found.email_status == "valid" and found.email_verified is True and found.email_grade == "A" and rules.can_be_emailed(found)
    assert run.status == "succeeded" and run.usage == {"moltsets_calls": 1, "email_lookups": 1} and run.counts["verdict"] == "verified"
    kept = found.enrichment_data["email_check"]
    assert kept["verdict"] == "verified" and kept["checked_at"]


async def test_a_good_address_with_no_doubts_stays_quiet_and_still_gets_checked(db_session):
    rep, found = await setup(db_session, grade="A")
    assert (await state(db_session, rep, found)).doubts == [] and (await state(db_session, rep, found)).can_check
    await check(db_session, FakeStudio(), rep, found, {"verdict": "unverified", "email_grade": "C", "note": "Only a C."})
    seen = await state(db_session, rep, found)
    # A lookup that couldn't confirm it doesn't mark it down: the rep decides.
    assert seen.state == "unverified" and seen.doubts == [] and found.email_grade == "A" and rules.can_be_emailed(found)


async def test_a_different_address_is_only_offered_until_the_rep_takes_it(db_session):
    rep, found = await setup(db_session, email="old@globex.com", email_status="bounced", grade="F", sequence_status="bounced")
    assert not rules.can_be_emailed(found)
    await check(db_session, FakeStudio(), rep, found, {"verdict": "different_email", "suggested_email": "dana.lee@acme.com", "email_grade": "A"})
    seen = await state(db_session, rep, found)
    assert seen.state == "different_email" and seen.suggested_email == "dana.lee@acme.com" and found.email == "old@globex.com" and seen.doubts

    taken = await email_check.use_suggested(db_session, rep, found.id, NOW)
    await db_session.refresh(found)
    assert found.email == "dana.lee@acme.com" and found.email_status == "valid" and found.email_grade == "A" and found.sequence_status is None
    assert taken.state == "verified" and taken.doubts == [] and rules.can_be_emailed(found)
    assert found.enrichment_data["email_check"]["previous_email"] == "old@globex.com"
    with pytest.raises(Unprocessable):
        await email_check.use_suggested(db_session, rep, found.id, NOW)


async def test_keeping_the_old_address_changes_nothing_and_says_so(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "different_email", "suggested_email": "dana.lee@acme.com", "email_grade": "A"})
    seen = await email_check.keep_old(db_session, rep, found.id, NOW)
    assert found.email == "dana@globex.com" and seen.decision == "kept_old" and seen.suggested_email is None and seen.doubts


async def test_an_address_someone_else_has_isnt_taken(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    await make_prospect(db_session, found.company_id, email="taken@acme.com")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "different_email", "suggested_email": "Taken@acme.com", "email_grade": "A"})
    with pytest.raises(Conflict):
        await email_check.use_suggested(db_session, rep, found.id, NOW)


async def test_a_bad_suggestion_or_an_odd_verdict_reads_as_couldnt_confirm(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "different_email", "suggested_email": "not an address"})
    assert (await state(db_session, rep, found)).state == "unverified"
    rep, found = await setup(db_session, email="sam@globex.com", grade="B")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "who knows"})
    assert (await state(db_session, rep, found)).state == "unverified"


async def test_skipping_someone_who_moved_ends_their_campaign(db_session):
    rep, found = await setup(db_session, grade="A")
    sequence = await sequence_with(db_session, rep, [email_step()])
    enrollment = await enrolled(db_session, rep, sequence, found.id)
    await written(db_session, found.id)
    await check(db_session, FakeStudio(), rep, found, {"verdict": "moved", "note": "Now at Globex"})
    seen = await state(db_session, rep, found)
    assert seen.state == "moved" and seen.note == "Now at Globex" and seen.can_send_anyway and "moved" in seen.doubts[0]
    await email_check.skip_person(db_session, rep, found.id, NOW)
    await db_session.refresh(enrollment)
    assert enrollment.status == "stopped" and enrollment.stop_reason == "moved"
    assert await draft_of(db_session, found.id) is None


async def test_sending_anyway_lets_the_rep_approve_and_lets_a_held_draft_back(db_session):
    rep, found = await setup(db_session, grade="A")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, found.id)
    draft = await written(db_session, found.id)
    found.email_status = "elsewhere"
    draft.status, draft.hold_reason = "held", ELSEWHERE_HOLD
    await db_session.flush()
    assert not rules.can_be_emailed(found)
    await check(db_session, FakeStudio(), rep, found, {"verdict": "moved", "note": "Now at Globex"})
    seen = await email_check.send_anyway(db_session, rep, found.id, NOW)
    await db_session.refresh(found)
    await db_session.refresh(draft)
    assert seen.decision == "send_anyway" and seen.doubts == [] and rules.can_be_emailed(found) and draft.status == "draft" and draft.hold_reason is None
    assert (await actions.approve(db_session, rep, draft.id, NOW)).status == "approved"


async def test_a_bounce_beats_the_lookup_and_nobody_sends_past_it(db_session):
    rep, found = await setup(db_session, email_status="bounced", grade="B")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "verified", "email_grade": "A", "note": "Same address, grade A."})
    seen = await state(db_session, rep, found)
    assert seen.state == "unverified" and seen.doubts == ["It bounced before."] and not seen.can_send_anyway and "bounced before" in seen.note
    assert found.email_status == "bounced" and not rules.can_be_emailed(found)
    with pytest.raises(Unprocessable):
        await email_check.send_anyway(db_session, rep, found.id, NOW)


async def test_the_same_address_isnt_looked_up_again_for_90_days_unless_it_bounces(db_session):
    rep, found = await setup(db_session, grade="A")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "unverified"})
    assert await email_check.start(db_session, rep, found.id, NOW + timedelta(days=89)) is None
    assert (await state(db_session, rep, found, NOW + timedelta(days=91))).can_check
    found.email_status = "bounced"
    await db_session.flush()
    assert (await state(db_session, rep, found, NOW + timedelta(days=1))).can_check
    assert await email_check.start(db_session, rep, found.id, NOW + timedelta(days=1)) is not None


async def test_a_new_address_starts_clean(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "verified", "email_grade": "A"})
    found.email = "dana@another.com"
    await db_session.flush()
    seen = await state(db_session, rep, found)
    assert seen.state == "none" and seen.can_check and seen.doubts


async def test_an_answer_about_an_old_address_is_dropped(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    studio = FakeStudio()
    run = await check(db_session, studio, rep, found)
    found.email = "dana@another.com"
    await db_session.commit()
    studio.finish(str(run.id), {"verdict": "verified", "email_grade": "A"})
    await studio.post_pending(db_session, NOW)
    await db_session.refresh(found)
    assert "email_check" not in (found.enrichment_data or {}) and found.email_status == "valid"


async def test_a_check_that_fails_says_so_and_can_be_tried_again(db_session):
    rep, found = await setup(db_session, grade="A")
    studio = FakeStudio()
    run = await check(db_session, studio, rep, found)
    studio.finish(str(run.id), {}, status="failed", error="MoltSets is down")
    await studio.post_pending(db_session, NOW)
    seen = await state(db_session, rep, found)
    assert seen.state == "failed" and seen.can_check
    assert await email_check.start(db_session, rep, found.id, NOW + timedelta(seconds=30)) is not None


async def test_a_check_that_never_answers_gives_up_and_can_be_tried_again(db_session):
    rep, found = await setup(db_session, grade="A")
    await check(db_session, FakeStudio(), rep, found)
    later = NOW + email_views.GIVE_UP + timedelta(seconds=1)
    assert (await state(db_session, rep, found, later)).state == "failed"
    assert await email_check.start(db_session, rep, found.id, later) is not None


async def test_there_is_no_daily_limit_on_email_checks(db_session):
    """Rakesh, 14 Nov: no caps. A stored limit from before is ignored, not obeyed."""
    rep, found = await setup(db_session, grade="A")
    await _store(db_session, rep, {"outreach": {"email_checks_per_day": 1}})
    await check(db_session, FakeStudio(), rep, found)
    other = await person(db_session, rep, found.company_id, "Sam")
    assert await email_check.start(db_session, rep, other, NOW) is not None
    assert not hasattr(email_views, "checks_left")


async def test_only_their_people_and_nobody_viewing_as_someone_else_can_spend_a_check(db_session):
    rep, found = await setup(db_session, grade="A")
    stranger = await rep_actor(db_session)
    with pytest.raises(Forbidden):
        await email_check.start(db_session, stranger, found.id, NOW)
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=uuid.uuid4())
    with pytest.raises(Forbidden):
        await email_check.start(db_session, viewing, found.id, NOW)


async def test_whoever_sends_their_campaign_can_check_them(db_session):
    rep, found = await setup(db_session, grade="A")
    sender = await rep_actor(db_session, role="admin")
    sequence = await sequence_with(db_session, sender, [email_step()])
    (await enrolled(db_session, sender, sequence, found.id)).sender_id = sender.user_id
    await db_session.flush()
    plain = Actor(user_id=sender.user_id, email=sender.email, name=sender.name, role="ae")
    assert (await email_check.view(db_session, plain, found.id, NOW)).can_check


async def test_a_check_with_nothing_to_look_up_says_why(db_session):
    rep, found = await setup(db_session, grade="A")
    found.email = None
    await db_session.flush()
    with pytest.raises(Unprocessable, match="email address"):
        await email_check.start(db_session, rep, found.id, NOW)


async def test_the_slot_being_off_says_so(db_session):
    rep, found = await setup(db_session, grade="A")
    (await db_session.get(StudioJobSlotRecord, "prospecting.fix")).enabled = False
    await db_session.flush()
    with pytest.raises(Conflict, match="Contact Fixer"):
        await email_check.start(db_session, rep, found.id, NOW)


# On the cards and the campaign


async def test_an_email_card_carries_the_flag_and_a_linkedin_card_doesnt(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, found.id)
    card = await page.card_of(db_session, (await written(db_session, found.id)).id)
    assert card.contact.email_check is not None and "globex.com" in card.contact.email_check.doubts[0] and card.contact.email_check.can_check

    rep, other = await setup(db_session, email="sam@globex.com", grade="B")
    sequence = await sequence_with(db_session, rep, [connect_step()])
    await enrolled(db_session, rep, sequence, other.id)
    assert (await page.card_of(db_session, (await draft_of(db_session, other.id)).id)).contact.email_check is None


async def test_the_review_page_says_what_each_person_needs(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, found.id)
    await written(db_session, found.id)
    built = await page.build(db_session, rep, None, None, utc_now_naive())
    cards = [*built.due_today, *built.overdue, *built.upcoming]
    assert cards and cards[0].contact.email_check.doubts and "checks_left" not in cards[0].contact.email_check.model_dump()


async def test_validate_flagged_emails_takes_the_flagged_people_only(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, found.id)
    clean = await person(db_session, rep, found.company_id, "Clean", email=f"clean.{uuid.uuid4().hex[:4]}@x.acme.com")
    await enrolled(db_session, rep, sequence, clean)
    listed = await email_check.flagged(db_session, rep, sequence, NOW)
    assert listed.total == 1 and listed.people[0].id == found.id and "globex.com" in listed.people[0].reason

    started = await email_check.check_flagged(db_session, rep, sequence, NOW)
    assert (started.started, started.batches) == (1, 1)
    # Started by the tick, within a minute. It isn't offered twice.
    assert (await email_check.flagged(db_session, rep, sequence, NOW)).total == 0
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["contact_id"].astext == str(found.id)))
    assert run.status == "queued" and run.request["mode"] == "verify_email"


async def test_validate_flagged_checks_everyone_in_batches_of_50_and_someone_elses_arent_listed(db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, found.id)
    for n in range(email_check.BATCH + 1):
        await enrolled(db_session, rep, sequence, await person(db_session, rep, found.company_id, f"Sam{n}", email=f"sam{n}@globex.com"))
    await _store(db_session, rep, {"outreach": {"email_checks_per_day": 1}})
    stranger = await rep_actor(db_session)
    assert (await email_check.flagged(db_session, stranger, sequence, NOW)).total == 0
    listed = await email_check.flagged(db_session, rep, sequence, NOW)
    assert listed.total == 52 and len(listed.people) == email_check.LISTED and listed.checking == 0

    started = await email_check.check_flagged(db_session, rep, sequence, NOW)
    assert (started.started, started.batches) == (52, 2)
    queued = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["flagged_sequence"].astext == str(sequence)).order_by(StudioRunRecord.queued_at))).all()
    assert [run.queued_at for run in queued].count(NOW) == 50 and queued[-1].queued_at == NOW + email_check.BATCH_EVERY
    # The second 50 wait their turn: the tick starts only what is due.
    studio = FakeStudio()
    assert await runs._each(db_session, "queued", lambda row: runs._start(db_session, row, studio, NOW), due_by=NOW) == runs._BATCH
    waiting = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.id == queued[-1].id))
    assert waiting.status == "queued"

    going = await email_check.flagged(db_session, rep, sequence, NOW)
    assert (going.total, going.checking, going.checked, going.of) == (0, 52, 0, 52)
    for run in queued[:10]:
        run.status, run.ended_at = "succeeded", NOW
    await db_session.flush()
    going = await email_check.flagged(db_session, rep, sequence, NOW)
    assert (going.checking, going.checked, going.of) == (42, 10, 52)
    for run in queued[10:]:
        run.status, run.ended_at = "no_result", NOW
    await db_session.flush()
    done = await email_check.flagged(db_session, rep, sequence, NOW)
    assert (done.checking, done.checked, done.of) == (0, 0, 0)


async def test_the_button_starts_the_check_straight_away_and_the_result_comes_back_through_the_endpoint(api, db_session, monkeypatch):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    await db_session.commit()
    studio = FakeStudio()
    monkeypatch.setattr(runs, "studio_client", lambda: studio)
    headers = bearer(token_for(rep.user_id, rep.role))
    # An admin presses it (Rakesh, 15 Nov), and the rep sees what it found.
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    assert (await api.post(f"/api/v2/email-check/contacts/{found.id}", headers=headers)).status_code == 403
    started = await api.post(f"/api/v2/email-check/contacts/{found.id}", headers=bearer(token_for(admin, "admin")))
    assert started.status_code == 202 and started.json()["state"] == "checking" and len(studio.agent_calls) == 1
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["contact_id"].astext == str(found.id)).execution_options(populate_existing=True))
    studio.finish(str(run.id), {"verdict": "verified", "email_grade": "A"})
    await studio.post_pending(db_session, utc_now_naive())
    seen = await api.get(f"/api/v2/email-check/contacts/{found.id}", headers=headers)
    assert seen.json()["state"] == "verified" and seen.json()["doubts"] == []


async def test_only_open_campaigns_count_for_who_can_be_checked(db_session):
    rep, found = await setup(db_session, grade="A")
    sender = await rep_actor(db_session, role="admin")
    sequence = await sequence_with(db_session, sender, [email_step()])
    enrollment = await enrolled(db_session, sender, sequence, found.id)
    enrollment.status, enrollment.sender_id = "stopped", sender.user_id
    await db_session.flush()
    plain = Actor(user_id=sender.user_id, email=sender.email, name=sender.name, role="ae")
    with pytest.raises(Forbidden):
        await email_check.view(db_session, plain, found.id, NOW)
    assert (await db_session.scalar(select(EnrollmentRecord.status).where(EnrollmentRecord.id == enrollment.id))) == "stopped"


async def test_an_admin_viewing_as_a_rep_can_validate_that_reps_flagged_emails_in_the_admins_name(db_session):
    """Rakesh, 14 Nov: it changes no campaign. One card's check and its answers stay the rep's."""
    from sqlalchemy import text


    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, found.id)
    admin = await make_user(db_session, role="admin", name="Ann Admin")
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=admin)
    started = await email_check.check_flagged(db_session, viewing, sequence, NOW)
    assert started.started == 1
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["contact_id"].astext == str(found.id)))
    assert run.started_by_id == admin
    logged = (await db_session.execute(text("SELECT summary, impersonated_by FROM access_events WHERE action = 'validate_flagged_emails'"))).one()
    assert logged[0] == f"Started 1 email checks while viewing as {rep.name}" and logged[1] == admin
    with pytest.raises(Forbidden):
        await email_check.send_anyway(db_session, viewing, found.id, NOW)
