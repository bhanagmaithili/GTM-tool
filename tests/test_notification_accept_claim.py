"""Accepting a "meeting booked → create deal?" alert claims the notification in
the same transaction as the deal, so a double click can't create two deals and
a failure can't leave one behind."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.sql.dml import Update

from app.api.v1.endpoints import notifications
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.notification import Notification


def _notification(user_id, **fields):
    now = datetime(2026, 10, 20, 9, 0)
    values = dict(id=uuid4(), user_id=user_id, type="meeting_booked_suggest_deal", title="Meeting booked",
                  action_payload={"contact_id": str(uuid4()), "company_name": "Acme"},
                  created_at=now, updated_at=now)
    values.update(fields)
    return Notification(**values)


class _Session:
    """The claim UPDATE succeeds once per notification, like the real row."""

    def __init__(self, notification):
        self.notification = notification
        self.claimed = False
        self.order: list[str] = []
        self.commit = AsyncMock(side_effect=lambda: self.order.append("commit"))
        self.refresh = AsyncMock()

    async def execute(self, stmt):
        if isinstance(stmt, Update):
            self.order.append("claim")
            if self.claimed:
                return SimpleNamespace(first=lambda: None)
            self.claimed = True
            return SimpleNamespace(first=lambda: (self.notification.id,))
        return SimpleNamespace(scalar_one_or_none=lambda: self.notification)


async def test_claim_happens_before_the_deal_and_commits_once(monkeypatch):
    user = SimpleNamespace(id=uuid4())
    note = _notification(user.id)
    session = _Session(note)

    async def handler(sess, _user, _note):
        sess.order.append("deal")
        return {"deal_id": str(uuid4())}

    monkeypatch.setattr(notifications, "_accept_meeting_booked", handler)
    result = await notifications.accept(note.id, session, user)
    assert session.order == ["claim", "deal", "commit"]
    assert "notification" in result


async def test_second_accept_gets_409_without_creating_anything(monkeypatch):
    user = SimpleNamespace(id=uuid4())
    note = _notification(user.id)
    session = _Session(note)
    handler = AsyncMock(return_value={"deal_id": str(uuid4())})
    monkeypatch.setattr(notifications, "_accept_meeting_booked", handler)

    await notifications.accept(note.id, session, user)
    note.accepted_at = None  # the second tab still holds the stale copy
    with pytest.raises(HTTPException) as exc:
        await notifications.accept(note.id, session, user)
    assert exc.value.status_code == 409
    handler.assert_awaited_once()


async def test_failure_after_the_claim_commits_nothing(monkeypatch):
    user = SimpleNamespace(id=uuid4())
    note = _notification(user.id)
    session = _Session(note)
    monkeypatch.setattr(notifications, "_accept_meeting_booked", AsyncMock(side_effect=RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        await notifications.accept(note.id, session, user)
    session.commit.assert_not_awaited()  # get_session rolls the claim back


async def test_create_path_flushes_the_deal_instead_of_committing(monkeypatch):
    """DealRepository.create() commits on its own; the accept must not."""
    user = SimpleNamespace(id=uuid4())
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", company_id=None)
    note = _notification(user.id, action_payload={"contact_id": str(contact.id), "company_name": "Acme"})
    monkeypatch.setattr(notifications.ContactRepository, "visible_to", AsyncMock(
        return_value=notifications.select(Contact)))
    monkeypatch.setattr("app.services.disposition_effects.newest_open_deal_id", AsyncMock(return_value=None))
    monkeypatch.setattr("app.services.deal_stages.get_configured_deal_stage_ids", AsyncMock(return_value=["demo_scheduled"]))
    monkeypatch.setattr("app.repositories.deal.DealRepository.generate_unique_email_cc_alias",
                        AsyncMock(return_value="acme"))
    monkeypatch.setattr("app.repositories.deal.DealRepository.create", AsyncMock(side_effect=AssertionError("commits")))
    monkeypatch.setattr("app.services.deal_stage_history.record_stage_transition", AsyncMock())
    monkeypatch.setattr("app.services.company_stage_milestones.record_deal_stage_milestone", AsyncMock())
    added = []
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: contact)),
        add=added.append, flush=AsyncMock(), commit=AsyncMock(), get=AsyncMock(return_value=None),
    )

    result = await notifications._accept_meeting_booked(session, user, note)

    deal = next(o for o in added if isinstance(o, Deal))
    assert deal.email_cc_alias == "acme" and deal.stage == "demo_scheduled"
    assert result["deal_id"] == str(deal.id)
    session.flush.assert_awaited()
    session.commit.assert_not_awaited()


async def test_baked_in_deal_that_has_closed_is_not_reused(monkeypatch):
    user = SimpleNamespace(id=uuid4())
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", company_id=uuid4())
    closed = Deal(id=uuid4(), name="Old", stage="closed_lost", company_id=contact.company_id)
    open_deal_id = uuid4()
    note = _notification(user.id, action_payload={"contact_id": str(contact.id), "deal_id": str(closed.id)})
    monkeypatch.setattr(notifications.ContactRepository, "visible_to", AsyncMock(
        return_value=notifications.select(Contact)))
    monkeypatch.setattr("app.services.deal_stages.get_closed_deal_stage_ids", AsyncMock(return_value={"closed_lost"}))
    newest = AsyncMock(return_value=open_deal_id)
    monkeypatch.setattr("app.services.disposition_effects.newest_open_deal_id", newest)
    results = iter([SimpleNamespace(scalar_one_or_none=lambda: contact),
                    SimpleNamespace(scalar_one_or_none=lambda: None)])
    session = SimpleNamespace(execute=AsyncMock(side_effect=lambda _s: next(results)), add=lambda _o: None,
                              get=AsyncMock(return_value=closed), commit=AsyncMock())

    result = await notifications._accept_meeting_booked(session, user, note)
    assert result == {"deal_id": str(open_deal_id)}
    session.commit.assert_not_awaited()
