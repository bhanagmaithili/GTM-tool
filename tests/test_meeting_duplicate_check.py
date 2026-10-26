"""Creating a meeting only returns an existing one when something real ties
them — not merely "same title, same hour, nobody on either invite"."""
from datetime import datetime
from uuid import uuid4

from app.api.v1.endpoints.meetings import _is_same_meeting
from app.models.meeting import Meeting


def _meeting(**fields):
    return Meeting(id=uuid4(), title="Intro call", scheduled_at=datetime(2026, 10, 21, 10), **fields)


def test_no_attendees_on_either_side_is_not_a_duplicate():
    assert _is_same_meeting({"title": "Intro call", "attendees": []}, _meeting(attendees=None)) is False


def test_shared_attendee_is_a_duplicate():
    incoming = {"attendees": [{"email": "Pat@Acme.com"}]}
    assert _is_same_meeting(incoming, _meeting(attendees=[{"email": "pat@acme.com"}])) is True


def test_disjoint_attendees_are_not_a_duplicate():
    incoming = {"attendees": [{"email": "pat@acme.com"}]}
    assert _is_same_meeting(incoming, _meeting(attendees=[{"email": "sam@other.com"}])) is False


def test_same_account_or_deal_is_a_duplicate():
    company_id, deal_id = uuid4(), uuid4()
    assert _is_same_meeting({"company_id": company_id}, _meeting(company_id=company_id)) is True
    assert _is_same_meeting({"deal_id": str(deal_id)}, _meeting(deal_id=deal_id)) is True
    assert _is_same_meeting({"company_id": uuid4()}, _meeting(company_id=company_id)) is False
