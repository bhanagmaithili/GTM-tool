"""A booked meeting links to (and suggests) the newest OPEN deal only, and the
alert is de-duped per booking instead of once per contact forever."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.models.contact import Contact
from app.services import disposition_effects


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


async def test_open_deal_lookup_excludes_closed_deleted_and_other_pipelines(monkeypatch):
    monkeypatch.setattr("app.services.deal_stages.get_closed_deal_stage_ids",
                        AsyncMock(return_value={"closed_won", "closed_lost"}))
    deal_id = uuid4()
    session = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(first=lambda: (deal_id,))))

    assert await disposition_effects.newest_open_deal_id(session, company_id=uuid4()) == deal_id
    sql = _sql(session.execute.call_args.args[0])
    assert "deals.deleted_at IS NULL" in sql
    assert "deals.pipeline_type = 'deal'" in sql
    assert "deals.stage NOT IN" in sql and "'closed_lost'" in sql
    assert "ORDER BY deals.created_at DESC" in sql and "LIMIT 1" in sql


async def test_meeting_contact_is_linked_to_one_open_deal_only(monkeypatch):
    deal_id = uuid4()
    monkeypatch.setattr(disposition_effects, "newest_open_deal_id", AsyncMock(return_value=deal_id))
    added = []
    session = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: None)),
                              add=added.append)
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", company_id=uuid4())

    assert await disposition_effects.link_contact_as_meeting_booked(session, contact) is True
    assert [(link.deal_id, link.role) for link in added] == [(deal_id, "primary")]


async def test_no_open_deal_means_no_link(monkeypatch):
    monkeypatch.setattr(disposition_effects, "newest_open_deal_id", AsyncMock(return_value=None))
    session = SimpleNamespace(execute=AsyncMock(), add=Mock())
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", company_id=uuid4())
    assert await disposition_effects.link_contact_as_meeting_booked(session, contact) is False
    session.add.assert_not_called()


def _booked_contact(**fields):
    return Contact(id=uuid4(), first_name="Pat", last_name="Prospect", company_id=None, sdr_id=uuid4(), **fields)


async def test_suggestion_is_deduped_per_booking_not_per_contact(monkeypatch):
    monkeypatch.setattr(disposition_effects, "newest_open_deal_id", AsyncMock(return_value=None))
    monkeypatch.setattr(disposition_effects, "_recent_deal_suggestion_exists", AsyncMock(return_value=False))
    create = AsyncMock()
    monkeypatch.setattr("app.services.notifications.create_notification", create)
    contact = _booked_contact(call_last_at=datetime(2026, 10, 20, 15, 30))

    await disposition_effects._maybe_suggest_deal_from_disposition(SimpleNamespace(), contact, "meeting_confirmed")
    activity_id = uuid4()
    await disposition_effects._maybe_suggest_deal_from_disposition(
        SimpleNamespace(), contact, "meeting_confirmed", activity_id=activity_id
    )

    keys = [call.kwargs["dedup_key"] for call in create.await_args_list]
    assert keys == [f"suggest_deal:{contact.id}:2026-10-20T15:30:00", f"suggest_deal:{contact.id}:{activity_id}"]
    # The bell row commits with the caller's disposition save.
    assert all(call.kwargs["commit"] is False for call in create.await_args_list)


async def test_a_resave_of_the_same_booking_does_not_alert_again(monkeypatch):
    monkeypatch.setattr(disposition_effects, "_recent_deal_suggestion_exists", AsyncMock(return_value=True))
    create = AsyncMock()
    monkeypatch.setattr("app.services.notifications.create_notification", create)
    assert await disposition_effects._maybe_suggest_deal_from_disposition(
        SimpleNamespace(), _booked_contact(), "demo_scheduled_booked"
    ) is False
    create.assert_not_awaited()
