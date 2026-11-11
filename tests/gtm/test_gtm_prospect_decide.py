"""Answering "Waiting for review" on the person, and why someone has no email."""
from __future__ import annotations

import uuid
from datetime import datetime

from gtm.modules.prospect_runs import results
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _waiting(session, **columns):
    account = await make_account(session, name="Initech", domain="initech.example")
    return await make_prospect(session, account, email="ana@initech.example", prospect_status="pending_review", **columns)


async def _waiting_at(session, **account):
    company = await make_account(session, name="Initech", domain="initech.example", **account)
    return await make_prospect(session, company, email="ana@initech.example", prospect_status="pending_review")


async def test_the_accounts_sdr_decides_when_theres_no_ae_and_someone_elses_cant(db_session, api):
    """Spec 51.4: the account's AE decides, its SDR when there's no AE."""
    sdr = await make_user(db_session, role="sdr")
    other = await make_user(db_session, role="sdr")
    prospect = await _waiting_at(db_session, sdr_id=sdr)
    await db_session.commit()
    refused = await api.post(f"/api/v2/prospects/{prospect}/review", json={"decision": "approve"}, headers=bearer(token_for(other, "sdr")))
    assert refused.status_code == 403
    done = await api.post(f"/api/v2/prospects/{prospect}/review", json={"decision": "approve"}, headers=bearer(token_for(sdr, "sdr")))
    assert done.status_code == 200
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, prospect)).prospect_status == "ready"


async def test_the_accounts_ae_reviews_and_rejecting_keeps_them_out(db_session, api):
    ae = await make_user(db_session, role="ae")
    prospect = await _waiting_at(db_session, assigned_to_id=ae)
    await db_session.commit()
    done = await api.post(f"/api/v2/prospects/{prospect}/review", json={"decision": "reject"}, headers=bearer(token_for(ae, "ae")))
    assert done.status_code == 200
    db_session.expire_all()
    contact = await db_session.get(ProspectRecord, prospect)
    assert contact.prospect_status == "rejected" and contact.prospect_suppressed_until is not None


async def test_someone_who_said_no_to_contact_stays_out(db_session, api):
    admin = await make_user(db_session, role="admin")
    prospect = await _waiting(db_session, do_not_contact=True)
    await db_session.commit()
    assert (await api.post(f"/api/v2/prospects/{prospect}/review", json={"decision": "approve"}, headers=bearer(token_for(admin, "admin")))).status_code == 409


async def test_finding_an_email_needs_no_email_and_a_working_slot(db_session, api):
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Globex", domain="globex.example")
    has_one = await make_prospect(db_session, account, email="sam@globex.example")
    has_none = await make_prospect(db_session, account, email=None)
    await db_session.commit()
    headers = bearer(token_for(ae, "ae"))
    assert (await api.post(f"/api/v2/prospects/{has_one}/find-email", headers=headers)).status_code == 409
    assert (await api.post(f"/api/v2/prospects/{has_none}/find-email", headers=headers)).status_code == 409  # no Contact Fixer slot is set up here
    assert (await api.post(f"/api/v2/prospects/{uuid.uuid4()}/find-email", headers=headers)).status_code == 404


async def test_why_there_is_no_email_is_kept_and_a_found_one_replaces_it(db_session):
    account = await make_account(db_session, name="Hooli", domain="hooli.example")
    prospect = await make_prospect(db_session, account, email=None)
    contact = await db_session.get(ProspectRecord, prospect)
    fields = results._Fields(contact, uuid.uuid4(), datetime(2026, 11, 1))
    await results._write_person(db_session, fields, {"email_status": "not_found"})
    assert contact.email_status == "not_found"
    await results._write_person(db_session, fields, {"email_status": "something_new"})
    assert contact.email_status == "not_found"
    await results._write_person(db_session, fields, {"email": "ana@hooli.example", "email_grade": "A"})
    assert contact.email == "ana@hooli.example" and contact.email_status == "valid"


async def test_every_reason_for_no_email_fits_the_12_character_column_and_is_still_read_back(db_session):
    account = await make_account(db_session, name="Seyfor", domain="seyfor.example")
    prospect = await make_prospect(db_session, account, email=None)
    contact = await db_session.get(ProspectRecord, prospect)
    fields = results._Fields(contact, uuid.uuid4(), datetime(2026, 11, 1))
    for reason in sorted(results.NO_EMAIL_REASONS):
        await results._write_person(db_session, fields, {"email_status": reason})
        await db_session.flush()  # the INSERT/UPDATE that failed with value too long for varchar(12)
        assert len(contact.email_status) <= 12 and contact.email_status == results.STORED_AS.get(reason, reason)
