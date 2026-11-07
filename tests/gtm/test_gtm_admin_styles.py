"""F3-b: an admin sees every rep's learned writing style and can reset it; a rep sees only their own."""
from __future__ import annotations

import uuid

import pytest

from gtm.modules.outreach import rep_learning_api
from gtm.modules.outreach.models import RepStyleNoteRecord
from gtm.platform.errors import Forbidden
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

_n = RepStyleNoteRecord


async def note(db_session, rep, kind, status=None, key=None):
    db_session.add(RepStyleNoteRecord(id=uuid.uuid4(), user_id=rep.user_id, message_type="email", kind=kind, rule_key=key, text="You take out em dashes." if kind == "rule" else None, evidence=3, status=status, original="a" if kind == "pair" else None, final="b" if kind == "pair" else None, created_at=now(), updated_at=now()))
    await db_session.flush()


async def test_an_admin_lists_every_rep_with_what_was_learned_and_a_rep_cant(db_session):
    first, second, admin = await rep_actor(db_session), await rep_actor(db_session, "sdr"), await admin_actor(db_session)
    await rep_actor(db_session)  # learned nothing: not listed
    for kind, status, key in (("rule", "proposed", "a"), ("rule", "active", "b"), ("rule", "off", "c"), ("rule", "active", "d"), ("pair", None, None)):
        await note(db_session, first, kind, status, key)
    await note(db_session, second, "pair")
    listed = await rep_learning_api.list_rep_styles(db_session, admin)
    by_id = {row.user_id: row for row in listed}
    assert set(by_id) == {first.user_id, second.user_id}
    assert (by_id[first.user_id].proposed, by_id[first.user_id].active, by_id[first.user_id].off, by_id[first.user_id].edits_kept) == (1, 2, 1, 1)
    assert by_id[second.user_id].edits_kept == 1 and by_id[second.user_id].name
    with pytest.raises(Forbidden):
        await rep_learning_api.list_rep_styles(db_session, first)


async def test_an_admin_opens_and_resets_one_reps_style_and_it_touches_nobody_else(db_session):
    first, second, admin = await rep_actor(db_session), await rep_actor(db_session, "sdr"), await admin_actor(db_session)
    await note(db_session, first, "rule", "active", "a")
    await note(db_session, second, "rule", "active", "b")
    opened = await rep_learning_api.get_rep_learning(db_session, admin, first.user_id)
    assert [rule.status for rule in opened.rules] == ["active"]
    reset = await rep_learning_api.reset_rep_learning(db_session, admin, first.user_id)
    assert reset.rules == [] and len((await rep_learning_api.get_rep_learning(db_session, second, None)).rules) == 1
