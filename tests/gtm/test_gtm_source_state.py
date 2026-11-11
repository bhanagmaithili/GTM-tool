"""Where each source has got to: what a run is sent, how its result moves the sources, and the admin's list (source-state spec v1, 10 Nov)."""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from gtm.modules.sourcing import runs, sources_api, source_state
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.source_models import SourcingSourceRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from tests.gtm.factories import make_user
from tests.gtm.sourcing_helpers import NOW, FakeStudio, output, run_through

pytestmark = pytest.mark.asyncio
TODAY = NOW.date()


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def turn_on(session, on: bool = True) -> None:
    (await sourcing_settings.load(session)).source_state_on = on
    await session.flush()


def source(source_id: str, **columns: Any) -> SourcingSourceRecord:
    values = {"channel": "page_list", "motion": "M1", "name": source_id, "url_or_query": f"https://example.com/{source_id}?pg={{page}}", "enabled": True, **columns}
    return SourcingSourceRecord(source_id=source_id, **values)


async def state_of(session, source_id: str) -> SourcingSourceRecord:
    await session.commit()
    row = await session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == source_id))
    await session.refresh(row)
    return row


def result(*items: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return output([], source_results=list(items), **fields)


def read(source_id: str, pages: list[int], new: int, seen: int = 10, status: str = "ok", error: str | None = None) -> dict[str, Any]:
    return {"source_id": source_id, "pages_read": pages, "new_count": new, "seen_count": seen, "status": status, "error": error}


async def started(session, motion: str = "M1", **kwargs: Any) -> StudioRunRecord:
    return await runs.queue_run(session, motion, **kwargs)


# --- what a run is sent ----------------------------------------------------------------------------------------------------


async def test_a_run_is_sent_its_motions_enabled_sources_that_are_not_resting_the_longest_unread_first_and_only_when_the_switch_is_on(db_session, studio):
    db_session.add_all([
        source("never", priority=5), source("older", last_mined_at=NOW - timedelta(days=9)), source("newer", last_mined_at=NOW - timedelta(days=1)),
        source("off", enabled=False), source("m2_only", motion="M2"), source("resting", exhausted=True, exhausted_until=TODAY + timedelta(days=5)),
        source("rested", exhausted=True, exhausted_until=TODAY, last_mined_at=NOW - timedelta(days=40)),
    ])  # fmt: skip
    await db_session.commit()

    sent_off = await run_through(db_session, studio, "M1")
    assert "source_state" not in studio.started[0][1] and "source_state_sent" not in (sent_off.counts or {})
    await runs.finish(db_session, sent_off, status="failed", output=None, error="x", now=NOW)
    await turn_on(db_session)
    await db_session.commit()

    run = await run_through(db_session, studio, "M1")
    rows = studio.started[1][1]["source_state"]
    assert [row["source_id"] for row in rows] == ["never", "rested", "older", "newer"]
    assert set(rows[0]) == {"source_id", "channel", "name", "url_or_query", "geo", "params", "next_page", "total_pages", "last_mined_at", "last_new_count", "empty_streak"}
    assert rows[2]["last_mined_at"] == (NOW - timedelta(days=9)).date().isoformat()
    assert run.counts["source_state_sent"] == 4 and run.counts["source_state_bytes"] > 0


async def test_the_state_stays_small_however_many_sources_there_are(db_session, studio):
    await turn_on(db_session)
    db_session.add_all([source(f"big_{index:03d}", url_or_query="https://example.com/" + "x" * 470, params={"note": "y" * 300}) for index in range(200)])
    await db_session.commit()
    rows = await source_state.payload_rows(db_session, "M1", TODAY)
    assert 0 < len(rows) <= source_state.MAX_ROWS and len(json.dumps(rows)) <= source_state.BYTE_BUDGET
    small = [source(f"small_{index:03d}", motion="M2") for index in range(60)]
    db_session.add_all(small)
    await db_session.commit()
    assert len(await source_state.payload_rows(db_session, "M2", TODAY)) == source_state.MAX_ROWS


async def test_a_source_whose_month_is_up_is_reopened(db_session):
    db_session.add_all([source("a", exhausted=True, exhausted_until=TODAY - timedelta(days=1)), source("b", exhausted=True, exhausted_until=TODAY + timedelta(days=1))])
    await db_session.commit()
    assert await source_state.clear_expired(db_session, TODAY) == 1
    assert (await state_of(db_session, "a")).exhausted is False and (await state_of(db_session, "b")).exhausted is True


# --- what a result does ----------------------------------------------------------------------------------------------------


async def test_a_succeeded_run_moves_the_sources_it_reports_by_the_spec_rules(db_session, studio):
    await turn_on(db_session)
    db_session.add_all([source("paged", total_pages=4, next_page=3), source("two", total_pages=10, next_page=1), source("flat"), source("untouched", next_page=2)])
    await db_session.commit()
    run = await run_through(db_session, studio, "M1", result=result(read("paged", [3], 9, 16), read("two", [1, 2], 4, 20), read("flat", [], 0, 5), read("ghost", [1], 3)))

    assert run.status == "succeeded" and run.counts["source_results_applied"] == 3 and run.counts["source_results_unknown"] == 1
    paged, two, flat, untouched = [await state_of(db_session, name) for name in ("paged", "two", "flat", "untouched")]
    assert (paged.next_page, paged.last_new_count, paged.last_seen_count, paged.empty_streak, paged.last_status) == (4, 9, 16, 0, "ok")
    assert paged.last_mined_at == NOW + timedelta(minutes=10) and paged.last_run_id == run.id
    assert two.next_page == 3  # the last page read, plus one
    assert (flat.next_page, flat.empty_streak) == (1, 1)
    assert (untouched.next_page, untouched.last_mined_at) == (2, None)  # not reported: not moved
    assert await db_session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == "ghost")) is None  # Studio can't make a source


