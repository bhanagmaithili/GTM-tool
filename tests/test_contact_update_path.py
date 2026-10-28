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
    # A hand-off moves the prospect's sequence (gtm.modules.sequences, tested there); a side effect here.
    monkeypatch.setattr("app.services.sequences.follow_owner_change", AsyncMock(return_value=0))
    return stubs


def _session():
    session = MagicMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    session.get = AsyncMock(return_value=None)
    # Owner changes move open sequence-step tasks with a bulk UPDATE.
    session.execute = AsyncMock(return_value=MagicMock(rowcount=0))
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


async def test_owner_change_moves_the_outgoing_owners_sequence_steps(monkeypatch, effects):
    import app.services.sequences as sequences

    follow = AsyncMock(return_value=1)
    monkeypatch.setattr(sequences, "follow_owner_change", follow)
    old_sdr, new_sdr, ae = uuid4(), uuid4(), uuid4()
    contact = _contact(sdr_id=old_sdr, assigned_to_id=ae)

    await _sourcing_put(monkeypatch, contact, ContactUpdate(sdr_id=new_sdr))

    moves = {(c.kwargs["previous_owner_id"], c.kwargs["new_owner_id"]) for c in follow.await_args_list}
    assert (old_sdr, new_sdr) in moves
    # The AE slot did not change; the call is a no-op inside follow_owner_change.
    assert (ae, ae) in moves


async def test_sequence_step_completes_before_the_disposition_effects_run(monkeypatch, effects):
    import app.services.sequences as sequences

    order: list[str] = []
    complete = AsyncMock(side_effect=lambda *a, **k: order.append("complete_step"))
    effects.call.side_effect = lambda *a, **k: order.append("disposition_effects")
    monkeypatch.setattr(sequences, "complete_cadence_step", complete)
    contact = _contact(call_disposition=None)
    task_id = uuid4()

    payload = ContactUpdate(call_disposition="do_not_contact_dnc")
    payload.cadence_task_id = task_id
    await _sourcing_put(monkeypatch, contact, payload)

    # A DNC logged from a step completes that step, then ends the enrollment —
    # running the effects first used to leave the step "dismissed".
    assert order == ["complete_step", "disposition_effects"]
    # The task must belong to the prospect being saved.
    assert complete.await_args.kwargs == {"task_id": task_id, "contact_id": contact.id}
