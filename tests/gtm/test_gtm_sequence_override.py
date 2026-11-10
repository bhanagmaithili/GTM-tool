"""Letting someone past a blocker on adding them to a sequence: an AE's or an admin's judgement, checked on the server and on the record."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import fit_hold
from gtm.modules.sequences import enroll as enroll_module, manage, rules, service
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.auth import Actor
from tests.gtm.factories import add_activity, bearer, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for

ALL_DAY = {"window_start": "00:00", "window_end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6]}
EMAIL = {"kind": "email", "wait_amount": 0, "wait_unit": "business_days", "email_mode": "auto", "subject": "Hi {{first_name}}", "body": "Hello {{first_name}}."}
WHY = "Spoke to them, they handed this over."


@pytest.fixture(autouse=True)
def open_sequences(monkeypatch):
    async def open_to_everyone(session, sequence):
        return False

    monkeypatch.setattr(service, "NEW_ARE_REVIEWED", False)
    monkeypatch.setattr(manage, "NEW_ARE_REVIEWED", False)
    monkeypatch.setattr(enroll_module, "closed_to_new_people", open_to_everyone)


async def live(api, headers) -> str:
    created = (await api.post("/api/v2/sequences", json={"name": "Outbound"}, headers=headers)).json()
    await api.put(f"/api/v2/sequences/{created['id']}/draft", json={"steps": [EMAIL]}, headers=headers)
    await api.patch(f"/api/v2/sequences/{created['id']}", json={"settings": ALL_DAY}, headers=headers)
    assert (await api.post(f"/api/v2/sequences/{created['id']}/publish", json={}, headers=headers)).status_code == 200
    return created["id"]


async def admin_headers(db_session) -> dict:
    return bearer(token_for(await make_user(db_session, role="admin"), "admin"))


async def touched_by_a_teammate(db_session, **columns) -> uuid.UUID:
    """Someone on an account, held back by a teammate's recent email."""
    sam = await make_user(db_session, role="sdr", name="Sam Rivera")
    person = await make_prospect(db_session, await make_account(db_session, name="Acme"), **columns)
    await add_activity(db_session, contact_id=person, type="email", created_by_id=sam)
    return person


async def check_one(api, sequence, person, headers, **body) -> dict:
    return (await api.post(f"/api/v2/sequences/{sequence}/enroll/check", json={"prospect_ids": [str(person)], **body}, headers=headers)).json()[0]


async def add(api, sequence, person, headers, why=WHY, **body) -> dict:
    return (await api.post(f"/api/v2/sequences/{sequence}/enroll", json={"prospect_ids": [str(person)], "overrides": [{"prospect_id": str(person), "reason": why}], **body}, headers=headers)).json()


async def test_an_ae_overrides_with_a_reason_and_it_goes_on_the_timeline_and_in_the_access_log(api, db_session):
    ae_id = await make_user(db_session, role="ae", name="Alex Chen")
    ae = bearer(token_for(ae_id, "ae"))
    admin = await admin_headers(db_session)
    sequence = await live(api, admin)
    person = await touched_by_a_teammate(db_session, assigned_to_id=ae_id, first_name="Ada")

    # Nothing is overridden by default.
    held = await check_one(api, sequence, person, ae)
    plain = (await api.post(f"/api/v2/sequences/{sequence}/enroll", json={"prospect_ids": [str(person)]}, headers=ae)).json()
    assert held["ok"] is False and held["blockers"] == ["teammate"] and held["can_override"] is True and held["reason"].startswith("Sam Rivera emailed them on")
    assert plain["enrolled"] == 0 and plain["skipped"][0]["reason"] == held["reason"]

    result = await add(api, sequence, person, ae)
    assert result["enrolled"] == 1 and result["skipped"] == []

    timeline = (await api.get(f"/api/v2/timeline/prospects/{person}", headers=ae)).json()["items"]
    event = next(item for item in timeline if item["kind"] == rules.OVERRIDE)
    assert event["title"] == "Added to a sequence past a blocker" and event["actor"]["name"] == "Alex Chen"
    assert event["body"] == f"Added to “Outbound”. Held back because: {held['reason']} Why: {WHY}"
    changes = (await api.get(f"/api/v2/timeline/prospects/{person}?kind=change", headers=ae)).json()["items"]
    assert [item["kind"] for item in changes] == [rules.OVERRIDE]

    entry = (await api.get(f"/api/v2/access/log?action={rules.OVERRIDE}", headers=admin)).json()["items"][0]
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))
    assert entry["action_label"] == "Overrode a sequence blocker" and entry["actor"]["name"] == "Alex Chen"
    assert entry["target_type"] == "enrollment" and entry["target_id"] == str(enrollment.id)
    assert WHY in entry["summary"] and held["reason"] in entry["summary"] and "Ada" in entry["summary"]
    assert enrollment.enrolled_by == ae_id


