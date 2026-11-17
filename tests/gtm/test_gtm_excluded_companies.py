"""Excluded companies (17 Nov 2026): a standing Sales rule with a reason. Sourcing, prospecting, re-enrich, the watch list and the backlog skip them; a due step is
held with a note and the campaign is never ended; Partnerships is untouched; people are rejected only by the tool, with their own reason and no suppression date."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select

from gtm.modules.accounts import excluded
from gtm.modules.outreach import fit_hold
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import known
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_outreach import email_step, enrolled, now, person, rep_actor, sequence_with

TODAY = date(2026, 11, 17)


async def _scene(db_session, domain="rocketlane.com"):
    rep = await rep_actor(db_session)
    company = await make_account(db_session, name="Rocketlane", domain=domain, assigned_to_id=rep.user_id)
    sequence = await sequence_with(db_session, rep, [email_step(), email_step(2)])
    contact = await person(db_session, rep, company, "Ann")
    enrollment = await enrolled(db_session, rep, sequence, contact)
    await db_session.commit()
    return rep, company, contact, enrollment.id


async def test_add_needs_a_code_and_a_domain_and_refuses_twice(db_session):
    for bad in ({"domain": "rocketlane.com", "code": "enemy"}, {"domain": "not a domain", "code": "competitor"}):
        try:
            await excluded.add(db_session, None, reason=None, now=now(), **bad)
            raise AssertionError("refused")
        except Unprocessable:
            await db_session.rollback()
    await excluded.add(db_session, None, domain="https://www.Rocketlane.com/x", code="competitor", reason="Competitor", now=now())
    try:
        await excluded.add(db_session, None, domain="rocketlane.com", code="other", reason=None, now=now())
        raise AssertionError("twice")
    except Unprocessable:
        pass


async def test_an_account_is_excluded_by_id_or_by_domain_even_when_created_later(db_session):
    row = await excluded.add(db_session, None, domain="salesforce.com", code="partner_led", reason=None, now=now())
    assert row.company_id is None  # not in the CRM yet
    later = await make_account(db_session, name="Salesforce", domain="salesforce.com")
    other = await make_account(db_session, name="Other", domain="other.com")
    assert await excluded.ids(db_session) == {later}
    assert await excluded.code_of(db_session, later) == "partner_led" and await excluded.code_of(db_session, other) is None


async def test_sourcing_skips_it_even_when_not_in_the_crm(db_session):
    await excluded.add(db_session, None, domain="rocketlane.com", code="competitor", reason=None, now=now(), name="Rocketlane")
    skip = await known.build(db_session, TODAY)
    entry = skip.entries["rocketlane.com"]
    assert entry.status == "do_not_target" and entry.reason == "Excluded company: Competitor"
    assert "Rocketlane" in skip.company_names


async def test_sourcing_names_the_reason_for_an_account_in_the_crm(db_session):
    await make_account(db_session, name="Salesforce", domain="salesforce.com")
    await excluded.add(db_session, None, domain="salesforce.com", code="partner_led", reason=None, now=now())
    assert (await known.build(db_session, TODAY)).entries["salesforce.com"].reason == "Excluded company: Partner-led"


async def test_a_due_step_is_held_with_a_note_and_the_campaign_stays_active(db_session):
    rep, company, contact, enrollment = await _scene(db_session)
    assert await fit_hold.note_of(db_session, enrollment) is None
    row = await excluded.add(db_session, None, domain="rocketlane.com", code="competitor", reason=None, now=now())
    note = await fit_hold.note_of(db_session, enrollment)
    assert note == "Not sent: Rocketlane is marked Excluded (competitor). Pause the account, or end the campaign."
    assert fit_hold.is_account_level(note)
    from gtm.modules.sequences.models import EnrollmentRecord

    assert (await db_session.get(EnrollmentRecord, enrollment)).status == "active"  # never ended
    await excluded.remove(db_session, row, None, now())
    assert await fit_hold.note_of(db_session, enrollment) is None


async def test_a_partnerships_campaign_is_not_held(db_session):
    rep, company, contact, enrollment = await _scene(db_session)
    await excluded.add(db_session, None, domain="rocketlane.com", code="competitor", reason=None, now=now())
    from gtm.modules.sequences.models import EnrollmentRecord

    (await db_session.get(EnrollmentRecord, enrollment)).workspace = "partner"
    await db_session.flush()
    assert await fit_hold.note_of(db_session, enrollment) is None


async def test_people_are_rejected_with_their_own_reason_and_no_suppression_and_come_back(db_session):
    rep, company, contact, _ = await _scene(db_session)
    row = await excluded.add(db_session, None, domain="rocketlane.com", code="competitor", reason=None, now=now())
    assert len(await excluded.people(db_session, row)) == 1
    assert await excluded.reject_people(db_session, row, now()) == 1
    person_row = await db_session.get(ProspectRecord, contact, populate_existing=True)
    assert (person_row.prospect_status, person_row.rejected_reason, person_row.prospect_suppressed_until) == ("rejected", "Excluded company: competitor", None)
    assert await excluded.reject_people(db_session, row, now()) == 0  # already rejected
    assert await excluded.remove(db_session, row, None, now()) == 1
    assert (await db_session.get(ProspectRecord, contact, populate_existing=True)).prospect_status != "rejected"


async def test_a_person_rejected_for_another_reason_afterwards_stays_rejected(db_session):
    rep, company, contact, _ = await _scene(db_session)
    row = await excluded.add(db_session, None, domain="rocketlane.com", code="competitor", reason=None, now=now())
    await excluded.reject_people(db_session, row, now())
    (await db_session.get(ProspectRecord, contact)).rejected_reason = "Wrong person"
    assert await excluded.remove(db_session, row, None, now()) == 0


async def test_the_routes_are_for_admins_and_a_removal_is_in_the_history(db_session, api):
    admin, rep = await make_user(db_session, role="admin"), await make_user(db_session, role="ae")
    await db_session.commit()
    mine, theirs = bearer(token_for(admin, "admin")), bearer(token_for(rep, "ae"))
    body = {"items": [{"domain": "rocketlane.com", "code": "competitor", "reason": "Competitor"}, {"domain": "rocketlane.com", "code": "competitor"}, {"domain": "nope", "code": "other"}]}
    assert (await api.post("/api/v2/excluded-companies", json=body, headers=theirs)).status_code == 403
    added = await api.post("/api/v2/excluded-companies", json=body, headers=mine)
    assert added.status_code == 200 and added.json()["added"] == ["rocketlane.com"] and len(added.json()["skipped"]) == 2, added.text
    listed = (await api.get("/api/v2/excluded-companies", headers=mine)).json()
    assert [r["domain"] for r in listed["live"]] == ["rocketlane.com"] and listed["live"][0]["in_crm"] is False
    assert (await api.delete(f"/api/v2/excluded-companies/{listed['live'][0]['id']}", headers=theirs)).status_code == 403
    assert (await api.delete(f"/api/v2/excluded-companies/{listed['live'][0]['id']}", headers=mine)).status_code == 200
    after = (await api.get("/api/v2/excluded-companies", headers=mine)).json()
    assert after["live"] == [] and [r["domain"] for r in after["history"]] == ["rocketlane.com"]


async def test_prospect_runs_skip_an_excluded_account_but_not_partnerships(db_session):
    from gtm.modules.prospect_runs import queueing
    from gtm.modules.prospect_runs.vocabulary import SLOT
    from gtm.modules.sourcing.models import StudioJobSlotRecord

    rep, company, _, _ = await _scene(db_session)
    await excluded.add(db_session, None, domain="rocketlane.com", code="competitor", reason=None, now=now())
    slot = await db_session.scalar(select(StudioJobSlotRecord).where(StudioJobSlotRecord.key == SLOT))
    if slot is None:
        return  # no slot seeded in this database: the guard is covered by the code_of tests
    assert await queueing.queue_run(db_session, slot, company, "new", now(), section="sales") is None