async def test_reading_to_the_end_rests_a_source_for_a_month_and_three_empty_reads_do_too(db_session, studio):
    await turn_on(db_session)
    db_session.add_all([source("end", total_pages=4, next_page=4), source("dry", empty_streak=2, next_page=1)])
    await db_session.commit()
    await run_through(db_session, studio, "M1", result=result(read("end", [4], 3), read("dry", [1], 0)))
    end, dry = await state_of(db_session, "end"), await state_of(db_session, "dry")
    month = (NOW + timedelta(minutes=10)).date() + timedelta(days=30)
    assert (end.next_page, end.exhausted, end.exhausted_until) == (1, True, month)
    assert (dry.empty_streak, dry.exhausted, dry.exhausted_until) == (3, True, month)


async def test_an_error_moves_nothing_but_the_streak_and_a_thin_read_counts_as_a_read(db_session, studio):
    await turn_on(db_session)
    db_session.add_all([source("blocked", next_page=2, last_mined_at=NOW - timedelta(days=3)), source("thin")])
    await db_session.commit()
    await run_through(db_session, studio, "M1", result=result(read("blocked", [2], 0, 0, "blocked", "403 from the site"), read("thin", [1], 2, 3, "thin")))
    blocked, thin = await state_of(db_session, "blocked"), await state_of(db_session, "thin")
    assert (blocked.next_page, blocked.last_mined_at, blocked.error_streak, blocked.last_status, blocked.last_error) == (2, NOW - timedelta(days=3), 1, "blocked", "403 from the site")
    assert (thin.next_page, thin.last_new_count, thin.last_status, thin.error_streak) == (2, 2, "thin", 0)


async def test_a_source_named_twice_and_wild_numbers_are_folded_and_clamped(db_session, studio):
    await turn_on(db_session)
    db_session.add(source("twice"))
    await db_session.commit()
    await run_through(db_session, studio, "M1", result=result(read("twice", [1], 3, 5), read("twice", [2, 99999999], 2, 4), {"source_id": "twice", "pages_read": ["x"], "new_count": "many", "seen_count": -5}))
    row = await state_of(db_session, "twice")
    assert row.next_page == source_state.MAX_PAGE + 1 and row.last_new_count == 5 and row.last_seen_count == 9


async def test_nothing_moves_on_a_failed_run_a_test_run_a_second_take_or_a_result_with_no_source_results_and_a_late_result_counts_once(db_session, studio):
    await turn_on(db_session)
    db_session.add(source("s", total_pages=9, next_page=2))
    await db_session.commit()
    good = result(read("s", [2], 5))

    failed = await started(db_session)
    await runs.finish(db_session, failed, status="failed", output=good, error="Studio marked it failed", now=NOW)
    test = await started(db_session, mock_run=True)
    await runs.finish(db_session, test, status="succeeded", output=good, error=None, now=NOW)
    missing = await started(db_session)
    await runs.finish(db_session, missing, status="succeeded", output=output([]), error=None, now=NOW)
    assert (await state_of(db_session, "s")).next_page == 2 and missing.counts["source_results_missing"] is True

    late = await started(db_session)
    late.status = "no_result"  # the CRM had given up on it; its result comes in afterwards
    await runs.finish(db_session, late, status="succeeded", output=good, error=None, now=NOW + timedelta(hours=4))
    assert (await state_of(db_session, "s")).next_page == 3
    await runs.finish(db_session, late, status="succeeded", output=good, error=None, now=NOW + timedelta(hours=5))  # a second take of the same run
    assert (await state_of(db_session, "s")).next_page == 3
    other = await started(db_session)
    next_read = result(read("s", [3], 5))
    await source_state.apply_results(db_session, other, next_read, NOW)
    await source_state.apply_results(db_session, other, result(read("s", [4], 5)), NOW)  # the same run applied twice (last_run_id): the second does nothing
    assert (await state_of(db_session, "s")).next_page == 4


