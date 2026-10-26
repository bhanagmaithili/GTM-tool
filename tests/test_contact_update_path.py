"""Both prospect PUT endpoints share one write path (B13) that merges
enrichment_data per key (D6).

PUT /account-sourcing/contacts/{id} — what the status pill uses — had its own
update loop that skipped meeting-booked deal linking, disposition history,
the SDR handoff reset, persona reclassification and timestamp normalisation.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

import app.services.contact_disposition_history as disposition_history
import app.services.disposition_effects as disposition_effects
from app.api.v1.endpoints import account_sourcing, contacts
from app.models.contact import Contact, ContactUpdate
from app.services import contact_update


def _contact(**overrides) -> Contact:
    base = dict(
        id=uuid4(), first_name="Jane", last_name="Doe", title="Engineer", persona="practitioner",
        company_id=None, sdr_id=None, timezone="America/New_York", account_status="in_progress",
        call_disposition=None, enrichment_data=None,
        created_at=datetime(2026, 1, 1), updated_at=datetime(2026, 1, 1),
    )
    base.update(overrides)
    return Contact(**base)


@pytest.fixture
def effects(monkeypatch):
    stubs = SimpleNamespace(
        call=AsyncMock(), linkedin=AsyncMock(), meeting=AsyncMock(), history=AsyncMock(),
    )
    monkeypatch.setattr(disposition_effects, "apply_call_disposition_effects", stubs.call)
    monkeypatch.setattr(disposition_effects, "apply_linkedin_status_effects", stubs.linkedin)
    monkeypatch.setattr(disposition_effects, "link_contact_as_meeting_booked", stubs.meeting)
    monkeypatch.setattr(disposition_history, "record_disposition_change", stubs.history)
    monkeypatch.setattr(contact_update, "_contact_company", AsyncMock(return_value=None))
    return stubs


def _session():
    session = MagicMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    session.get = AsyncMock(return_value=None)
    return session


async def _sourcing_put(monkeypatch, contact, payload):
    monkeypatch.setattr(account_sourcing, "get_actionable_contact", AsyncMock(return_value=contact))
    monkeypatch.setattr(account_sourcing, "to_contact_read", AsyncMock(return_value=contact))
    session = _session()
    await account_sourcing.update_company_contact(contact.id, payload, SimpleNamespace(id=uuid4()), session)
    return session


async def test_status_pill_meeting_booked_links_the_deal(monkeypatch, effects):
    contact = _contact()
    await _sourcing_put(monkeypatch, contact, ContactUpdate(account_status="meeting_booked"))
    effects.meeting.assert_awaited_once()
    assert contact.account_status == "meeting_booked"


async def test_sourcing_put_records_disposition_history(monkeypatch, effects):
    contact = _contact(call_disposition="no_answer")
    await _sourcing_put(monkeypatch, contact, ContactUpdate(call_disposition="connected"))
    effects.call.assert_awaited_once()
    effects.history.assert_awaited_once()
    kwargs = effects.history.call_args.kwargs
    assert (kwargs["from_disposition"], kwargs["to_disposition"]) == ("no_answer", "connected")


async def test_sourcing_put_sdr_change_is_a_handoff(monkeypatch, effects):
    contact = _contact(sdr_id=uuid4(), call_disposition="connected", email_open_count=4)
    new_sdr = uuid4()
    await _sourcing_put(monkeypatch, contact, ContactUpdate(sdr_id=new_sdr))
    assert contact.sdr_id == new_sdr
    assert contact.call_disposition is None
    assert contact.email_open_count == 0
    assert contact.sdr_assigned_at is not None


async def test_same_sdr_restated_is_not_a_handoff(monkeypatch, effects):
    sdr = uuid4()
    contact = _contact(sdr_id=sdr, call_disposition="connected")
    await _sourcing_put(monkeypatch, contact, ContactUpdate(sdr_id=sdr))
    assert contact.call_disposition == "connected"


async def test_sourcing_put_reclassifies_persona_and_normalises_timestamps(monkeypatch, effects):
    contact = _contact(title="Engineer", persona="practitioner")
    aware = datetime(2026, 10, 20, 9, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    await _sourcing_put(monkeypatch, contact, ContactUpdate(title="Chief Executive Officer", next_followup_at=aware))
    assert contact.persona != "practitioner"
    assert contact.next_followup_at == datetime(2026, 10, 20, 4, 0)
    assert contact.next_followup_at.tzinfo is None


async def test_enrichment_data_is_merged_per_key(monkeypatch, effects):
    contact = _contact(enrichment_data={"sequence_plan": {"steps": [1, 2]}, "raw_row": {"a": "b"}})
    await _sourcing_put(
        monkeypatch, contact,
        ContactUpdate(enrichment_data={"manual_email": {"status": "sent"}, "raw_row": None}),
    )
    assert contact.enrichment_data == {"sequence_plan": {"steps": [1, 2]}, "manual_email": {"status": "sent"}}


async def test_prospects_put_uses_the_same_path(monkeypatch, effects):
    contact = _contact()
    shared = AsyncMock(return_value=contact)
    monkeypatch.setattr(contacts, "apply_contact_update", shared)
    monkeypatch.setattr(contacts, "get_visible_contact", AsyncMock(return_value=contact))
    monkeypatch.setattr(contacts, "authorize_contact_edit", AsyncMock())
    monkeypatch.setattr(contacts, "to_contact_read", AsyncMock(return_value=contact))

    await contacts.update_contact(contact.id, ContactUpdate(title="CTO"), _session(), SimpleNamespace(id=uuid4()))

    shared.assert_awaited_once()
    assert shared.call_args.args[3] == {"title": "CTO"}
