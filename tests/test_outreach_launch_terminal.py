"""Every Instantly launch path skips prospects who must not be emailed and
never overwrites their status with "queued_instantly"."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.api.v1.endpoints import outreach
from app.core.exceptions import ValidationError
from app.models.contact import Contact
from app.models.outreach import OutreachSequence


class _FakeInstantly:
    is_mock = False

    def __init__(self):
        self.add_leads_bulk = AsyncMock(return_value={"status": "success"})
        self.add_lead = AsyncMock(return_value={"id": "lead"})
        self.create_campaign = AsyncMock(return_value={"id": "camp-new"})
        self.activate_campaign = AsyncMock()
        self.ensure_webhook = AsyncMock()


@pytest.fixture
def instantly(monkeypatch):
    fake = _FakeInstantly()
    monkeypatch.setattr(outreach, "InstantlyClient", lambda: fake)
    monkeypatch.setattr(outreach.settings, "INSTANTLY_WEBHOOK_URL", "")
    monkeypatch.setattr(outreach, "authorize_contact_edit", AsyncMock())
    monkeypatch.setattr(outreach, "authorize_company_edit", lambda *_a: None)
    return fake


def _contact(name, **fields):
    return Contact(id=uuid4(), first_name=name, last_name="Prospect", email=f"{name.lower()}@acme.com", **fields)


def _rows(rows):
    return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows), all=lambda: rows)


async def test_bulk_add_skips_terminal_prospects(monkeypatch, instantly):
    ok = _contact("Ok", sequence_status="sent")
    dnc = _contact("Dnc", call_disposition="do_not_contact_dnc", sequence_status="completed")
    booked = _contact("Booked", account_status="meeting_booked", sequence_status="meeting_booked")
    contacts = [ok, dnc, booked]
    monkeypatch.setattr(outreach, "get_visible_contact_ids", AsyncMock(return_value=[c.id for c in contacts]))
    monkeypatch.setattr(outreach.ContactRepository, "visible_to", AsyncMock(return_value=select(Contact)))
    session = SimpleNamespace(execute=AsyncMock(return_value=_rows(contacts)), add=lambda _o: None, commit=AsyncMock())

    result = await outreach.bulk_add_to_instantly_campaign(session, SimpleNamespace(id=uuid4()),
                                                           contact_ids=[c.id for c in contacts], campaign_id="camp-1")

    sent = instantly.add_leads_bulk.call_args.kwargs["leads"]
    assert [lead["email"] for lead in sent] == ["ok@acme.com"]
    assert result["enrolled"] == 1 and result["skipped_terminal"] == 2
    assert ok.sequence_status == "queued_instantly"
    assert dnc.sequence_status == "completed" and booked.sequence_status == "meeting_booked"
    assert dnc.instantly_campaign_id is None


async def test_bulk_add_of_only_terminal_prospects_sends_nothing(monkeypatch, instantly):
    dnc = _contact("Dnc", account_status="dnd")
    monkeypatch.setattr(outreach, "get_visible_contact_ids", AsyncMock(return_value=[dnc.id]))
    monkeypatch.setattr(outreach.ContactRepository, "visible_to", AsyncMock(return_value=select(Contact)))
    session = SimpleNamespace(execute=AsyncMock(return_value=_rows([dnc])), add=lambda _o: None, commit=AsyncMock())
    with pytest.raises(ValidationError, match="do not contact"):
        await outreach.bulk_add_to_instantly_campaign(session, SimpleNamespace(id=uuid4()),
                                                      contact_ids=[dnc.id], campaign_id="camp-1")
    instantly.add_leads_bulk.assert_not_awaited()


async def test_single_launch_refuses_a_terminal_prospect(monkeypatch, instantly):
    contact = _contact("Unsub", sequence_status="unsubscribed")
    seq = OutreachSequence(id=uuid4(), contact_id=contact.id, company_id=uuid4(), status="draft",
                           email_1="Hi", subject_1="Hello")
    monkeypatch.setattr(outreach, "_get_sequence_for_user", AsyncMock(return_value=seq))
    monkeypatch.setattr(outreach, "_assert_account_active", AsyncMock())
    session = SimpleNamespace(get=AsyncMock(return_value=contact))
    with pytest.raises(ValidationError, match="unsubscribed"):
        await outreach.launch_sequence(seq.id, session, SimpleNamespace(id=uuid4()),
                                       sending_account="rep@beacon.li", campaign_name=None)
    instantly.create_campaign.assert_not_awaited()
    assert contact.sequence_status == "unsubscribed"


async def test_launch_contacts_filters_before_generating_sequences(monkeypatch, instantly):
    ok = _contact("Ok")
    not_interested = _contact("No", call_disposition="connected_not_interested")
    contacts = [ok, not_interested]
    monkeypatch.setattr(outreach, "get_visible_contact_ids", AsyncMock(return_value=[c.id for c in contacts]))
    monkeypatch.setattr(outreach.ContactRepository, "visible_to", AsyncMock(return_value=select(Contact)))
    generated = OutreachSequence(id=uuid4(), contact_id=ok.id, company_id=uuid4(), status="draft",
                                 email_1="Hi", subject_1="Hello")
    generate = AsyncMock(return_value=generated)
    monkeypatch.setattr(outreach, "generate_sequence", generate)
    results = iter([_rows(contacts), _rows([]), _rows([])])
    session = SimpleNamespace(execute=AsyncMock(side_effect=lambda _s: next(results)), add=lambda _o: None,
                              commit=AsyncMock())

    result = await outreach.launch_contacts_campaign(session, SimpleNamespace(id=uuid4()),
                                                     contact_ids=[c.id for c in contacts],
                                                     sending_account="rep@beacon.li",
                                                     template_sequence_id=None, campaign_name=None)

    generate.assert_awaited_once_with(ok.id, session)
    assert [lead["email"] for lead in instantly.add_leads_bulk.call_args.kwargs["leads"]] == ["ok@acme.com"]
    assert result["skipped_terminal"] == 1
    assert not_interested.sequence_status is None


async def test_launch_company_skips_terminal_prospects(monkeypatch, instantly):
    company = SimpleNamespace(id=uuid4(), name="Acme", account_status="in_progress")
    ok = _contact("Ok")
    bounced = _contact("Bounced", instantly_status="bounced")
    pairs = [
        (OutreachSequence(id=uuid4(), contact_id=c.id, company_id=company.id, status="draft",
                          email_1="Hi", subject_1="Hello"), c)
        for c in (ok, bounced)
    ]
    monkeypatch.setattr(outreach, "get_visible_contact_ids", AsyncMock(return_value=[ok.id, bounced.id]))
    results = iter([_rows(pairs), _rows([])])
    session = SimpleNamespace(get=AsyncMock(return_value=company), add=lambda _o: None, commit=AsyncMock(),
                              execute=AsyncMock(side_effect=lambda _s: next(results)))

    result = await outreach.launch_company_campaign(company.id, session, SimpleNamespace(id=uuid4()),
                                                    sending_account="rep@beacon.li", campaign_name=None)

    assert [lead["email"] for lead in instantly.add_leads_bulk.call_args.kwargs["leads"]] == ["ok@acme.com"]
    assert result["skipped_terminal"] == 1
    assert bounced.sequence_status is None and pairs[1][0].status == "draft"
