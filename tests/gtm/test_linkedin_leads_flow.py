"""LinkedIn sheet webhook, end to end: a row becomes a Marketing Inbound prospect, a resend is a duplicate,
and a row it can't add is kept with the reason until the same person comes through."""
from __future__ import annotations

from sqlalchemy import text

from app.config import settings
from app.services import linkedin_leads
from tests.gtm.factories import make_user

ROW = {"Date": "2026-10-29", "First Name": "Ann", "Last Name": "Lee", "Email": "Ann@Northwind.example", "Company": "Northwind", "AI Summary": "Wants a demo"}


async def test_a_sheet_row_becomes_a_marketing_prospect_once(db_session, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_LEADS_ACTOR_EMAIL", "maithili@beacon.test")
    await make_user(db_session, role="marketing", name="Maithili", email="maithili@beacon.test")
    await db_session.commit()

    first = await linkedin_leads.process_lead(db_session, ROW)
    assert first["status"] == "created", first
    contact = (await db_session.execute(text("SELECT lead_origin, marketing_channel, company_id FROM contacts WHERE id = :id"), {"id": first["contact_id"]})).one()
    assert (contact.lead_origin, contact.marketing_channel) == ("marketing", "linkedin_ads:Big Book Campaign")
    # The AI summary is the prospect's first comment, so it shows on their timeline.
    comment = (await db_session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'comment'"), {"id": first["contact_id"]})).scalar()
    assert "Wants a demo" in comment and "2026-10-29" in comment
    company = (await db_session.execute(text("SELECT name, domain, lead_origin FROM companies WHERE id = :id"), {"id": contact.company_id})).one()
    assert tuple(company) == ("Northwind", "northwind.example", "marketing")

    assert (await linkedin_leads.process_lead(db_session, ROW))["status"] == "duplicate"

    gmail = {**ROW, "Email": "bo@gmail.com", "First Name": "Bo", "Company": "Brand New Co"}
    failed = await linkedin_leads.process_lead(db_session, gmail)
    assert failed["status"] == "failed" and "personal email" in failed["reason"]
    waiting = (await db_session.execute(text("SELECT count(*) FROM unprocessed_leads WHERE resolved_at IS NULL"))).scalar()
    assert waiting == 1


async def test_without_the_automation_user_nothing_is_added(db_session, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_LEADS_ACTOR_EMAIL", "nobody@beacon.test")
    result = await linkedin_leads.process_lead(db_session, ROW)
    assert result == {"status": "failed", "reason": "The automation user is not set up in the CRM"}


def test_no_email_goes_out_unless_recipients_are_set():
    assert settings.LINKEDIN_LEADS_EMAIL_TO == "" and linkedin_leads.recipients() == []