async def test_an_override_needs_a_real_reason(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    sequence = await live(api, await admin_headers(db_session))
    person = await touched_by_a_teammate(db_session, assigned_to_id=ae_id)
    for why in ("", "    ", "ok"):
        response = await api.post(f"/api/v2/sequences/{sequence}/enroll", json={"prospect_ids": [str(person)], "overrides": [{"prospect_id": str(person), "reason": why}]}, headers=ae)
        assert response.status_code == 422, why
    assert await db_session.scalar(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == person)) is None


async def test_an_sdr_overrides_for_their_own_prospects_but_not_from_the_aes_slot_and_it_is_checked_on_the_server(api, db_session):
    sdr_id = await make_user(db_session, role="sdr", name="Sasha Dunn")
    sdr = bearer(token_for(sdr_id, "sdr"))
    admin = await admin_headers(db_session)
    sequence = await live(api, admin)
    theirs = await touched_by_a_teammate(db_session, sdr_id=sdr_id)
    in_the_slot = await touched_by_a_teammate(db_session, assigned_to_id=sdr_id)
    # Not their prospect at all: the SDR is only the account's.
    account_sdr = await make_prospect(db_session, await make_account(db_session, name="Theirs", sdr_id=sdr_id), cooldown_until=date.today() + timedelta(days=10))
    held = await check_one(api, sequence, in_the_slot, sdr)
    assert held["blockers"] == ["teammate"] and held["can_override"] is False
    assert (await add(api, sequence, in_the_slot, sdr))["enrolled"] == 0
    for person in (theirs, account_sdr):
        assert (await check_one(api, sequence, person, sdr))["can_override"] is True
        assert (await add(api, sequence, person, sdr))["enrolled"] == 1
    # Logged like the AE's: the reason on the timeline and in the access log, under the SDR's name.
    entries = (await api.get(f"/api/v2/access/log?action={rules.OVERRIDE}", headers=admin)).json()["items"]
    assert len(entries) == 2 and {entry["actor"]["name"] for entry in entries} == {"Sasha Dunn"} and all(WHY in entry["summary"] for entry in entries)
    timeline = (await api.get(f"/api/v2/timeline/prospects/{theirs}", headers=admin)).json()["items"]
    assert any(item["kind"] == rules.OVERRIDE and item["actor"]["name"] == "Sasha Dunn" for item in timeline)
    # And one of them is still a person nobody can override.
    cfo = await make_prospect(db_session, await make_account(db_session, name="Fin", sdr_id=sdr_id), sdr_id=sdr_id, title="CFO")
    stopped = await check_one(api, sequence, cfo, sdr)
    assert stopped["can_override"] is False and stopped["blockers"] == []


