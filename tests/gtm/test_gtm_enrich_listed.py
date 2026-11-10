"""The tool that enriches a list of people in batches (Rakesh, 10 Nov: "run for the 174"): the plan, the batches it queues, and what Apollo then fills."""
from __future__ import annotations

import csv
import uuid
from datetime import datetime, timedelta

import pytest

from gtm.modules.enrichment import hooks, providers
from gtm.modules.prospect_runs import batches
from gtm.modules.sourcing.models import StudioJobSlotRecord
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
        tool.Entry(found["vp_phone"], ["phone"]), tool.Entry(found["junior_phone"], ["phone"]), tool.Entry(found["junior_linkedin"], ["LinkedIn"]),
        tool.Entry(found["complete"], ["phone"]), tool.Entry(found["dnc"], ["LinkedIn"]), tool.Entry(uuid.uuid4(), ["LinkedIn"]),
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
    rows = await tool.plan(db_session, [tool.Entry(found["vp_phone"], ["phone"]), tool.Entry(found["junior_linkedin"], ["LinkedIn"]), tool.Entry(found["dnc"], ["LinkedIn"])], NOW)
    lines = tool.summary(rows, 25, await providers.load_settings(db_session))
    assert "3 people in the list; 2 would be asked, 1 not." in lines[0] and "worst case 7 credits" in lines[2]
    assert [len(batch) for batch in tool.chunks(rows * 20, 25)] == [25, 15] and tool.chunks(rows, 1)[0][0].verdict == "asked"


async def test_a_listed_batch_asks_studio_only_for_what_each_person_needs_and_apollo_fills_only_that_for_only_them(db_session):
    found = await people(db_session)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    rows = await tool.plan(db_session, [tool.Entry(found["vp_phone"], ["phone"]), tool.Entry(found["junior_linkedin"], ["LinkedIn"])], NOW)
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
    assert [(e.contact_id, e.needs) for e in tool.read_list(str(csv_path))] == [(one, ["phone"])]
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


async def test_data_snapshot_json_is_read_and_the_below_director_phone_people_are_counted_and_left_without_a_phone(db_session, tmp_path):
    import json

    found = await people(db_session)
    snapshot = tmp_path / "stuck.json"
    snapshot.write_text(json.dumps({"people": [{"contact_id": str(found["vp_phone"]), "field_needed": ["phone"]}, {"contact_id": str(found["junior_phone"]), "field_needed": ["phone"]}, {"contact_id": str(found["junior_linkedin"]), "field_needed": ["linkedin_url"]}]}))
    entries = tool.read_list(str(snapshot))
    assert [(e.contact_id, e.needs) for e in entries][:2] == [(found["vp_phone"], ["phone"]), (found["junior_phone"], ["phone"])]
    rows = await tool.plan(db_session, entries, NOW)
    lines = tool.summary(rows, 25, await providers.load_settings(db_session))
    assert any(line.startswith("Phone steps below Director and above: 1 people") for line in lines)


async def test_the_undo_puts_back_only_what_a_provider_wrote_and_leaves_a_persons_own_change(db_session, tmp_path, monkeypatch):
    import json

    from gtm.tools import undo_listed_contacts as undo

    found = await people(db_session)
    filled, typed = found["vp_phone"], found["junior_phone"]
    await providers.apollo_fill(db_session, filled, {"email"}, NOW, source=_Home(), force=True)
    await providers.apollo_fill(db_session, typed, {"email"}, NOW, source=_Home(), force=True)
    from gtm.modules.prospects.models import ProspectRecord as Prospect

    own = await db_session.get(Prospect, typed)
    own.email, own.enrichment_data = "mine@acme.com", {"_provenance": {"email": {"source": "manual", "at": NOW.isoformat()}}}
    await db_session.commit()
    db_session.expire_all()
    journal = tmp_path / "j.jsonl"
    prior = {str(i): {"email": None, "linkedin_url": None, "phone": None, "wanted": ["email"]} for i in (filled, typed)}
    journal.write_text(json.dumps({"event": "prior", "batch": 1, "contacts": prior}) + "\n")

    class Factory:
        def __call__(self):
            class Context:
                async def __aenter__(self_c):
                    return db_session

                async def __aexit__(self_c, *exc):
                    return None

            return Context()

    monkeypatch.setattr(undo, "get_session_factory", lambda: Factory())
    dry = await undo.run(str(journal), apply_it=False)
    assert any("would put back email" in line and str(filled) in line for line in dry) and any("left alone" in line and str(typed) in line for line in dry)
    await undo.run(str(journal), apply_it=True)
    from gtm.modules.prospects.models import ProspectRecord

    mine, theirs = await db_session.get(ProspectRecord, typed), await db_session.get(ProspectRecord, filled)
    await db_session.refresh(mine)
    await db_session.refresh(theirs)
    assert mine.email == "mine@acme.com" and theirs.email is None