async def test_with_the_switch_off_a_result_moves_nothing(db_session, studio):
    db_session.add(source("s"))
    await db_session.commit()
    await run_through(db_session, studio, "M1", result=result(read("s", [1], 5)))
    assert (await state_of(db_session, "s")).last_mined_at is None


# --- the admin's list ------------------------------------------------------------------------------------------------------


async def admins(session) -> tuple[Actor, Actor]:
    admin = Actor(user_id=await make_user(session, role="admin"), email="a@beacon.li", name="A", role="admin")
    rep = Actor(user_id=await make_user(session, role="ae"), email="r@beacon.li", name="R", role="ae")
    return admin, rep


async def test_the_list_is_for_admins_and_filters_and_pages(db_session):
    admin, rep = await admins(db_session)
    db_session.add_all([source("g2_a", channel="g2_gartner"), source("conf_a", channel="conference", motion="M2", enabled=False), source("conf_b", channel="conference", exhausted=True)])
    await db_session.commit()
    with pytest.raises(Forbidden):
        await sources_api.list_sources(db_session, rep, None, None, None, None, None, 50, 0)
    page = await sources_api.list_sources(db_session, admin, None, "conference", None, None, None, 1, 0)
    assert page.total == 2 and len(page.items) == 1
    assert [item.source_id for item in (await sources_api.list_sources(db_session, admin, "M2", None, False, None, None, 50, 0)).items] == ["conf_a"]
    assert [item.source_id for item in (await sources_api.list_sources(db_session, admin, None, None, None, True, "conf", 50, 0)).items] == ["conf_b"]


async def test_adding_checks_the_fields_and_changing_the_address_restarts_a_source_only_when_confirmed(db_session):
    admin, _ = await admins(db_session)
    made = await sources_api.add_source(sources_api.SourceCreate(source_id="tsia_x", channel="conference", motion="M1", name="TSIA", url_or_query="https://tsia.example/sponsors"), db_session, admin)
    assert made.enabled is False and made.next_page == 1  # added off
    for bad in (dict(source_id="Bad Id"), dict(channel="nope"), dict(motion="M9"), dict(url_or_query="x" * 501), dict(params={"k": "y" * 2000})):
        with pytest.raises(Unprocessable):
            await sources_api.add_source(sources_api.SourceCreate(**{"source_id": "ok_id", "channel": "feed", "motion": "M1", "url_or_query": "q", **bad}), db_session, admin)
    with pytest.raises(Conflict):
        await sources_api.add_source(sources_api.SourceCreate(source_id="tsia_x", channel="feed", motion="M1", url_or_query="q"), db_session, admin)

    row = await state_of(db_session, "tsia_x")
    row.next_page, row.last_mined_at, row.empty_streak = 3, NOW, 2
    await db_session.commit()
    changed = await sources_api.change_source("tsia_x", sources_api.SourcePatch(enabled=True, priority=7), db_session, admin)
    assert (changed.enabled, changed.priority, changed.next_page) == (True, 7, 3)  # on/off and priority don't touch the state
    with pytest.raises(Conflict):
        await sources_api.change_source("tsia_x", sources_api.SourcePatch(url_or_query="https://tsia.example/other"), db_session, admin)
    moved = await sources_api.change_source("tsia_x", sources_api.SourcePatch(url_or_query="https://tsia.example/other", confirm_reset=True), db_session, admin)
    assert (moved.url_or_query, moved.next_page, moved.empty_streak, moved.last_mined_at) == ("https://tsia.example/other", 1, 0, None)

    row = await state_of(db_session, "tsia_x")
    row.next_page, row.exhausted, row.error_streak = 4, True, 2
    await db_session.commit()
    again = await sources_api.reset_source("tsia_x", db_session, admin)
    assert (again.next_page, again.exhausted, again.error_streak, again.url_or_query) == (1, False, 0, "https://tsia.example/other")
    assert not hasattr(sources_api, "delete_source")  # no delete in the first release


async def test_the_switch_and_the_sizes_are_shown_and_only_an_admin_changes_the_switch(db_session):
    admin, rep = await admins(db_session)
    db_session.add_all([source("a"), source("b"), source("c", motion="M2")])
    await db_session.commit()
    shown = await sources_api.overview(db_session, admin)
    assert shown.send_state is False and {size.motion: size.rows_sent for size in shown.sizes} == {"M1": 2, "M2": 1, "M3": 0, "M4": 0}
    assert shown.limits == {"max_rows": 40, "byte_budget": 16384} and all(size.bytes_sent <= 16384 for size in shown.sizes)
    with pytest.raises(Forbidden):
        await sources_api.set_send_state(sources_api.SendChange(on=True), db_session, rep)
    assert (await sources_api.set_send_state(sources_api.SendChange(on=True), db_session, admin)).send_state is True


