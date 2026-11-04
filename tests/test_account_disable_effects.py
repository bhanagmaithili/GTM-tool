"""Parking an account (not_a_fit / dnd) takes its prospects out of Instantly
one lead at a time — it never pauses a campaign, which is shared across
accounts. DND ends their sequences; Not a fit never does (Rakesh, 4 Nov): its
steps are held at send time and only the rep's "Stop for this account" ends them.

Pure-logic tests: the session and the Instantly/sequence helpers are stubbed.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import app.services.disposition_effects as disposition_effects
import app.services.sequences as sequences
from app.models.contact import Contact
from app.services.account_status import apply_account_disable_effects


def _result(rows):
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    return result


async def test_removes_only_prospects_pushed_to_instantly_and_ends_sequences(monkeypatch):
    company = SimpleNamespace(id=uuid4(), instantly_campaign_id="shared-campaign", account_status="dnd")
    pushed = Contact(id=uuid4(), first_name="A", email="a@acme.com", instantly_campaign_id="camp-1")
    legacy = Contact(id=uuid4(), first_name="B", email="b@acme.com")
    untouched = Contact(id=uuid4(), first_name="C", email="c@acme.com")

    session = MagicMock()
    session.execute = AsyncMock(side_effect=[_result([pushed, legacy, untouched]), _result([legacy.id])])
    remove = AsyncMock(return_value=True)
    stop = AsyncMock(side_effect=[1, 0, 0])
    monkeypatch.setattr(disposition_effects, "remove_from_instantly", remove)
    monkeypatch.setattr(sequences, "stop_contact_enrollments", stop)

    summary = await apply_account_disable_effects(session, company, reason="account_status=dnd")

    assert [c.args[0] for c in remove.await_args_list] == [pushed, legacy]
    assert pushed.instantly_status == "removed" and legacy.instantly_status == "removed"
    assert untouched.instantly_status != "removed"
    assert stop.await_count == 3
    assert summary == {"contacts": 3, "instantly_leads_removed": 2, "enrollments_stopped": 1}


async def test_instantly_failure_does_not_mark_the_prospect_removed(monkeypatch):
    company = SimpleNamespace(id=uuid4(), instantly_campaign_id=None, account_status="not_a_fit")
    pushed = Contact(id=uuid4(), first_name="A", email="a@acme.com", instantly_campaign_id="camp-1")
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[_result([pushed]), _result([])])
    monkeypatch.setattr(disposition_effects, "remove_from_instantly", AsyncMock(return_value=False))
    monkeypatch.setattr(sequences, "stop_contact_enrollments", AsyncMock(return_value=0))

    summary = await apply_account_disable_effects(session, company, reason="account_status=not_a_fit")

    assert pushed.instantly_status != "removed"
    assert summary["instantly_leads_removed"] == 0


async def test_not_a_fit_takes_leads_out_of_instantly_but_never_ends_a_campaign(monkeypatch):
    company = SimpleNamespace(id=uuid4(), instantly_campaign_id=None, account_status="not_a_fit")
    pushed = Contact(id=uuid4(), first_name="A", email="a@acme.com", instantly_campaign_id="camp-1")
    enrolled = Contact(id=uuid4(), first_name="B", email="b@acme.com")
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[_result([pushed, enrolled]), _result([])])
    monkeypatch.setattr(disposition_effects, "remove_from_instantly", AsyncMock(return_value=True))
    stop = AsyncMock(return_value=1)
    monkeypatch.setattr(sequences, "stop_contact_enrollments", stop)

    summary = await apply_account_disable_effects(session, company, reason="account_status=not_a_fit")

    assert stop.await_count == 0
    assert summary == {"contacts": 2, "instantly_leads_removed": 1, "enrollments_stopped": 0}


async def test_a_reps_not_a_fit_only_takes_its_leads_out_of_instantly(monkeypatch):
    from app.services.account_status import remove_account_from_instantly

    company = SimpleNamespace(id=uuid4(), account_status="not_a_fit")
    pushed = Contact(id=uuid4(), first_name="A", email="a@acme.com", instantly_campaign_id="camp-1")
    other = Contact(id=uuid4(), first_name="B", email="b@acme.com")
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[_result([pushed, other]), _result([])])
    remove = AsyncMock(return_value=True)
    monkeypatch.setattr(disposition_effects, "remove_from_instantly", remove)
    stop = AsyncMock(return_value=1)
    monkeypatch.setattr(sequences, "stop_contact_enrollments", stop)

    assert await remove_account_from_instantly(session, company, reason="account_status=not_a_fit") == 1
    assert [c.args[0] for c in remove.await_args_list] == [pushed] and pushed.instantly_status == "removed"
    assert stop.await_count == 0