class _Home:
    name = "apollo"
    is_demo = False

    async def enrich_person(self, **kwargs):
        from gtm.modules.prospects.commands import PersonFacts

        return PersonFacts(first_name=kwargs["first_name"], last_name=kwargs["last_name"], email=f"{kwargs['first_name'].lower()}.{kwargs['last_name'].lower()}@acme.com", provider_id="x")



async def test_with_the_option_a_listed_person_below_director_is_asked_for_a_phone_and_nothing_else_leaks(db_session):
    found = await people(db_session)
    entries = [tool.Entry(found["vp_phone"], ["phone"]), tool.Entry(found["junior_phone"], ["phone"]), tool.Entry(found["junior_linkedin"], ["LinkedIn"])]

    without = {row.entry.contact_id: row for row in await tool.plan(db_session, entries, NOW)}
    assert "phone" not in without[found["junior_phone"]].wanted and not without[found["junior_phone"]].phone_listed

    with_it = {row.entry.contact_id: row for row in await tool.plan(db_session, entries, NOW, phone_for_listed=True)}
    junior = with_it[found["junior_phone"]]
    assert (junior.wanted, junior.studio, junior.apollo, junior.credits, junior.phone_listed) == (["email", "phone"], ["email", "phone"], ["email", "phone"], 6, True)
    assert junior.note == "listed by Rakesh: a phone is asked although below Director"
    # A person whose step needs LinkedIn does not get a phone because of the option.
    assert "phone" not in with_it[found["junior_linkedin"]].wanted and not with_it[found["junior_linkedin"]].phone_listed
    lines = tool.summary(list(with_it.values()), 25, await providers.load_settings(db_session))
    assert any("listed by Rakesh (--phone-for-listed): 1 people, worst case 5 Apollo credits" in line for line in lines)

    # The run asks Studio for that phone for that person only, and Apollo is noted for it too; the same person in a run without the mark gets none.
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    rows = list(with_it.values())
    wanted = {str(row.entry.contact_id): row.wanted for row in rows}
    marked = batches.queue(db_session, slot, [(rows[0].company_id, batches.ENRICH)], NOW, job="listed_enrich", only_contacts=list(wanted), wanted=wanted, phone_listed=[str(found["junior_phone"])])
    plain = batches.queue(db_session, slot, [(rows[0].company_id, batches.ENRICH)], NOW, job="listed_enrich", only_contacts=list(wanted), wanted=wanted)
    await db_session.commit()
    sent = {item["contact_id"]: item["missing"] for item in (await batches.build(db_session, marked, NOW))["accounts"][0]["contacts"]}
    assert "phone" in sent[str(found["junior_phone"])] and "phone" in sent[str(found["vp_phone"])] and "phone" not in sent[str(found["junior_linkedin"])]
    other = {item["contact_id"]: item["missing"] for item in (await batches.build(db_session, plain, NOW))["accounts"][0]["contacts"]}
    assert "phone" not in other[str(found["junior_phone"])]

    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_fill_on=True)
    for run in (marked, plain):
        run.status, run.ended_at = "succeeded", NOW
        await hooks.after_run(db_session, run, NOW)
    assert marked.counts[hooks.KEY]["people"][str(found["junior_phone"])] == ["email", "phone"]
    assert plain.counts[hooks.KEY]["people"][str(found["junior_phone"])] == ["email"]
