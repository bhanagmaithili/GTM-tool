"""Each rep's last 24 hours for admins: the X-Beacon-Stats header (untrusted), the intake-log aggregate, and the overview that carries both."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import event

from gtm.modules.linkedin_send import diag, intake_log, stats24, views
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.schemas import DiagBody
from tests.gtm.test_gtm_linkedin_send import WORKING
from tests.gtm.test_gtm_outreach import rep_actor
from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.outreach.linkedin_touch import _activities

pytestmark = pytest.mark.usefixtures("verify_off")
GOOD = {"w": 24, "t": {"pv": 3, "cc": 2, "pf": 1, "rows": 412, "msg": 9}, "ok": {"obs": 1, "sweep": 300, "mon": 9, "diag": 42}, "fail": {"req": 2, "rows": 14}, "drop": 0, "last_ok": "2026-11-12T08:10:00Z"}


def _header(body=GOOD) -> str:
    return json.dumps(body, separators=(",", ":"))


def test_a_good_header_is_kept_as_clean_numbers():
    found = stats24.parse(_header())
    assert found["t"] == {"pv": 3, "cc": 2, "pf": 1, "rows": 412, "msg": 9} and found["ok"]["sweep"] == 300 and found["fail"] == {"req": 2, "rows": 14}
    assert found["drop"] == 0 and found["last_ok"] == "2026-11-12T08:10:00"


def test_unknown_keys_are_ignored_and_numbers_clamped():
    found = stats24.parse(_header({"w": 24, "t": {"pv": -5, "rows": 10**12, "bogus": 1}, "ok": {"sweep": 1.9, "x": 3}, "evil": {"a": 1}, "drop": True}))
    assert found == {"w": 24, "t": {"pv": 0, "rows": 10_000_000}, "ok": {"sweep": 1}}


@pytest.mark.parametrize("raw", [None, "", "not json", "[1,2]", "null", '{"t": "x", "ok": 5}', "{}", '{"t": {"pv": "3"}}', "\u0000\u0001", "{" * 500, _header({"pad": "x" * 700, "t": {"pv": 1}})], ids=["none", "empty", "text", "list", "null", "wrong-types", "empty-object", "string-number", "control", "braces", "oversize"])
def test_garbage_oversize_or_missing_headers_give_nothing_and_never_raise(raw):
    assert stats24.parse(raw) is None


def test_a_bad_last_ok_is_dropped_not_fatal():
    assert stats24.parse(_header({"t": {"pv": 1}, "last_ok": "yesterday-ish"})) == {"t": {"pv": 1}}


@pytest.mark.asyncio
async def test_note_keeps_the_previous_numbers_when_the_header_is_missing_or_bad(db_session):
    rep = await rep_actor(db_session)
    row = await send_settings.rep_of(db_session, rep.user_id)
    assert stats24.note(row, _header(), WORKING) is True and row.stats24_at == WORKING
    for raw in (None, "garbage"):
        assert stats24.note(row, raw, WORKING + timedelta(hours=1)) is False
    assert row.stats24["t"]["rows"] == 412 and row.stats24_at == WORKING


async def _post(session, rep_id, endpoint, verdicts, at):
    await intake_log.record(session, rep_id, "0.4.8", endpoint, [intake_log.Row({"n": n}, verdict, reason, None, "invite") for n, (verdict, reason) in enumerate(verdicts)], at=at)


@pytest.mark.asyncio
async def test_the_aggregate_counts_two_reps_inside_24_hours_only_and_in_one_query(db_session):
    ada, bea = await rep_actor(db_session), await rep_actor(db_session)
    await _post(db_session, ada.user_id, "sweep_sent", [("matched", "address")] * 3 + [("dropped", "no_such_address")] * 2 + [("dropped", "member_id_no_match"), ("suggested", "suggested"), ("duplicate", "same_person_in_post")], WORKING - timedelta(hours=2))
    await _post(db_session, ada.user_id, "monitor", [("matched", "person_url")], WORKING - timedelta(hours=1))
    await _post(db_session, ada.user_id, "diag", [("ignored", "recorded")] * 5, WORKING - timedelta(minutes=5))  # not a read
    await _post(db_session, ada.user_id, "sweep_sent", [("matched", "address")] * 4, WORKING - timedelta(hours=25))  # outside the window
    await _post(db_session, bea.user_id, "connections", [("dropped", "no_such_address")], WORKING - timedelta(hours=3))
    statements: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    found = await stats24.intake(db_session, WORKING)
    event.remove(engine, "before_cursor_execute", listener)
    assert len(statements) == 1
    mine = found[ada.user_id]
    assert (mine.received, mine.matched, mine.dropped, mine.suggested, mine.duplicate, mine.top_drop) == (9, 4, 3, 1, 1, "no_such_address")
    assert mine.last_post_at == WORKING - timedelta(hours=1)
    assert (found[bea.user_id].received, found[bea.user_id].top_drop) == (1, "no_such_address")


@pytest.mark.asyncio
async def test_the_overview_carries_the_numbers_for_admins_only_with_two_more_statements(db_session):
    rep = await rep_actor(db_session)
    row = await send_settings.rep_of(db_session, rep.user_id)
    stats24.note(row, _header(), WORKING - timedelta(minutes=30))
    await _post(db_session, rep.user_id, "sweep_sent", [("matched", "address"), ("dropped", "no_such_address")], WORKING - timedelta(hours=1))
    await db_session.execute(_activities.insert().values(id=__import__("uuid").uuid4(), type="linkedin", medium="linkedin", source="campaign", content="x", created_at=WORKING - timedelta(hours=2), created_by_id=rep.user_id, contact_id=None, metadata={"via": "watchtower"}))
    await db_session.execute(_activities.insert().values(id=__import__("uuid").uuid4(), type="linkedin", medium="linkedin", source="campaign", content="x", created_at=WORKING - timedelta(hours=3), created_by_id=rep.user_id, contact_id=None, metadata={"via": "watchtower", "marked": "unchecked"}))
    await db_session.commit()
    statements: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    admin = await views.overview(db_session, can_edit=True, now=WORKING)
    with_stats = len(statements)
    mine_log = [text for text in statements if "linkedin_intake_log" in text]
    statements.clear()
    plain = await views.overview(db_session, can_edit=False, now=WORKING)
    assert not [text for text in statements if "linkedin_intake_log" in text] and len(mine_log) == 1 and with_stats > len(statements)
    statements.clear()
    await stats24.for_reps(db_session, {}, [rep.user_id], WORKING)
    event.remove(engine, "before_cursor_execute", listener)
    assert len(statements) == 2  # the intake log and the touches: everything the overview adds for all reps together
    mine = next(person for person in admin.people if person.user.id == rep.user_id).last24
    assert (mine.received, mine.matched, mine.dropped, mine.top_drop, mine.settled_watchtower, mine.settled_unchecked) == (2, 1, 1, "no_such_address", 2, 1)
    assert (mine.ext.rows_read, mine.ext.posted_ok, mine.ext.failed_rows, mine.ext.last_ok.replace(tzinfo=None).hour) == (412, 352, 14, 8) and mine.ext.reported_at.replace(tzinfo=None) == WORKING - timedelta(minutes=30)
    assert all(person.last24 is None for person in plain.people)


@pytest.mark.asyncio
async def test_a_rep_whose_watchtower_sent_no_stats_has_no_extension_side(db_session):
    rep = await rep_actor(db_session)
    admin = await views.overview(db_session, can_edit=True, now=WORKING)
    assert next(person for person in admin.people if person.user.id == rep.user_id).last24.ext is None


@pytest.mark.parametrize("raw", ["{{{", "x" * 5000, None, '{"t": {"pv": "a"}}'], ids=["braces", "huge", "none", "text-number"])
@pytest.mark.asyncio
async def test_a_bad_header_never_fails_the_poll_or_the_diag(db_session, raw):
    rep = await rep_actor(db_session)
    config = await views.config_for(db_session, rep.user_id, None, None, WORKING, stats=raw)
    assert config.enabled is True
    done = await diag.take_in(db_session, rep.user_id, DiagBody(events=[]), lambda at, now: now, WORKING, stats=raw)
    assert done.received == 0
    assert (await db_session.get(LinkedInSendRepRecord, rep.user_id)).stats24 is None


@pytest.mark.asyncio
async def test_the_polls_and_diag_keep_a_good_header(db_session):
    rep = await rep_actor(db_session)
    await views.config_for(db_session, rep.user_id, None, None, WORKING, stats=_header())
    row = await db_session.get(LinkedInSendRepRecord, rep.user_id)
    assert row.stats24["t"]["pv"] == 3 and row.stats24_at == WORKING
    await diag.take_in(db_session, rep.user_id, DiagBody(events=[]), lambda at, now: now, WORKING + timedelta(minutes=5), stats=_header({"t": {"pv": 4}}))
    assert row.stats24 == {"t": {"pv": 4}} and row.stats24_at == WORKING + timedelta(minutes=5)
