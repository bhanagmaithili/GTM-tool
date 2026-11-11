"""The seeding tool for sourcing_sources: every row checked, nothing invented, new rows added off, state never touched."""
from __future__ import annotations

import csv
import json
from datetime import datetime

import pytest
from sqlalchemy import select

from gtm.modules.sourcing.source_models import SourcingSourceRecord
from gtm.tools import seed_sourcing_sources as seed

pytestmark = pytest.mark.asyncio
HEAD = ["source_id", "channel", "motion", "name", "geo", "date", "url_or_query", "params", "status"]


def write(path, *rows: list[str]) -> str:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(HEAD)
        out.writerows(rows)
    return str(path)


def good(source_id: str = "csc_x", **over: str) -> list[str]:
    values = {"source_id": source_id, "channel": "conference", "motion": "M1", "name": "CCO Summit X", "geo": "Austin US", "date": "2026-11-17", "url_or_query": "https://events.example.com/partners", "params": '{"organiser":"CSC"}', "status": "verified 200 10 Nov", **over}
    return [values[name] for name in HEAD]


def test_a_good_row_is_read_with_its_date_and_verified_note_in_the_params(tmp_path):
    row = seed.read_rows(write(tmp_path / "a.csv", good()))[0]
    assert not row.problems and row.motion == "M1" and row.params == {"organiser": "CSC", "date": "2026-11-17", "verified": "verified 200 10 Nov"}


def test_a_row_is_refused_not_repaired(tmp_path):
    path = write(
        tmp_path / "b.csv", good("Bad Id"), good("ok_1", channel="newsletter"), good("ok_2", motion="M9"), good("ok_3", status=""), good("ok_4", url_or_query="x" * 501), good("ok_5", name=""),
        good("ok_6", params="[1]"), good("ok_7", params=json.dumps({"k": "y" * 2000})), good("dup"), good("dup"),
    )  # fmt: skip
    rows = seed.read_rows(path)
    problems = [" ".join(row.problems) for row in rows]
    assert "source_id" in problems[0] and "channel" in problems[1] and "motion" in problems[2] and "no status" in problems[3] and "characters" in problems[4]
    assert "no name" in problems[5] and "JSON object" in problems[6] and "bytes" in problems[7] and not problems[8] and "same source_id as line 10" in problems[9]


def test_several_motions_make_one_row_for_the_first_and_say_so(tmp_path):
    row = seed.read_rows(write(tmp_path / "c.csv", good(motion="M3/M1")))[0]
    assert row.motion == "M3" and row.params["motions"] == ["M3", "M1"] and "several motions" in row.notes[0]


def test_a_file_missing_a_column_is_refused(tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("source_id,channel\nx,conference\n")
    with pytest.raises(SystemExit):
        seed.read_rows(str(path))


async def test_the_dry_run_says_new_changed_unchanged_and_refused_and_apply_adds_rows_off_and_keeps_state(db_session, tmp_path):
    existing = SourcingSourceRecord(source_id="old", channel="conference", motion="M1", name="Old", url_or_query="https://events.example.com/old", geo="Austin US", params={"organiser": "CSC", "date": "2026-11-17", "verified": "verified 200 10 Nov"}, enabled=True, next_page=4, last_mined_at=datetime(2026, 11, 9), empty_streak=1)
    moved = SourcingSourceRecord(source_id="moved", channel="conference", motion="M1", name="Moved", url_or_query="https://events.example.com/before", enabled=True, next_page=3, last_mined_at=datetime(2026, 11, 9))
    db_session.add_all([existing, moved])
    await db_session.commit()
    path = write(tmp_path / "e.csv", good("fresh"), good("old", name="Old", url_or_query="https://events.example.com/old"), good("moved", name="Moved renamed", url_or_query="https://events.example.com/after"), good("Bad Id"))
    rows = seed.read_rows(path)
    await seed.decide(db_session, rows)
    assert [row.action for row in rows] == ["new", "unchanged", "changed", "refused"] and "starts again from page 1" in rows[2].notes[0]
    assert (await db_session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == "fresh"))) is None  # a dry run writes nothing

    await seed.apply(db_session, rows)
    await db_session.commit()
    fresh = await db_session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == "fresh"))
    assert fresh.enabled is False and fresh.next_page == 1 and fresh.params["verified"] == "verified 200 10 Nov"
    old = await db_session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == "old"))
    assert (old.enabled, old.next_page, old.empty_streak) == (True, 4, 1)  # untouched
    changed = await db_session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == "moved"))
    await db_session.refresh(changed)
    assert (changed.name, changed.enabled, changed.next_page, changed.last_mined_at) == ("Moved renamed", True, 1, None)  # enabled stays, the new address starts over
    assert (await db_session.scalar(select(SourcingSourceRecord).where(SourcingSourceRecord.source_id == "Bad Id"))) is None
    lines = seed.report(rows, offline=False, applied=True)
    assert "4 rows in the file (done): 1 changed, 1 new, 1 refused, 1 unchanged" in lines[0]


def test_the_real_conference_file_passes_every_check():
    import os

    path = "/data/handover/sourcing-conferences-seed.csv"
    if not os.path.exists(path):
        pytest.skip("the file is only on the VM")
    rows = seed.read_rows(path)
    assert len(rows) == 46 and not [row for row in rows if row.problems]


async def test_the_partner_side_is_parked_and_enable_switches_the_rest_on_except_the_ids_kept_off(db_session, tmp_path):
    from gtm.modules.sourcing.source_models import SourcingSourceRecord as Source

    db_session.add(Source(source_id="had", channel="conference", motion="M1", name="Had", url_or_query="https://events.example.com/had", params={"verified": "verified 200 10 Nov"}, enabled=False, next_page=3))
    await db_session.commit()
    path = write(tmp_path / "f.csv", good("a_row"), good("partner_row", motion="M3"), good("kept_off"), good("had", name="Had", url_or_query="https://events.example.com/had", params='{"verified": "verified 200 10 Nov"}', date=""))
    rows = seed.read_rows(path)
    seed.park(rows, {"M3"})
    seed.mark_enabled(rows, {"kept_off"})
    await seed.decide(db_session, rows)
    assert [(row.source_id, row.action, row.enable) for row in rows] == [("a_row", "new", True), ("partner_row", "parked", False), ("kept_off", "new", False), ("had", "changed", True)]
    await seed.apply(db_session, rows)
    await db_session.commit()
    got = {row.source_id: row for row in (await db_session.scalars(select(Source))).all()}
    assert "partner_row" not in got and got["a_row"].enabled is True and got["kept_off"].enabled is False
    assert got["had"].enabled is True and got["had"].next_page == 3  # switched on, state kept
    assert "1 parked" in seed.report(rows, offline=False, applied=True)[0]


def test_priority_is_read_as_a_whole_number_and_a_bad_one_refuses_the_row(tmp_path):
    path = tmp_path / "p.csv"
    path.write_text("source_id,channel,motion,name,url_or_query,priority,status\nrow_a,page_list,M1,A,https://a.example.com,90,ok\nrow_b,page_list,M1,B,https://b.example.com,,ok\nrow_c,page_list,M1,C,https://c.example.com,soon,ok\n")
    a, b, c = seed.read_rows(str(path))
    assert (a.priority, b.priority) == (90, seed.DEFAULT_PRIORITY) and not a.problems and c.problems == ["priority is not a whole number from 1 to 1000"]