async def test_every_channel_gets_its_turn_so_conferences_cannot_use_up_the_budget(db_session):
    """The 11 Nov shape: ~140 never-read M1 rows over 8 channels, ties on last read and priority; the old order sent 24 conferences and 4 page lists only."""
    sizes = {"conference": 50, "page_list": 20, "g2_gartner": 20, "hiring": 10, "marketplace": 15, "lookalike": 10, "tech_list": 8, "feed": 8}
    long_note = {"verified": "checked 10 Nov 2026 by curl from the Studio host (200); proven in test runs " * 2, "organiser": "x" * 120}
    db_session.add_all([source(f"{channel}_{index:03d}", channel=channel, priority=90 if channel in ("feed", "tech_list") else 10, name=f"{channel} {index} " + "n" * 60, params=long_note, url_or_query=f"https://example.com/{channel}/{index}/" + "u" * 100)
                        for channel, count in sizes.items() for index in range(count)])  # fmt: skip
    await db_session.commit()
    rows = await source_state.payload_rows(db_session, "M1", TODAY)
    mix: dict[str, int] = {}
    for row in rows:
        mix[row["channel"]] = mix.get(row["channel"], 0) + 1
    assert set(mix) == set(sizes) and min(mix.values()) >= 3 and max(mix.values()) - min(mix.values()) <= 1
    assert len(json.dumps(rows)) <= source_state.BYTE_BUDGET and all("verified" not in row["params"] and row["params"]["organiser"] for row in rows)
    # Within a channel the longest-unread goes first: after one is read it goes to the back of its own channel's line.
    first = next(row["source_id"] for row in rows if row["channel"] == "hiring")
    assert first == "hiring_000"
    mined = await state_of(db_session, "hiring_000")
    mined.last_mined_at = NOW
    await db_session.commit()
    assert "hiring_000" not in [row["source_id"] for row in await source_state.payload_rows(db_session, "M1", TODAY)][: len(sizes) * 2]


async def test_the_first_four_rows_are_four_different_channels_and_the_ones_read_today_go_back_tomorrow_and_params_are_objects(db_session):
    """Studio's planner takes only the first four sources of a run (11 Nov)."""
    names = ("conference", "page_list", "g2_gartner", "hiring", "marketplace", "lookalike", "tech_list", "feed")
    db_session.add_all([source(f"{channel}_{index}", channel=channel, params={"include_domains": ["a.com"], "page_size": 20}) for channel in names for index in range(6)])
    db_session.add(source("jsonstr", channel="yc", params={}))
    await db_session.commit()
    today_rows = await source_state.payload_rows(db_session, "M1", TODAY)
    assert [row["channel"] for row in today_rows[:4]] == ["g2_gartner", "hiring", "marketplace", "lookalike"]
    assert all(isinstance(row["params"], dict) for row in today_rows) and isinstance(json.loads(json.dumps(today_rows))[0]["params"], dict)
    # Those four were read today: tomorrow the next four lead, and the first four are behind them (never-read yc stays ahead of read ones).
    for row in today_rows[:4]:
        (await state_of(db_session, row["source_id"])).last_mined_at = NOW
    await db_session.commit()
    tomorrow = [row["channel"] for row in await source_state.payload_rows(db_session, "M1", TODAY + timedelta(days=1))]
    assert set(tomorrow[:4]) <= {"conference", "page_list", "tech_list", "feed", "yc"} and len(set(tomorrow[:4])) == 4 and {"g2_gartner", "hiring"} <= set(tomorrow)


def test_a_params_string_is_still_sent_as_an_object():
    sent = source_state.row_for_run(source("s", params='{"days": 7}'))  # type: ignore[arg-type]
    assert sent["params"] == {"days": 7}


async def test_the_budget_is_measured_on_the_list_exactly_as_the_request_sends_it(db_session):
    """11 Nov: 37 rows were 16,417 bytes by json.dumps (", " between rows, which httpx's json= sends) against a budget of 16,384: the old count allowed 1 byte a row for the separator, not 2."""
    db_session.add_all([source(f"s_{index:03d}", channel=("g2_gartner", "hiring", "marketplace", "conference")[index % 4], name="n" * 83, params={"note": "y" * 120}) for index in range(120)])
    await db_session.commit()
    rows = await source_state.payload_rows(db_session, "M1", TODAY)
    body = json.dumps(rows, default=str)
    assert len(body.encode()) <= source_state.BYTE_BUDGET and len(body.encode()) > source_state.BYTE_BUDGET - 700 and len(rows) < source_state.MAX_ROWS
