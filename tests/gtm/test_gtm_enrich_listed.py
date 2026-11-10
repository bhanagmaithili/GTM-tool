"""The tool that enriches a list of people in batches (Rakesh, 10 Nov: "run for the 174"): the plan, the batches it queues, and what Apollo then fills."""
from __future__ import annotations

import csv
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest

from gtm.modules.enrichment import hooks, providers
from gtm.modules.prospect_runs import batches
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.tools import enrich_listed_contacts as tool
from tests.gtm.factories import make_account, make_prospect

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 10, 18, 0)


async def people(session) -> dict[str, uuid.UUID]:
    company = await make_account(session, name="Acme", domain="acme.com")
    blank = dict(email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    found = {
        "vp_phone": await make_prospect(session, company, first_name="Vera", last_name="Vp", title="VP of Implementation", **blank),
        "junior_phone": await make_prospect(session, company, first_name="Jo", last_name="Junior", title="Analyst", **blank),
        "junior_linkedin": await make_prospect(session, company, first_name="Lin", last_name="Kedin", title="Analyst", **{**blank, "phone": "+15125550100"}),
        "complete": await make_prospect(session, company, first_name="Cora", last_name="Complete", title="VP", email="c@acme.com", linkedin_url="https://www.linkedin.com/in/c", phone="+15125550199", prospect_status="ready", do_not_contact=False),
        "dnc": await make_prospect(session, company, first_name="Dan", last_name="Dnc", title="VP", **{**blank, "do_not_contact": True}),
    }
    await session.commit()
    return found


async def test_the_plan_asks_each_person_for_what_their_step_needs_and_a_phone_only_for_director_and_above(db_session):
    found = await people(db_session)
    entries = [
        tool.Entry(found["vp_phone"], "phone"), tool.Entry(found["junior_phone"], "phone"), tool.Entry(found["junior_linkedin"], "LinkedIn"),
        tool.Entry(found["complete"], "phone"), tool.Entry(found["dnc"], "LinkedIn"), tool.Entry(uuid.uuid4(), "LinkedIn"),
    ]  # fmt: skip
    rows = {row.entry.contact_id: row for row in await tool.plan(db_session, entries, NOW)}

    vp = rows[found["vp_phone"]]
    assert (vp.verdict, vp.wanted, vp.studio, vp.apollo, vp.records, vp.credits) == ("asked", ["email", "phone"], ["email", "phone"], ["email", "phone"], 2, 6)
    junior = rows[found["junior_phone"]]  # a call step with no phone, below Director: no phone is asked, but a blank email still is
    assert (junior.wanted, junior.credits) == (["email"], 1) and "below Director" in junior.note
    linkedin = rows[found["junior_linkedin"]]
    assert linkedin.wanted == ["email", "linkedin_url"] and linkedin.credits == 1
    assert rows[found["complete"]].verdict.startswith("not asked")
    assert rows[found["dnc"]].verdict == "not asked: do not contact or rejected"
    assert [row.verdict for row in rows.values()][-1] == "not found (gone)"


async def test_a_plain_id_list_asks_for_every_blank_field_and_a_shortage_moves_phone_to_apollo_alone(db_session):
    found = await people(db_session)
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, tokens_now=3)
    row = (await tool.plan(db_session, [tool.Entry(found["vp_phone"])], NOW + timedelta(minutes=1)))[0]
    assert row.wanted == ["email", "linkedin_url", "phone"] and row.studio == ["email", "linkedin_url"] and row.apollo == ["email", "linkedin_url", "phone"]