async def test_an_ae_not_on_the_record_cant_override_but_an_admin_can(api, db_session):
    other = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    owner = await make_user(db_session, role="ae")
    admin = await admin_headers(db_session)
    sequence = await live(api, admin)
    person = await touched_by_a_teammate(db_session, assigned_to_id=owner)

    outsider = await check_one(api, sequence, person, other)
    assert outsider["reason"].startswith("Only their AE or SDR") and outsider["can_override"] is False
    assert (await add(api, sequence, person, other))["enrolled"] == 0

    assert (await check_one(api, sequence, person, admin))["can_override"] is True
    assert (await add(api, sequence, person, admin))["enrolled"] == 1


async def test_the_account_s_ae_can_override_for_someone_with_no_ae_of_their_own(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    sequence = await live(api, await admin_headers(db_session))
    deal_owner = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Dealing", assigned_to_id=ae_id)
    await make_deal(db_session, account, name="Dealing - Beacon", assigned_to_id=deal_owner)
    person = await make_prospect(db_session, account)
    held = await check_one(api, sequence, person, ae)
    assert held["blockers"] == ["open_deal"] and held["can_override"] is True and held["reason"] == "Their account has an open deal (Dealing - Beacon)."
    assert (await add(api, sequence, person, ae))["enrolled"] == 1


async def test_the_account_s_own_sdr_isnt_held_by_a_teammate_s_early_deal_but_is_by_a_later_one_and_an_outsider_is_held(api, db_session):
    sdr_id = await make_user(db_session, role="sdr")
    sdr = bearer(token_for(sdr_id, "sdr"))
    outsider = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    sequence = await live(api, await admin_headers(db_session))
    deal_owner = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Descartes Co", sdr_id=sdr_id)
    deal = await make_deal(db_session, account, name="vertex", stage="reprospect", assigned_to_id=deal_owner)
    person = await make_prospect(db_session, account, sdr_id=sdr_id)
    await db_session.commit()

    assert (await check_one(api, sequence, person, sdr))["blockers"] == []  # Reprospect, owned by a teammate: the account's SDR isn't held
    assert (await check_one(api, sequence, person, outsider))["reason"].startswith("Only their AE or SDR")  # someone not on the account can't add them at all
    await db_session.execute(text("UPDATE deals SET stage = 'demo_done' WHERE id = :id"), {"id": deal})
    await db_session.commit()
    assert "open_deal" in (await check_one(api, sequence, person, sdr))["blockers"]  # a deal at demo done or later holds the SDR too


async def test_someone_on_an_open_deal_can_be_added_when_adding_everyone(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    sequence = await live(api, await admin_headers(db_session))
    account = await make_account(db_session, name="Dealing", assigned_to_id=ae_id)
    deal = await make_deal(db_session, account, name="Dealing - Beacon", assigned_to_id=ae_id)
    person = await make_prospect(db_session, account, assigned_to_id=ae_id)
    await link_stakeholder(db_session, deal, person)
    held = await check_one(api, sequence, person, ae, everyone=True)
    assert held["blockers"] == ["on_deal"] and held["can_override"] is True
    assert (await add(api, sequence, person, ae, everyone=True))["enrolled"] == 1


async def test_a_late_stage_deal_can_be_overridden(db_session):
    ae_id = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Late", assigned_to_id=ae_id)
    await make_deal(db_session, account, name="Late - Beacon", stage="poc_wip", assigned_to_id=ae_id)
    person = await make_prospect(db_session, account, assigned_to_id=ae_id)
    settings = {"late_stages": ["poc_wip"]}
    held, = await rules.checks(db_session, actor_id=ae_id, is_admin=False, role="ae", prospect_ids=[person], emails=False, settings=settings, reviewed=True)
    let_past, = await rules.checks(db_session, actor_id=ae_id, is_admin=False, role="ae", prospect_ids=[person], emails=False, settings=settings, reviewed=True, overriding=[person])
    assert held.blockers == ["late_deal"] and held.can_override is True and held.ok is False
    assert let_past.ok is True and let_past.overridden == "Their account has a deal in a late stage (Late - Beacon)."


async def test_a_cool_down_and_a_good_reply_can_be_overridden_by_the_ae_or_the_sdr(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    sdr_id = await make_user(db_session, role="sdr")
    ae, sdr = bearer(token_for(ae_id, "ae")), bearer(token_for(sdr_id, "sdr"))
    sequence = await live(api, await admin_headers(db_session))
    account = await make_account(db_session, name="History", assigned_to_id=ae_id, sdr_id=sdr_id)
    cooling = await make_prospect(db_session, account, assigned_to_id=ae_id, sdr_id=sdr_id, cooldown_until=date.today() + timedelta(days=10))
    warm = await make_prospect(db_session, account, assigned_to_id=ae_id, sdr_id=sdr_id, history_outcome="replied_positive", last_touched_at=datetime.utcnow() - timedelta(days=10))
    for who, (person, blocker, words) in zip((sdr, ae), ((cooling, "cooldown", "In cool-down until"), (warm, "replied_well", "They replied well recently")), strict=True):
        held = await check_one(api, sequence, person, ae)
        assert held["blockers"] == [blocker] and held["can_override"] is True and held["reason"].startswith(words)
        assert (await check_one(api, sequence, person, sdr))["can_override"] is True
        assert (await add(api, sequence, person, who))["enrolled"] == 1


async def test_a_cool_down_cant_stand_in_front_of_what_nobody_can_override(api, db_session):
    """It used to be checked first, so an override of it would have reached past do not contact."""
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    sequence = await live(api, await admin_headers(db_session))
    account = await make_account(db_session, name="Ours", assigned_to_id=ae_id)
    in_cool_down = {"assigned_to_id": ae_id, "cooldown_until": date.today() + timedelta(days=10)}
    people = {
        "Marked do not contact.": await make_prospect(db_session, account, do_not_contact=True, **in_cool_down),
        "Opted out of email.": await make_prospect(db_session, account, sequence_status="unsubscribed", **in_cool_down),
        "They've already replied.": await make_prospect(db_session, account, sequence_status="replied", **in_cool_down),
        "No email address, and this sequence sends email.": await make_prospect(db_session, account, email=None, **in_cool_down),
    }
    for reason, person in people.items():
        held = await check_one(api, sequence, person, ae)
        assert held["reason"] == reason and held["blockers"] == [] and held["can_override"] is False, reason
        assert (await add(api, sequence, person, ae))["enrolled"] == 0, reason


async def test_an_override_covers_every_blocker_and_records_them_all(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    admin = await admin_headers(db_session)
    sequence = await live(api, admin)
    account = await make_account(db_session, name="Parked", assigned_to_id=ae_id, account_status="not_a_fit")
    person = await make_prospect(db_session, account, assigned_to_id=ae_id, cooldown_until=date.today() + timedelta(days=10))
    held = await check_one(api, sequence, person, ae)
    assert held["blockers"] == ["cooldown", "set_aside"] and held["reason"].startswith("In cool-down") and held["also"] == ["Their account is set aside."]

    assert (await add(api, sequence, person, ae))["enrolled"] == 1
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))
    # The first blocker alone wouldn't have kept them in: the set-aside account would have ended it at the first step.
    assert await rules.stop_now(db_session, enrollment, {}) is None
    assert await rules.let_past(db_session, [enrollment.id], rules.COOLDOWN) == {enrollment.id}
    entry = (await api.get(f"/api/v2/access/log?action={rules.OVERRIDE}", headers=admin)).json()["items"][0]
    assert "In cool-down" in entry["summary"] and "Their account is set aside." in entry["summary"]


async def test_what_is_their_own_wish_or_cant_work_can_never_be_overridden(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    admin = await admin_headers(db_session)
    sequence = await live(api, admin)
    other = await live(api, admin)
    account = await make_account(db_session, name="Ours", assigned_to_id=ae_id)
    busy = await make_prospect(db_session, account, assigned_to_id=ae_id)
    assert (await api.post(f"/api/v2/sequences/{other}/enroll", json={"prospect_ids": [str(busy)]}, headers=ae)).json()["enrolled"] == 1
    no_contact_account = await make_account(db_session, name="Stay away", assigned_to_id=ae_id, account_status="dnd")
    people = {
        "Marked do not contact.": await make_prospect(db_session, account, assigned_to_id=ae_id, do_not_contact=True),
        "Opted out of email.": await make_prospect(db_session, account, assigned_to_id=ae_id, sequence_status="unsubscribed"),
        "Their email bounced.": await make_prospect(db_session, account, assigned_to_id=ae_id, instantly_status="bounced"),
        "Marked not interested.": await make_prospect(db_session, account, assigned_to_id=ae_id, sequence_status="not_interested"),
        "No email address, and this sequence sends email.": await make_prospect(db_session, account, assigned_to_id=ae_id, email=None),
        "Already in your campaign “Outbound”.": busy,
        "Their account is marked do not contact.": await make_prospect(db_session, no_contact_account, assigned_to_id=ae_id),
    }
    for reason, person in people.items():
        for headers in (ae, admin):
            held = await check_one(api, sequence, person, headers)
            result = await add(api, sequence, person, headers)
            # An admin sends as the prospect's owner, so for them it names whose campaign it is.
            same = held["reason"] == reason or (reason.startswith("Already in your campaign") and headers is admin and held["reason"].endswith("'s campaign “Outbound”."))
            assert same and held["blockers"] == [] and held["can_override"] is False, reason
            assert result["enrolled"] == 0 and result["skipped"][0]["reason"] == held["reason"], reason


async def test_a_set_aside_account_stays_overridden_at_each_step_but_only_for_who_was_let_past_it(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    sequence = await live(api, await admin_headers(db_session))
    account = await make_account(db_session, name="Parked", assigned_to_id=ae_id, account_status="not_a_fit")
    person = await make_prospect(db_session, account, assigned_to_id=ae_id)
    held = await check_one(api, sequence, person, ae)
    assert held["blockers"] == ["set_aside"] and held["can_override"] is True
    assert (await add(api, sequence, person, ae))["enrolled"] == 1
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))
    assert await rules.stop_now(db_session, enrollment, {}) is None

    # Marked do not contact afterwards: that still ends it, whatever was overridden.
    await db_session.execute(text("UPDATE companies SET account_status = 'dnd' WHERE id = :id"), {"id": account})
    await db_session.commit()
    db_session.expire_all()
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))
    assert await rules.stop_now(db_session, enrollment, {}) == "account_disabled"


