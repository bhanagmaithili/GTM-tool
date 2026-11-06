"""An AE and an SDR can each have the same prospect in their own campaign (Rakesh, 6 Nov 2026): only the sender's own campaign with them blocks, and a reply or a do not contact stops both."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.outreach import campaign
from gtm.modules.sequences import enroll as enroll_module, inbound, rules
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, now, person, rep_actor, sequence_with
from gtm.modules.outreach import settings as outreach_settings


async def _pair(session):
    ae, sdr = await rep_actor(session, "ae"), await rep_actor(session, "sdr")
    sequence = await sequence_with(session, ae, [email_step()], name="Outbound")
    company = await company_for(session, ae)
    one = await person(session, ae, company, "Dana", sdr_id=sdr.user_id)
    return ae, sdr, sequence, one


async def _check(session, actor, sequence, one, **body):
    [found] = await enroll_module.check(session, actor, sequence, [one], **body)
    return found


async def _enroll(session, actor, sequence, one):
    return await enroll_module.enroll(session, actor, sequence, EnrollIn(prospect_ids=[one]))


async def _open(session, one):
    return list((await session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == one, EnrollmentRecord.status.in_(("active", "paused", "queued"))).execution_options(populate_existing=True))).all())


async def test_the_same_rep_cant_add_someone_already_in_their_own_campaign(db_session):
    ae, _, sequence, one = await _pair(db_session)
    assert (await _enroll(db_session, ae, sequence, one)).enrolled == 1
    found = await _check(db_session, ae, sequence, one)
    assert (found.ok, found.reason) == (False, "Already in your campaign “Outbound”.")
    assert (await _enroll(db_session, ae, sequence, one)).enrolled == 0 and len(await _open(db_session, one)) == 1


async def test_a_different_rep_can_add_them_to_their_own_campaign_too(db_session):
    ae, sdr, sequence, one = await _pair(db_session)
    await _enroll(db_session, ae, sequence, one)
    assert (await _check(db_session, sdr, sequence, one)).ok is True
    assert (await _enroll(db_session, sdr, sequence, one)).enrolled == 1
    assert {row.sender_id for row in await _open(db_session, one)} == {ae.user_id, sdr.user_id}
    # And each is still held by their own.
    assert (await _check(db_session, sdr, sequence, one)).reason == "Already in your campaign “Outbound”."
    assert (await _check(db_session, ae, sequence, one)).reason == "Already in your campaign “Outbound”."
    assert (await _enroll(db_session, sdr, sequence, one)).enrolled == 0


async def test_an_admin_sending_as_someone_is_told_whose_campaign_holds_them(db_session):
    ae, sdr, sequence, one = await _pair(db_session)
    await _enroll(db_session, sdr, sequence, one)
    admin = await admin_actor(db_session)
    # From the admin's own mailbox, the SDR's campaign isn't in the way; sent as the prospect's SDR, it is, and it says whose.
    assert (await _check(db_session, admin, sequence, one, send_as="me")).ok is True
    as_sdr = await _check(db_session, admin, sequence, one, send_as="owner")
    assert as_sdr.ok is False and as_sdr.reason == "Already in Ada Rep's campaign “Outbound”."


async def test_a_reply_stops_both_campaigns(db_session):
    ae, sdr, sequence, one = await _pair(db_session)
    await _enroll(db_session, ae, sequence, one)
    await _enroll(db_session, sdr, sequence, one)
    assert await inbound.on_reply(db_session, one) == 2
    await db_session.flush()
    rows = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == one).execution_options(populate_existing=True))).all()
    assert {(row.status, row.stop_reason) for row in rows} == {("stopped", "replied")} and len(rows) == 2


async def test_do_not_contact_stops_both_campaigns(db_session):
    ae, sdr, sequence, one = await _pair(db_session)
    await _enroll(db_session, ae, sequence, one)
    await _enroll(db_session, sdr, sequence, one)
    (await db_session.get(ProspectRecord, one)).do_not_contact = True
    await db_session.flush()
    for row in await _open(db_session, one):
        assert await rules.stop_now(db_session, row, {}) == "do_not_contact"


async def test_a_start_card_isnt_finished_by_someone_elses_campaign(db_session):
    ae, sdr, sequence, one = await _pair(db_session)
    await outreach_settings.default_sequence(db_session, await admin_actor(db_session))
    row = SourcingAccountRecord(section="sales", motion="M1", domain="dana.example", company_name="Dana Co", status="assigned", company_id=(await db_session.get(ProspectRecord, one)).company_id, assigned_ae_id=sdr.user_id, research={}, research_history=[], routing_notes=[], review_loop_state="none")
    db_session.add(row)
    await db_session.flush()
    await campaign.on_assigned(db_session, row, now())
    await _enroll(db_session, ae, sequence, one)
    # The AE's campaign with her doesn't start the SDR's: the SDR's card still shows her, startable, and stays open.
    shown, _ = await campaign.starts_for(db_session, sdr, sdr.user_id)
    assert [{contact.id: contact.ok for contact in card.contacts} for card in shown] == [{one: True}]
    assert await campaign.close_done(db_session, now()) == 0
    await _enroll(db_session, sdr, sequence, one)
    assert await campaign.close_done(db_session, now()) == 1


async def test_the_unique_index_is_one_open_enrollment_per_prospect_and_sender(db_session):
    from sqlalchemy import text

    index = (await db_session.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_enrollments_one_open_per_contact_sender'"))).scalar()
    assert index and "contact_id" in index and "COALESCE(sender_id" in index
    assert (await db_session.execute(text("SELECT 1 FROM pg_indexes WHERE indexname = 'ix_enrollments_one_active_per_contact'"))).first() is None
