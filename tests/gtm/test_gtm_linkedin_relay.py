"""LinkedIn lead form rows relayed into the lead inbox: off by default, one lead per sheet row with its campaign, and the sheet's own answer never changes."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select, text

from app.config import settings
from gtm.modules.intake import automation, linkedin_relay, service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_finance_role import full  # noqa: F401

ROW = {"Date": "2026-10-29", "First Name": "Ann", "Last Name": "Lee", "Email": "Ann@Northwind.example", "Company": "Northwind", "AI Summary": "Wants a demo"}
SECRET = "sheet-secret"


@pytest.fixture
async def sheet(db_session, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_LEADS_ACTOR_EMAIL", "maithili@beacon.test")
    monkeypatch.setattr(settings, "LINKEDIN_LEADS_SECRET", SECRET)
    await make_user(db_session, role="marketing", name="Maithili", email="maithili@beacon.test")
    await db_session.commit()
    return {"x-beacon-webhook-secret": SECRET}


async def _leads(db_session):
    return (await db_session.scalars(select(Lead).where(Lead.form == linkedin_relay.FORM))).all()


async def _switch(db_session, on=True):
    (await automation.load(db_session)).linkedin_relay_on = on
    await db_session.commit()


async def test_the_switch_ships_off_and_off_changes_nothing(full, db_session, sheet):  # noqa: F811
    assert (await automation.load(db_session)).linkedin_relay_on is False
    answer = await full.post("/api/v1/linkedin-leads", json=ROW, headers=sheet)
    assert answer.status_code == 200 and answer.json()["status"] == "created"
    assert await _leads(db_session) == []


async def test_a_row_becomes_one_lead_with_its_campaign_and_a_resend_adds_none(full, db_session, sheet):  # noqa: F811
    await _switch(db_session)
    first = await full.post("/api/v1/linkedin-leads", json=ROW, headers=sheet)
    assert first.json()["status"] == "created"
    (lead,) = await _leads(db_session)
    assert (lead.email, lead.status, lead.company_name, lead.message, lead.raw["lead_type"]) == ("ann@northwind.example", "pending", "Northwind", "Wants a demo", "content_download")
    assert lead.attribution["campaign"] == "Big Book Campaign" and lead.attribution["utm_source"] == "linkedin"
    again = await full.post("/api/v1/linkedin-leads", json=ROW, headers=sheet)
    assert again.json()["status"] == "duplicate" and len(await _leads(db_session)) == 1  # one lead per sheet row
    assert (await db_session.scalar(text("SELECT count(*) FROM contacts WHERE lower(email) = 'ann@northwind.example'"))) == 1


async def test_a_duplicate_contact_still_makes_a_lead_for_a_new_row(full, db_session, sheet):  # noqa: F811
    await full.post("/api/v1/linkedin-leads", json=ROW, headers=sheet)  # the contact exists; the relay was off
    await _switch(db_session)
    second = await full.post("/api/v1/linkedin-leads", json={**ROW, "Date": "2026-11-02"}, headers=sheet)
    assert second.json()["status"] == "duplicate"
    assert len(await _leads(db_session)) == 1
    assert linkedin_relay.row_id(ROW) != linkedin_relay.row_id({**ROW, "Date": "2026-11-02"})
    assert linkedin_relay.row_id({**ROW, "Row ID": "42"}) == "42"


async def test_a_relay_failure_never_changes_the_sheets_answer(full, db_session, sheet, monkeypatch):  # noqa: F811
    await _switch(db_session)

    async def boom(*args, **kwargs):
        raise RuntimeError("intake is down")

    monkeypatch.setattr(service, "receive", boom)
    answer = await full.post("/api/v1/linkedin-leads", json=ROW, headers=sheet)
    assert answer.status_code == 200 and answer.json()["status"] == "created"
    assert (await db_session.scalar(select(func.count()).select_from(Lead))) == 0
    assert (await db_session.scalar(text("SELECT count(*) FROM contacts WHERE lower(email) = 'ann@northwind.example'"))) == 1