async def test_an_override_for_something_else_doesnt_survive_the_account_being_set_aside_later(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    ae = bearer(token_for(ae_id, "ae"))
    sequence = await live(api, await admin_headers(db_session))
    person = await touched_by_a_teammate(db_session, assigned_to_id=ae_id)
    assert (await add(api, sequence, person, ae))["enrolled"] == 1
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))
    assert await rules.let_past(db_session, [enrollment.id], rules.COOLDOWN) == set()
    await db_session.execute(text("UPDATE companies SET account_status = 'not_a_fit' WHERE id = (SELECT company_id FROM contacts WHERE id = :id)"), {"id": person})
    await db_session.commit()
    db_session.expire_all()
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))
    # Not a fit doesn't end the campaign (Rakesh, 4 Nov), but its steps are held: the cool-down override doesn't let them through.
    assert await rules.stop_now(db_session, enrollment, {}) is None
    assert (await fit_hold.note_of(db_session, enrollment.id) or "").endswith(fit_hold.NOTE_END)


async def test_viewing_as_someone_offers_no_override(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    admin_id = await make_user(db_session, role="admin")
    sequence = await live(api, bearer(token_for(admin_id, "admin")))
    person = await touched_by_a_teammate(db_session, assigned_to_id=ae_id)
    actor = Actor(user_id=ae_id, email="a@example.test", name="Alex", role="ae", impersonated_by=admin_id)
    found, = await enroll_module.check(db_session, actor, uuid.UUID(sequence), [person])
    assert found.blockers == ["teammate"] and found.can_override is False


async def test_only_real_outreach_by_someone_else_blocks_and_the_reason_says_what_they_did(api, db_session):
    """5 Nov 2026: LabVantage's AE logged 56 "No Answer" calls in half an hour, and each blocked its prospect."""
    sdr_id = await make_user(db_session, role="sdr")
    sdr = bearer(token_for(sdr_id, "sdr"))
    sequence = await live(api, await admin_headers(db_session))
    pravalika = await make_user(db_session, role="ae", name="Pravalika Jamalpur")
    sam = await make_user(db_session, role="sdr", name="Sam Rivera")
    # The SDR is on the prospects, not the account: the account's own AE and SDR aren't held back by a teammate at all (test_gtm_stop_override).
    account = await make_account(db_session, name="LabVantage", assigned_to_id=pravalika)
    attempts = {
        "no answer": dict(type="call", source="manual", call_outcome="attempted", content="No Answer/Busy Signal", metadata={"event_type": "manual_call_logged"}),
        "wrong number": dict(type="call", source="manual", call_outcome="attempted", content="Invalid Number/Wrong Number"),
        "missed": dict(type="call", source="aircall", call_outcome="missed", call_duration=0),
        "an import": dict(type="email", external_source="instantly_history", created_by_id=sam),
        "an open": dict(type="email", metadata={"event_type": "email_opened"}, created_by_id=sam),
        "a draft logged unsent": dict(type="email", metadata={"event_type": "manual_email_logged", "email_status": "draft"}, created_by_id=sam),
    }
    for what, fields in attempts.items():
        person = await make_prospect(db_session, account, sdr_id=sdr_id)
        await add_activity(db_session, contact_id=person, **{"created_by_id": sam, **fields})
        assert (await check_one(api, sequence, person, sdr))["ok"] is True, what
    reached = {
        "emailed them": dict(type="email", created_by_id=sam),
        "spoke to them": dict(type="call", source="aircall", call_outcome="connected", created_by_id=sam),
        "spoke to them ": dict(type="call", source="manual", call_outcome="attempted", content="Connected - Not Interested: wasn't ready", created_by_id=sam),
        "left them a voicemail": dict(type="call", source="aircall", call_outcome="voicemail", created_by_id=sam),
        "messaged them on LinkedIn": dict(type="linkedin", created_by_id=sam),
        "had a reply from them": dict(type="email", metadata={"event_type": "reply_received"}, created_by_id=sam),
    }
    for verb, fields in reached.items():
        person = await make_prospect(db_session, account, sdr_id=sdr_id)
        await add_activity(db_session, contact_id=person, **fields)
        held = await check_one(api, sequence, person, sdr)
        assert held["ok"] is False and held["reason"].startswith(f"Sam Rivera {verb.strip()} on "), verb


async def test_the_prospects_own_ae_and_sdr_working_it_are_not_a_teammate_cutting_across(api, db_session):
    ae_id = await make_user(db_session, role="ae", name="Alex Chen")
    sdr_id = await make_user(db_session, role="sdr", name="Sasha Dunn")
    admin = await admin_headers(db_session)
    sequence = await live(api, admin)
    account = await make_account(db_session, name="Owned")
    person = await make_prospect(db_session, account, assigned_to_id=ae_id, sdr_id=sdr_id)
    await add_activity(db_session, contact_id=person, type="email", created_by_id=ae_id)
    # The SDR adding them isn't blocked by their own AE's email; a stranger's email still blocks.
    assert (await check_one(api, sequence, person, bearer(token_for(sdr_id, "sdr"))))["ok"] is True
    stranger = await make_user(db_session, role="sdr", name="Sam Rivera")
    await add_activity(db_session, contact_id=person, type="email", created_by_id=stranger)
    assert (await check_one(api, sequence, person, bearer(token_for(sdr_id, "sdr"))))["reason"].startswith("Sam Rivera emailed them on")
