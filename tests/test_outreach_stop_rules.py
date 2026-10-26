"""A prospect who said no, bounced, unsubscribed or booked a meeting is out of outreach.

DNC prospects kept getting Instantly steps 2-4: a DNC disposition only paused
the campaign, and skipped even that whenever another CRM contact shared it
(bulk-add puts hundreds in one campaign). These pin the single stop rule and
the per-lead removal that replaced the campaign pause.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.api.v1.endpoints import sequences as seq_endpoint
from app.clients.instantly import InstantlyClient
from app.core.exceptions import ValidationError
from app.models.contact import Contact
from app.models.sequence import SequenceStep
from app.models.task import Task
from app.services import disposition_effects
from app.services.disposition_effects import outreach_stop_reason


def _contact(**fields) -> Contact:
    return Contact(id=uuid4(), first_name="Pat", last_name="Prospect", email="pat@acme.com", **fields)


@pytest.mark.parametrize(
    "fields, reason",
    [
        ({"call_disposition": "do_not_contact_dnc"}, "do not contact"),
        ({"account_status": "dnd"}, "do not contact"),
        ({"sequence_status": "unsubscribed"}, "unsubscribed"),
        ({"instantly_status": "unsubscribed"}, "unsubscribed"),
        ({"sequence_status": "bounced"}, "email bounced"),
        ({"instantly_status": "bounced"}, "email bounced"),
        ({"call_disposition": "meeting_confirmed"}, "meeting booked"),
        ({"sequence_status": "meeting_booked"}, "meeting booked"),
        ({"account_status": "in_pipeline"}, "meeting booked"),
        ({"linkedin_status": "meeting_booked"}, "meeting booked"),
        ({"call_disposition": "connected_not_interested"}, "not interested"),
        ({"call_disposition": "contact_poor_fit"}, "not interested"),
        ({"account_status": "not_interested"}, "not interested"),
        ({"instantly_status": "not_interested"}, "not interested"),
        ({"linkedin_status": "meeting_rejected"}, "not interested"),
    ],
)
def test_terminal_outcomes_stop_outreach(fields, reason):
    assert outreach_stop_reason(_contact(**fields)) == reason


def test_dnc_after_a_finished_sequence_still_stops():
    """_should_advance leaves sequence_status on "completed" when a DNC call
    lands later, so the funnel status alone would let the launch through."""
    contact = _contact(sequence_status="completed", call_disposition="do_not_contact_dnc")
    assert outreach_stop_reason(contact) == "do not contact"


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"sequence_status": "completed"},  # a finished sequence is not a "no"
        {"sequence_status": "replied", "instantly_status": "replied"},
        {"account_status": "reach_out_later", "call_disposition": "call_back_later_rescheduled"},
        {"instantly_status": "out_of_office"},
    ],
)
def test_other_outcomes_may_be_contacted(fields):
    assert outreach_stop_reason(_contact(**fields)) is None


# ── Instantly: remove the one lead, never pause the shared campaign ─────────

async def test_remove_lead_deletes_only_exact_campaign_matches(monkeypatch):
    monkeypatch.setattr("app.clients.instantly.settings.INSTANTLY_API_KEY", "test-key")
    client = InstantlyClient()
    monkeypatch.setattr(client, "list_leads", AsyncMock(return_value={"items": [
        {"id": "lead-a", "email": "Pat@Acme.com", "campaign": "camp-1"},
        {"id": "lead-b", "email": "pat@acme.com", "campaign_id": "camp-2"},
        {"id": "lead-c", "email": "pat@acme.com.au", "campaign": "camp-1"},  # fuzzy search hit
        {"id": "lead-d", "email": "pat@acme.com", "list_id": "list-9"},  # list only, not sending
    ]}))
    deleted: list[str] = []
    monkeypatch.setattr(client, "delete_lead", AsyncMock(side_effect=lambda lead_id: deleted.append(lead_id)))
    monkeypatch.setattr(client, "pause_campaign", AsyncMock())

    assert await client.remove_lead_from_campaigns(" pat@acme.com ") == 2
    assert deleted == ["lead-a", "lead-b"]
    client.pause_campaign.assert_not_awaited()


async def test_remove_lead_is_a_noop_without_an_api_key(monkeypatch):
    monkeypatch.setattr("app.clients.instantly.settings.INSTANTLY_API_KEY", "")
    client = InstantlyClient()
    monkeypatch.setattr(client, "list_leads", AsyncMock())
    assert await client.remove_lead_from_campaigns("pat@acme.com") == 0
    client.list_leads.assert_not_awaited()


class _FakeInstantly:
    is_mock = False

    def __init__(self, removed: int = 1):
        self.remove_lead_from_campaigns = AsyncMock(return_value=removed)
        self.blocklist_email = AsyncMock(return_value={"bl_value": "pat@acme.com"})
        self.pause_campaign = AsyncMock()


def _effects_session() -> SimpleNamespace:
    return SimpleNamespace(add=Mock(), execute=AsyncMock(), flush=AsyncMock(), commit=AsyncMock())


@pytest.fixture
def no_side_systems(monkeypatch):
    """Isolate the effects from deal linking, bell alerts and account bumps."""
    monkeypatch.setattr(disposition_effects, "_maybe_suggest_deal_from_disposition", AsyncMock(return_value=False))
    monkeypatch.setattr(disposition_effects, "link_contact_as_meeting_booked", AsyncMock(return_value=False))
    monkeypatch.setattr("app.services.account_status.bump_company_account_status", AsyncMock(return_value=None))
    stop = AsyncMock(return_value=1)
    monkeypatch.setattr("app.services.sequences.stop_contact_enrollments", stop)
    return stop


async def test_dnc_call_removes_and_blocklists_the_lead_and_stops_the_sequence(monkeypatch, no_side_systems):
    fake = _FakeInstantly()
    monkeypatch.setattr("app.clients.instantly.InstantlyClient", lambda: fake)
    contact = _contact(instantly_campaign_id="shared-campaign")
    session = _effects_session()

    changes = await disposition_effects.apply_call_disposition_effects(
        session, contact, disposition="do_not_contact_dnc", refresh_tasks=False
    )

    fake.blocklist_email.assert_awaited_once_with("pat@acme.com")
    fake.remove_lead_from_campaigns.assert_awaited_once_with("pat@acme.com")
    fake.pause_campaign.assert_not_awaited()
    no_side_systems.assert_awaited_once_with(session, contact_id=contact.id, reason="disposition=do_not_contact_dnc")
    assert contact.instantly_status == "removed"
    assert changes["instantly"] == "removed"
    assert changes["sequence_enrollment"] == "stopped"


async def test_not_interested_removes_without_blocklisting(monkeypatch, no_side_systems):
    fake = _FakeInstantly()
    monkeypatch.setattr("app.clients.instantly.InstantlyClient", lambda: fake)
    contact = _contact()
    await disposition_effects.apply_call_disposition_effects(
        _effects_session(), contact, disposition="connected_not_interested", refresh_tasks=False
    )
    fake.remove_lead_from_campaigns.assert_awaited_once()
    fake.blocklist_email.assert_not_awaited()


async def test_lead_never_in_instantly_keeps_its_email_status(monkeypatch, no_side_systems):
    """Stamping "removed" on a prospect Instantly never had would make the
    Prospects page claim an email was sent."""
    fake = _FakeInstantly(removed=0)
    monkeypatch.setattr("app.clients.instantly.InstantlyClient", lambda: fake)
    contact = _contact(instantly_status=None)
    changes = await disposition_effects.apply_call_disposition_effects(
        _effects_session(), contact, disposition="meeting_confirmed", refresh_tasks=False
    )
    assert contact.instantly_status is None
    assert "instantly" not in changes


async def test_instantly_outage_does_not_fail_the_save(monkeypatch, no_side_systems):
    fake = _FakeInstantly()
    fake.remove_lead_from_campaigns.side_effect = RuntimeError("instantly down")
    fake.blocklist_email.side_effect = RuntimeError("instantly down")
    monkeypatch.setattr("app.clients.instantly.InstantlyClient", lambda: fake)
    contact = _contact()
    changes = await disposition_effects.apply_call_disposition_effects(
        _effects_session(), contact, disposition="do_not_contact_dnc", refresh_tasks=False
    )
    assert changes["sequence_enrollment"] == "stopped"


async def test_follow_up_disposition_leaves_outreach_running(monkeypatch, no_side_systems):
    fake = _FakeInstantly()
    monkeypatch.setattr("app.clients.instantly.InstantlyClient", lambda: fake)
    await disposition_effects.apply_call_disposition_effects(
        _effects_session(), _contact(), disposition="interested_follow_up_required", refresh_tasks=False
    )
    fake.remove_lead_from_campaigns.assert_not_awaited()
    no_side_systems.assert_not_awaited()


async def test_linkedin_meeting_stops_outreach(monkeypatch, no_side_systems):
    fake = _FakeInstantly()
    monkeypatch.setattr("app.clients.instantly.InstantlyClient", lambda: fake)
    contact = _contact()
    await disposition_effects.apply_linkedin_status_effects(
        _effects_session(), contact, linkedin_status="meeting_booked", refresh_tasks=False
    )
    fake.remove_lead_from_campaigns.assert_awaited_once()
    fake.blocklist_email.assert_not_awaited()
    no_side_systems.assert_awaited_once()


# ── Sequences "Add to Instantly" step ─────────────────────────────────────

async def test_add_to_instantly_refuses_a_terminal_prospect(monkeypatch):
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", email="pat@acme.com",
                      account_status="dnd")
    step = SequenceStep(id=uuid4(), sequence_id=uuid4(), order=0, type="email", send_via="instantly",
                        instantly_campaign_id="camp-1")
    task = Task(id=uuid4(), entity_type="contact", entity_id=contact.id, title="Step 1/2: Email",
                status="open", source="cadence", enrollment_id=uuid4(), step_id=step.id)
    monkeypatch.setattr(seq_endpoint, "get_actionable_contact", AsyncMock(return_value=contact))
    stop = AsyncMock(return_value=1)
    monkeypatch.setattr(seq_endpoint, "stop_contact_enrollments", stop)
    add_lead = AsyncMock()
    monkeypatch.setattr("app.clients.instantly.InstantlyClient.add_lead", add_lead)

    async def get(model, key):
        return task if model is Task else step

    session = SimpleNamespace(get=get, commit=AsyncMock())
    with pytest.raises(ValidationError, match="do not contact"):
        await seq_endpoint.add_task_contact_to_instantly(task.id, session, SimpleNamespace(id=uuid4()))
    add_lead.assert_not_awaited()
    stop.assert_awaited_once_with(session, contact_id=contact.id, reason="do not contact")
    session.commit.assert_awaited_once()
