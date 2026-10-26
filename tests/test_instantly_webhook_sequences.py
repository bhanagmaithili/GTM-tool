"""The Instantly webhook reuses a contact's OutreachSequence row instead of
inserting one per campaign, and terminal outcomes end the CRM sequence."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import webhooks
from app.models.contact import Contact
from app.models.outreach import OutreachSequence


class _Session:
    def __init__(self, existing_rows):
        self.existing_rows = existing_rows
        self.added = []
        self.dirty = set()
        self.commit = AsyncMock()
        self.flush = AsyncMock()

    def add(self, obj):
        self.added.append(obj)

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        if "outreach_sequences.instantly_campaign_id = " in sql:
            rows = []  # no row for the event's campaign yet
        elif "FROM outreach_sequences" in sql:
            rows = self.existing_rows
        else:
            rows = []
        return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: rows[0] if rows else None,
                                                                 all=lambda: rows),
                               scalar_one_or_none=lambda: None)


@pytest.fixture
def hook(monkeypatch):
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", email="pat@acme.com",
                      company_id=uuid4(), sequence_status="sent")
    monkeypatch.setattr(webhooks, "_verify_webhook_secret", lambda *_a, **_k: None)
    monkeypatch.setattr(webhooks, "_already_processed_external_event", AsyncMock(return_value=False))
    monkeypatch.setattr(webhooks, "_find_contact_by_email", AsyncMock(return_value=contact))
    monkeypatch.setattr(webhooks, "_find_best_deal_for_contact", AsyncMock(return_value=None))
    monkeypatch.setattr(webhooks, "_create_activity", AsyncMock(return_value=SimpleNamespace(id=uuid4())))
    monkeypatch.setattr(webhooks, "refresh_system_tasks_for_entity", AsyncMock())
    stop = AsyncMock(return_value=1)
    monkeypatch.setattr("app.services.sequences.stop_contact_enrollments", stop)
    monkeypatch.setattr("app.services.sequences.complete_cadence_step", AsyncMock())
    return SimpleNamespace(contact=contact, stop=stop)


def _request(event_type, campaign_id="camp-b"):
    payload = {"event_type": event_type, "lead_email": "pat@acme.com", "campaign_id": campaign_id,
               "event_id": str(uuid4())}
    return SimpleNamespace(json=AsyncMock(return_value=payload), headers={})


def _row(contact, campaign_id):
    return OutreachSequence(id=uuid4(), contact_id=contact.id, company_id=contact.company_id,
                            status="draft" if campaign_id is None else "launched",
                            instantly_campaign_id=campaign_id)


async def test_first_event_for_a_contact_without_a_row_creates_one(hook):
    session = _Session([])
    await webhooks.instantly_webhook(_request("email_opened"), session)
    created = [o for o in session.added if isinstance(o, OutreachSequence)]
    assert len(created) == 1 and created[0].instantly_campaign_id == "camp-b"


async def test_unlinked_row_is_reused_and_linked(hook):
    row = _row(hook.contact, None)
    session = _Session([row])
    await webhooks.instantly_webhook(_request("email_opened"), session)
    assert not [o for o in session.added if isinstance(o, OutreachSequence) and o is not row]
    assert row.instantly_campaign_id == "camp-b" and row.status == "launched"


async def test_event_from_another_campaign_neither_duplicates_nor_flips_the_row(hook):
    row = _row(hook.contact, "camp-a")
    session = _Session([row])
    await webhooks.instantly_webhook(_request("email_opened"), session)
    assert not [o for o in session.added if isinstance(o, OutreachSequence) and o is not row]
    assert row.instantly_campaign_id == "camp-a"


async def test_send_from_a_new_campaign_repoints_the_row(hook):
    row = _row(hook.contact, "camp-a")
    session = _Session([row])
    await webhooks.instantly_webhook(_request("email_sent"), session)
    assert not [o for o in session.added if isinstance(o, OutreachSequence) and o is not row]
    assert row.instantly_campaign_id == "camp-b" and row.instantly_campaign_status == "active"


@pytest.mark.parametrize("event_type", ["lead_unsubscribed", "email_bounced", "lead_not_interested",
                                        "lead_meeting_booked"])
async def test_terminal_events_end_the_crm_sequence(hook, event_type):
    session = _Session([_row(hook.contact, "camp-b")])
    await webhooks.instantly_webhook(_request(event_type), session)
    hook.stop.assert_awaited_once_with(session, contact_id=hook.contact.id, reason=f"instantly:{event_type}")


async def test_reply_ends_the_crm_sequence(hook, monkeypatch):
    monkeypatch.setattr("app.services.reply_sentiment.classify_reply", AsyncMock(return_value=None))
    session = _Session([_row(hook.contact, "camp-b")])
    await webhooks.instantly_webhook(_request("reply_received"), session)
    hook.stop.assert_awaited_once()


@pytest.mark.parametrize("event_type", ["email_opened", "email_sent", "lead_out_of_office"])
async def test_engagement_events_leave_the_sequence_running(hook, event_type):
    session = _Session([_row(hook.contact, "camp-b")])
    await webhooks.instantly_webhook(_request(event_type), session)
    hook.stop.assert_not_awaited()


async def test_campaign_lookup_is_deterministic():
    session = _Session([])
    captured = {}

    async def execute(stmt):
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: None))

    session.execute = execute
    await webhooks._find_sequence_by_campaign(session, "camp-b", uuid4())
    assert "ORDER BY outreach_sequences.created_at DESC" in captured["sql"]