async def test_the_summary_counts_batches_records_and_the_worst_case_and_the_batches_are_cut_by_account_and_size(db_session):
    found = await people(db_session)
    rows = await tool.plan(db_session, [tool.Entry(found["vp_phone"], "phone"), tool.Entry(found["junior_linkedin"], "LinkedIn"), tool.Entry(found["dnc"], "LinkedIn")], NOW)
    lines = tool.summary(rows, 25, await providers.load_settings(db_session))
    assert "3 people in the list; 2 would be asked, 1 not." in lines[0] and "worst case 7 credits" in lines[2]
    assert [len(batch) for batch in tool.chunks(rows * 20, 25)] == [25, 15] and tool.chunks(rows, 1)[0][0].verdict == "asked"


async def test_a_listed_batch_asks_studio_only_for_what_each_person_needs_and_apollo_fills_only_that_for_only_them(db_session):
    found = await people(db_session)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    rows = await tool.plan(db_session, [tool.Entry(found["vp_phone"], "phone"), tool.Entry(found["junior_linkedin"], "LinkedIn")], NOW)
    account = rows[0].company_id
    run = batches.queue(db_session, slot, [(account, batches.ENRICH)], NOW, job="listed_enrich", only_contacts=[str(found["vp_phone"]), str(found["junior_linkedin"])], wanted={str(row.entry.contact_id): row.wanted for row in rows})
    await db_session.commit()
    sent = await batches.build(db_session, run, NOW)
    asked = {item["contact_id"]: item["missing"] for item in sent["accounts"][0]["contacts"]}
    assert asked == {str(found["vp_phone"]): ["email", "phone"], str(found["junior_linkedin"]): ["email", "linkedin_url"]}

    # The Studio run ends having found nothing: Apollo is noted for the same people and the same fields, and nobody else.
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_fill_on=True)
    run.status, run.ended_at = "succeeded", NOW
    await hooks.after_run(db_session, run, NOW)
    assert run.counts[hooks.KEY]["people"] == {str(found["vp_phone"]): ["email", "phone"], str(found["junior_linkedin"]): ["email", "linkedin_url"]}


def test_the_list_can_be_a_csv_with_the_sheets_headers_or_plain_ids(tmp_path):
    one, two = uuid.uuid4(), uuid.uuid4()
    csv_path = tmp_path / "list.csv"
    with open(csv_path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["Bucket", "Contact id", tool.NEEDS])
        out.writerow(["Stuck now", one, "phone"])
        out.writerow(["Later", two, "phone"])
        out.writerow(["Stuck now", one, "phone"])
    assert [(e.contact_id, e.needs) for e in tool.read_list(str(csv_path))] == [(one, "phone")]
    ids = tmp_path / "ids.txt"
    ids.write_text(f"{one}\n\n{two}\n")
    assert [(e.contact_id, e.needs) for e in tool.read_list(str(ids))] == [(one, None), (two, None)]


@pytest.mark.parametrize(
    ("done", "accounts", "stops"),
    [
        ({"status": "succeeded", "error": None, "accounts_failed": {}, "apollo_calls": 20, "errors": 0, "mismatches": 3}, 10, False),
        ({"status": "failed", "error": "No result", "accounts_failed": {}, "apollo_calls": 0, "errors": 0, "mismatches": 0}, 10, True),
        ({"status": "succeeded", "error": None, "accounts_failed": {"a": "x", "b": "x", "c": "x", "d": "x"}, "apollo_calls": 0, "errors": 0, "mismatches": 0}, 10, True),
        ({"status": "succeeded", "error": None, "accounts_failed": {}, "apollo_calls": 20, "errors": 6, "mismatches": 0}, 10, True),
        ({"status": "succeeded", "error": None, "accounts_failed": {}, "apollo_calls": 10, "errors": 3, "mismatches": 0}, 10, True),
        ({"status": "succeeded", "error": None, "accounts_failed": {}, "apollo_calls": 10, "errors": 0, "mismatches": 5}, 10, True),
    ],
)
def test_the_tool_stops_on_a_failed_run_failed_accounts_apollo_errors_or_a_wave_of_wrong_people(done, accounts, stops):
    assert (tool.stop_reason(done, accounts) is not None) is stops
