"""The read-only dry run of the marketing leads still waiting for a first touch: rows, verdicts, the unassigned section, the summary and the files."""
from __future__ import annotations

import csv
import uuid
from datetime import timedelta
from types import SimpleNamespace

from gtm.platform.types import utc_now_naive
from gtm.tools import marketing_backlog_dry_run as tool
from tests.gtm.factories import add_activity, make_account, make_prospect, make_user

NOW = utc_now_naive()


def _lead(sdr=None, owner=None, touched=None, shared=False, name="Acme"):
    return SimpleNamespace(id=uuid.uuid4(), name=name, channel="google_ads", added_at=NOW, sdr_id=sdr, owner_id=owner, first_touch_at=touched, shared=shared)


def _check(person, ok, reason=None, blockers=()):
    return SimpleNamespace(prospect_id=person.id, ok=ok, reason=reason, blockers=list(blockers), also=[], note=None)


def test_rows_carry_the_verdict_and_reason_and_an_unassigned_lead_gets_none():
    sdr = uuid.uuid4()
    mine, loose, done = _lead(sdr=sdr), _lead(), _lead(sdr=sdr, touched=NOW)
    ana, bob = tool.Person(uuid.uuid4(), mine.id, "Ana", email="a@x.example"), tool.Person(uuid.uuid4(), mine.id, "Bob")
    cat = tool.Person(uuid.uuid4(), loose.id, "Cat")
    verdicts = {ana.id: _check(ana, True), bob.id: _check(bob, False, "In cool-down until 01 Dec: they were emailed recently.", ["cooldown", "teammate"]), cat.id: _check(cat, True)}

    rows = tool.build_rows([mine, loose, done], {mine.id: "acme.example"}, {mine.id: [ana, bob], loose.id: [cat], done.id: [ana]}, verdicts, {sdr: "Sam"}, str.title)

    assert [(r.prospect, r.verdict, r.sdr_or_owner, r.section) for r in rows] == [
        ("Ana", "ok", "Sam", "Assigned"), ("Bob", "held", "Sam", "Assigned"), ("Cat", tool.NEEDS_SDR, tool.UNASSIGNED, "Unassigned"),
    ]  # fmt: skip
    held = rows[1]
    assert (held.reason, held.blockers, held.first_touch, held.channel, held.domain) == ("In cool-down until 01 Dec: they were emailed recently.", "cooldown, teammate", "none", "Google_Ads", "acme.example")
    assert rows[2].reason == ""  # an unassigned lead is never judged


def test_an_account_with_no_prospect_is_one_row_and_an_owner_without_an_sdr_still_sends():
    ae = uuid.uuid4()
    rows = tool.build_rows([_lead(owner=ae), _lead()], {}, {}, {}, {ae: "Ada"})
    assert [(r.verdict, r.sdr_or_owner) for r in rows] == [(tool.NO_PROSPECT, "Ada"), (tool.NEEDS_SDR, tool.UNASSIGNED)]


def test_the_summary_counts_by_verdict_reason_sdr_and_channel(tmp_path):
    sdr = uuid.uuid4()
    lead = _lead(sdr=sdr)
    people = [tool.Person(uuid.uuid4(), lead.id, name) for name in "abc"]
    verdicts = {people[0].id: _check(people[0], True), people[1].id: _check(people[1], False, "Do not contact.", ["do_not_contact"]), people[2].id: _check(people[2], False, "Do not contact.", ["do_not_contact"])}
    rows = tool.build_rows([lead, _lead(name="Other")], {}, {lead.id: people}, verdicts, {sdr: "Sam"})

    summary = tool.summarise(rows)

    assert summary["by_verdict"] == {"ok": 1, "held": 2, tool.NEEDS_SDR: 1}
    assert summary["by_reason"] == {"ok": 1, "held: Do not contact.": 2}
    assert (summary["by_sdr"], summary["by_blocker"], summary["accounts"]) == ({"Sam": 3, tool.UNASSIGNED: 1}, {"do_not_contact": 2}, 2)
    assert summary["by_channel"] == {"google_ads": 4}
    tool.write_csv(rows, str(tmp_path / "out.csv"))
    with open(tmp_path / "out.csv", newline="") as handle:
        read = list(csv.DictReader(handle))
    assert [r["section"] for r in read] == ["Assigned"] * 3 + ["Unassigned"] and list(read[0]) == tool.COLUMNS
    if tool.write_xlsx(rows, summary, str(tmp_path / "out.xlsx")):
        from openpyxl import load_workbook

        assert load_workbook(tmp_path / "out.xlsx").sheetnames == ["Summary", "Assigned", "Unassigned"]


async def test_collect_reads_the_cohort_and_judges_each_prospect_as_their_sdr(db_session):
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    added = NOW - timedelta(days=3)
    waiting = await make_account(db_session, name="Waiting", lead_origin="marketing", marketing_channel="google_ads", marketing_added_at=added, sdr_id=sdr)
    person = await make_prospect(db_session, waiting, first_name="Wes", last_name="Wait", lead_origin="marketing", email="wes@waiting.example", title="VP Services")
    loose = await make_account(db_session, name="Loose", lead_origin="marketing", marketing_added_at=added)
    await make_prospect(db_session, loose, lead_origin="marketing")
    touched = await make_account(db_session, name="Touched", lead_origin="marketing", marketing_added_at=added, sdr_id=sdr)
    await add_activity(db_session, type="email", contact_id=await make_prospect(db_session, touched, lead_origin="marketing"), created_at=added + timedelta(hours=1))
    await make_account(db_session, name="Sales Only")

    rows = await tool.collect(db_session, 30)

    by_account = {r.account: r for r in rows}
    assert set(by_account) == {"Waiting", "Loose"}
    assert (by_account["Waiting"].prospect, by_account["Waiting"].sdr_or_owner, by_account["Waiting"].first_touch, by_account["Waiting"].verdict) == ("Wes Wait", "Sam SDR", "none", tool.OK)
    assert (by_account["Loose"].verdict, by_account["Loose"].sdr_or_owner) == (tool.NEEDS_SDR, tool.UNASSIGNED)
    assert person


def test_compare_reports_accounts_missing_on_either_side():
    rows = tool.build_rows([_lead(name="Dojo"), _lead(name="Medallia")], {}, {}, {}, {})
    assert tool.compare(rows, ["dojo ", "Medallia"])["matches"]
    found = tool.compare(rows, ["Dojo", "Gainsight"])
    assert (found["matches"], found["only_in_tool"], found["only_in_xlsx"]) == (False, ["Medallia"], ["Gainsight"])
