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

        assert load_workbook(tmp_path / "out.xlsx").sheetnames == ["Summary", "Assigned", "Shared (ownership rule)", "Unassigned"]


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
    ae = await make_user(db_session, role="ae", name="Alex AE")
    shared = await make_account(db_session, name="Shared Co", assigned_to_id=ae, marketing_shared_at=added, marketing_added_at=added, marketing_sdr_id=sdr)
    await make_prospect(db_session, shared, lead_origin="marketing", email="s@shared.example")
    await make_prospect(db_session, shared, first_name="Sales", last_name="Person")
    await add_activity(db_session, type="call", contact_id=person, created_at=added - timedelta(days=5))
    await add_activity(db_session, type="email", contact_id=person, created_at=added - timedelta(days=2), source="gmail_sync")

    rows = await tool.collect(db_session, 30)

    by_account = {r.account: r for r in rows}
    assert set(by_account) == {"Waiting", "Loose", "Shared Co"}
    assert (by_account["Shared Co"].section, by_account["Shared Co"].account_owner_ae, by_account["Shared Co"].marketing_sdr) == (tool.SHARED, "Alex AE", "Sam SDR")
    assert len([r for r in rows if r.account == "Shared Co"]) == 1  # only its marketing prospect
    waiting_row = by_account["Waiting"]
    assert waiting_row.touches_before_added.startswith("call 1") and waiting_row.touches_before_added.count("email 1") == 1 and waiting_row.emails_filed_by_sync == 1
    assert waiting_row.sender_mailbox == "none connected"
    assert (by_account["Waiting"].prospect, by_account["Waiting"].sdr_or_owner, by_account["Waiting"].first_touch, by_account["Waiting"].verdict) == ("Wes Wait", "Sam SDR", "none", tool.OK)
    assert (by_account["Loose"].verdict, by_account["Loose"].sdr_or_owner) == (tool.NEEDS_SDR, tool.UNASSIGNED)
    assert person


def test_compare_reports_accounts_missing_on_either_side():
    rows = tool.build_rows([_lead(name="Dojo"), _lead(name="Medallia")], {}, {}, {}, {})
    assert tool.compare(rows, ["dojo ", "Medallia"])["matches"]
    found = tool.compare(rows, ["Dojo", "Gainsight"])
    assert (found["matches"], found["only_in_tool"], found["only_in_xlsx"]) == (False, ["Medallia"], ["Gainsight"])


def _touch(company, kind, days, source=None):
    return company, kind, NOW - timedelta(days=days), source


def test_touch_evidence_counts_before_and_after_added_and_synced_mail_and_the_mailbox():
    lead = _lead(sdr=uuid.uuid4(), name="Dojo")
    lead.added_at = NOW - timedelta(days=10)
    proof = tool.evidence_of([_touch(lead.id, "call", 20), _touch(lead.id, "call", 15), _touch(lead.id, "email", 3, "gmail_sync"), _touch(uuid.uuid4(), "call", 1)], {lead.id: lead.added_at})
    ana = tool.Person(uuid.uuid4(), lead.id, "Ana")
    [row] = tool.build_rows([lead], {}, {lead.id: [ana]}, {ana.id: _check(ana, True)}, {lead.sdr_id: "Sam"}, evidence=proof, mailboxes={lead.sdr_id: "none connected"})
    assert row.touches_before_added.startswith("call 2 (latest") and row.touches_after_added.startswith("email 1") and (row.emails_filed_by_sync, row.sender_mailbox) == (1, "none connected")
    assert tool.mailbox_state(None) == "none connected" and tool.mailbox_state(SimpleNamespace(is_active=True, last_error="x", last_sync_epoch=1)) == "connected, sync error"
    assert tool.mailbox_state(SimpleNamespace(is_active=True, last_error=None, last_sync_epoch=1_700_000_000)).startswith("connected, syncing, last sync 2023")
    assert tool.summarise([row])["accounts_with_touch_before_added"] == 1


def test_the_qualifier_payload_lists_domains_and_sets_the_rest_apart_and_verdicts_merge_into_rows(tmp_path):
    sdr = uuid.uuid4()
    with_domain, without = _lead(sdr=sdr, name="Dojo"), _lead(sdr=sdr, name="Nodomain")
    ana = tool.Person(uuid.uuid4(), with_domain.id, "Ana", title="VP CS")
    verdicts = tmp_path / "v.json"
    verdicts.write_text('{"accounts": [{"domain": "https://www.Dojo.example/", "verdict": "target", "reason": "fits", "tier": "A"}], "others": []}')
    rows = tool.build_rows([with_domain, without], {with_domain.id: "dojo.example"}, {with_domain.id: [ana]}, {ana.id: _check(ana, True)}, {sdr: "Sam"}, studio=tool.read_verdicts(str(verdicts)))

    payload = tool.qualifier_payload(rows)

    assert payload["run_type"] == "qualify" and [a["domain"] for a in payload["accounts"]] == ["dojo.example"]
    assert payload["accounts"][0]["signals"] == ["origin: marketing", "channel: google_ads", "title: VP CS"]
    assert [c["company_name"] for c in payload["cannot_be_qualified"]] == ["Nodomain"]
    assert (rows[0].studio_verdict, rows[0].studio_tier, rows[1].studio_verdict) == ("Target", "A", "")
    assert tool.summarise(rows)["studio_by_enrol"] == {"Target / ok": 1, "not qualified / no prospect on the account": 1}
    csv_path = tmp_path / "v.csv"
    csv_path.write_text("domain,verdict,reason,tier\ndojo.example,Non-target,no,\n")
    assert tool.read_verdicts(str(csv_path))["dojo.example"]["verdict"] == "Non-target"


def test_shared_accounts_have_their_own_section_with_owner_marketing_pair_and_the_rules_verdict(tmp_path):
    ae, msdr, mae = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    shared = _lead(sdr=msdr, owner=mae, shared=True, name="Medallia")
    plain = _lead(sdr=msdr, name="Dojo")
    ana, bo = tool.Person(uuid.uuid4(), shared.id, "Ana"), tool.Person(uuid.uuid4(), plain.id, "Bo")
    held = _check(ana, False, "Only their AE or SDR, or an admin, can add them.", ["x"])
    rows = tool.build_rows([shared, plain], {}, {shared.id: [ana], plain.id: [bo]}, {ana.id: held, bo.id: _check(bo, True)}, {ae: "Alex AE", msdr: "Sam", mae: "Mia"}, account_owners={shared.id: ae})
    by = {r.account: r for r in rows}
    assert by["Medallia"].section == tool.SHARED and by["Dojo"].section == "Assigned"
    assert (by["Medallia"].account_owner_ae, by["Medallia"].marketing_sdr, by["Medallia"].marketing_ae, by["Medallia"].verdict, by["Medallia"].reason) == ("Alex AE", "Sam", "Mia", "held", held.reason)
    summary = tool.summarise(rows)
    assert summary["accounts_by_section"] == {"Assigned": 1, tool.SHARED: 1}
    tool.write_csv(rows, str(tmp_path / "o.csv"))
    if tool.write_xlsx(rows, summary, str(tmp_path / "o.xlsx")):
        from openpyxl import load_workbook

        assert load_workbook(tmp_path / "o.xlsx").sheetnames == ["Summary", "Assigned", "Shared (ownership rule)", "Unassigned"]
