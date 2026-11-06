"""F2-a: suggested times for Send later sit inside the recipient's working hours in their zone, skip full days, and show both clocks."""
from __future__ import annotations

from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

import pytest

from gtm.modules.outreach import actions, capacity, send_slots
from gtm.platform.errors import Forbidden, NotFound
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import moment, scene, written

CHICAGO = ZoneInfo("America/Chicago")


async def waiting(db_session, **fields):
    rep, contact, _ = await scene(db_session, timezone="America/Chicago", **fields)
    return rep, contact, await written(db_session, contact, "Hello Dana", "Quick question")


async def test_the_suggestions_are_inside_their_working_hours_in_their_zone_with_both_clocks(db_session):
    rep, _, draft = await waiting(db_session)
    found = await send_slots.for_draft(db_session, rep, draft.id, "Europe/London", moment())
    assert found.their_zone == "America/Chicago" and not found.their_zone_is_a_guess and found.your_zone == "Europe/London"
    assert 1 <= len(found.slots) <= 4
    for slot in found.slots:
        local = slot.at.astimezone(CHICAGO)
        assert local.weekday() < 5 and local.hour in (9, 14) and slot.at > moment().replace(tzinfo=UTC)
        assert slot.their and slot.yours and slot.their != slot.yours
    assert [slot.at for slot in found.slots] == sorted(slot.at for slot in found.slots)


async def test_a_day_the_inboxes_are_full_is_skipped_and_said(db_session, monkeypatch):
    rep, contact, draft = await waiting(db_session)
    async def one_a_day(*_args):
        return 1

    monkeypatch.setattr(capacity, "daily_capacity", one_a_day)
    first = (await send_slots.for_draft(db_session, rep, draft.id, "America/Chicago", moment())).slots[0].at
    other = await written(db_session, contact, "Hello again", "Second")
    await actions.approve(db_session, rep, other.id, moment(), first.replace(tzinfo=None) + timedelta(minutes=30))
    after = await send_slots.for_draft(db_session, rep, draft.id, "America/Chicago", moment())
    assert first not in [slot.at for slot in after.slots]
    assert any("is full: 1 of 1" in note for note in after.notes)


async def test_with_no_inbox_that_can_send_there_is_nothing_to_suggest_and_it_says_why(db_session, monkeypatch):
    rep, _, draft = await waiting(db_session)

    async def none(*_args):
        return 0

    monkeypatch.setattr(capacity, "daily_capacity", none)
    found = await send_slots.for_draft(db_session, rep, draft.id, "America/Chicago", moment())
    assert found.slots == [] and "No inbox of yours can send yet" in found.notes[0]


async def test_someone_elses_draft_isnt_yours_to_ask_about(db_session):
    _, _, draft = await waiting(db_session)
    stranger = await rep_actor(db_session)
    with pytest.raises((Forbidden, NotFound)):
        await send_slots.for_draft(db_session, stranger, draft.id, None, moment())
