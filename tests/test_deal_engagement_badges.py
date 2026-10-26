"""Board/drawer engagement badges count calls logged on a deal's stakeholders.

Reps log calls against the contact, not the deal: on production only 24 of
13,139 calls carried a deal_id, so badges that read Activity.deal_id alone
showed deals as untouched while reps were calling them daily.
"""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from app.repositories.deal import DealRepository


def _row(deal_id, *, type, source="manual", contact_id=None, created_at, email_from=None):
    return SimpleNamespace(
        id=uuid4(), deal_id=deal_id, created_at=created_at, type=type, source=source,
        email_from=email_from, contact_id=contact_id,
    )


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


def _repo(direct, via):
    heavy = [
        SimpleNamespace(id=row.id, email_subject=None, content="spoke about pricing", ai_summary=None, event_metadata=None)
        for row in [*direct, *via]
    ]
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[_Result(direct), _Result(via), _Result(heavy)])
    return DealRepository(session), session


async def test_stakeholder_call_lights_the_seller_badge():
    deal_id, contact_id = uuid4(), uuid4()
    old_note = _row(deal_id, type="note", created_at=datetime(2026, 9, 1))
    stakeholder_call = _row(deal_id, type="call", source="aircall", contact_id=contact_id, created_at=datetime(2026, 10, 20))
    repo, _ = _repo([old_note], [stakeholder_call])

    seller, client, seller_signal, *_ = await repo._build_engagement_maps([deal_id])

    assert seller[deal_id] == datetime(2026, 10, 20)
    assert seller_signal[deal_id]["label"] == "Aircall · call"
    # An Aircall call is a conversation, so the buyer side lights up too.
    assert client[deal_id] == datetime(2026, 10, 20)


async def test_stakeholder_rows_need_a_real_client_signal():
    deal_id, contact_id = uuid4(), uuid4()
    # A rep's LinkedIn log on the stakeholder is outreach, not the buyer
    # engaging; the contact_id that every stakeholder row carries must not
    # count as a client touch on its own.
    linkedin = _row(deal_id, type="linkedin", contact_id=contact_id, created_at=datetime(2026, 10, 20))
    manual_call = _row(deal_id, type="call", source="manual", contact_id=contact_id, created_at=datetime(2026, 10, 21))
    repo, _ = _repo([], [linkedin, manual_call])

    seller, client, *_ = await repo._build_engagement_maps([deal_id])

    assert seller[deal_id] == datetime(2026, 10, 21)
    assert deal_id not in client


async def test_activity_on_both_arms_is_counted_once():
    deal_id, contact_id = uuid4(), uuid4()
    call = _row(deal_id, type="call", source="aircall", contact_id=contact_id, created_at=datetime(2026, 10, 20))
    repo, session = _repo([call], [call])

    seller, *_ = await repo._build_engagement_maps([deal_id])

    assert seller[deal_id] == datetime(2026, 10, 20)
    stakeholder_query = str(session.execute.call_args_list[1].args[0])
    assert "deal_contacts" in stakeholder_query
