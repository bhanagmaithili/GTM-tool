"""F2/F3: the events.fit_research slot (seeded OFF), its payload, the stored fit summary, the intake of a Studio-suggested event and the routes. Nothing sends or changes an account."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.events import fit_research, slot_status
from gtm.modules.events.fit_research_models import EventFitResearchRecord
from gtm.modules.events.fit_research_schemas import SuggestedEvent
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_during import V1, an_event

NOW = datetime(2026, 11, 17, 9, 0)
ANSWER = {
    "verdict": "go_small",
    "why": "Two named buyers at ICP accounts.",
    "confidence": "medium",
    "complete": True,
    "audience_profile": "Mostly CS leaders.",
    "gates": {
        "icp_with_persona": 7,
        "tier1_or_deal": {"value": 3, "target": 5},
        "expected_meetings": 10,
        "cost_per_meeting": None,
    },
    "evidence_mix": {"named_person": 2, "company_only": 1},
    "companies": [
        {
            "company": "Acme",
            "domain": "https://www.Acme.com/x",
            "role": "sponsor",
            "edition": 2025,
            "evidence": "named_person",
            "titles": ["VP Services", " "],
            "source_url": "https://example.com/a",
            "icp_verdict": "M1",
            "persona_match": "yes",
            "reason": "Sponsor with two services leaders.",
            "crm": {"in_crm": True, "status": "customer"},
        },
        {
            "company": "Globex",
            "domain": "globex.com",
            "evidence": "company_only",
            "source_url": "javascript:alert(1)",
            "icp_verdict": "M9",
            "persona_match": "maybe",
        },
        {
            "company": "Beacon",
            "domain": "beacon.li",
            "role": "partner",
            "evidence": "named_person",
            "reason": "Summit partner and speaker.",
        },
        "not a company",
    ],
    "sources": ["https://example.com/agenda", {"url": "https://example.com/two", "title": "Two"}, {"url": "ftp://x"}],
}


async def test_the_slot_is_seeded_off_and_listed_with_the_other_event_agents(db_session):
    slot = await db_session.get(StudioJobSlotRecord, fit_research.SLOT)
    assert slot is not None and slot.enabled is False and slot.studio_id is None and slot.kind == "agent"
    assert fit_research.SLOT in [s.slot for s in await slot_status.statuses(db_session)]
    event = await an_event(db_session)
    with pytest.raises(Conflict):
        await fit_research.queue(db_session, event, NOW)


async def test_the_payload_carries_the_name_website_and_what_the_crm_holds(db_session):
    event = await an_event(db_session, name="CCO Summit London")
    event.website, event.organiser, event.expected_cost_cents, event.currency, event.notes = (
        "https://cco.example",
        "Gainsight",
        3_350_000,
        "GBP",
        "a note",
    )
    run = StudioRunRecord(
        id=uuid.uuid4(),
        job_slot=fit_research.SLOT,
        status="queued",
        is_test=False,
        queued_at=NOW,
        counts={},
        skipped=[],
        request={"event_id": str(event.id)},
    )
    db_session.add(run)
    await db_session.flush()
    data = json.loads((await fit_research.build(db_session, run, NOW))["data"])
    assert (data["name"], data["website"], data["organiser"], data["location"], data["notes"]) == (
        "CCO Summit London",
        "https://cco.example",
        "Gainsight",
        "London",
        "a note",
    )
    assert (
        data["expected_cost"] == {"amount_cents": 3_350_000, "currency": "GBP"}
        and data["dates"]["start"] == event.date_start.isoformat()
    )


async def test_the_answer_is_kept_once_in_one_row_and_a_replay_changes_nothing(db_session):
    event = await an_event(db_session)
    run = StudioRunRecord(
        id=uuid.uuid4(),
        job_slot=fit_research.SLOT,
        status="running",
        is_test=False,
        queued_at=NOW,
        counts={},
        skipped=[],
        request={"event_id": str(event.id)},
    )
    db_session.add(run)
    await db_session.flush()
    await fit_research.finish(db_session, run, status="succeeded", output=ANSWER, error=None, now=NOW)
    await fit_research.finish(
        db_session, run, status="succeeded", output={**ANSWER, "verdict": "skip"}, error=None, now=NOW
    )  # a replay
    row = (await db_session.scalars(select(EventFitResearchRecord))).one()
    assert (row.verdict, row.confidence, row.workspace, row.source, row.complete) == (
        "go_small",
        "medium",
        "sales",
        "run",
        True,
    )
    assert [c["domain"] for c in row.companies] == [
        "acme.com",
        "globex.com",
    ]  # keyed by registrable domain, lower-case; Beacon and the junk row are not accounts
    acme = row.companies[0]
    assert (
        acme["titles"] == ["VP Services"]
        and acme["crm"] == {"in_crm": True, "status": "customer"}
        and acme["icp_verdict"] == "M1"
        and acme["persona_match"] == "yes"
        and acme["name"] == "Acme"
    )
    read = await fit_research.view(db_session, event)
    assert (
        read.exists
        and read.verdict == "go_small"
        and [g.key for g in read.gates]
        == ["icp_with_persona", "tier1_or_deal", "expected_meetings", "cost_per_meeting"]
    )
    gates = {g.key: g for g in read.gates}
    assert gates["tier1_or_deal"].value == 3 and gates["tier1_or_deal"].target == 5
    assert read.sources[0].url == "https://example.com/agenda" and len(read.sources) == 2


def test_tolerant_reading_each_rule():
    got = fit_research.clean(
        {
            "verdict": "NOT enough-evidence",
            "complete": False,
            "confidence": "certain",
            "evidence_mix": {"named_person": "x", "junk": 3},
            "gates": "nope",
            "companies": "nope",
            "sources": 5,
        }
    )
    assert (
        got["verdict"] == "not_enough_evidence"
        and got["complete"] is False
        and got["confidence"] is None
        and got["evidence_mix"] == {}
        and got["gates"] == {}
        and got["companies"] == []
        and got["sources"] == []
    )
    assert (
        fit_research.clean({"verdict": "maybe"})["verdict"] == "unknown"
        or fit_research.clean({"verdict": "maybe"})["verdict"] is None
    )  # an unknown verdict is never a decision
    assert fit_research.clean({})["complete"] is True  # a missing flag is not partial
    one = fit_research.clean(
        {
            "companies": [
                {
                    "company": "X",
                    "domain": "a.example.com",
                    "icp_verdict": "weird",
                    "persona_match": "perhaps",
                    "titles": "VP",
                    "crm": "no",
                    "edition": True,
                }
            ]
        }
    )["companies"][0]
    assert (one["domain"], one["icp_verdict"], one["persona_match"], one["titles"], one["crm"], one["edition"]) == (
        "example.com",
        "unknown",
        "unknown",
        [],
        {"in_crm": None, "status": None},
        None,
    )
    merged = fit_research.clean(
        {
            "companies": [
                {"company": "A", "domain": "acme.co.uk", "titles": ["VP"]},
                {"company": "A2", "domain": "shop.ACME.co.uk", "titles": ["CFO", "VP"]},
            ]
        }
    )["companies"]
    assert len(merged) == 1 and merged[0]["domain"] == "acme.co.uk" and merged[0]["titles"] == ["VP", "CFO"]
    assert (
        fit_research.registrable("https://www.Acme.com:8080/a?b") == "acme.com"
        and fit_research.registrable("no domain") == ""
        and fit_research.registrable("x.co.uk") == "x.co.uk"
    )


def test_beacon_is_the_events_own_commitment_not_an_account_and_not_counted():
    got = fit_research.clean(
        {
            "evidence_mix": {"named_person": 3},
            "companies": [
                {
                    "company": "Beacon",
                    "domain": "WWW.BEACON.LI",
                    "evidence": "named_person",
                    "reason": "Summit partner + speaker",
                },
                {"company": "Acme", "domain": "acme.com", "evidence": "named_person"},
            ],
        }
    )
    assert (
        got["own_commitment"] == "Summit partner + speaker"
        and [c["name"] for c in got["companies"]] == ["Acme"]
        and got["evidence_mix"] == {"named_person": 2}
    )


async def test_not_enough_evidence_is_stored_as_it_is_and_a_partial_result_is_labelled_never_gated(db_session):
    event = await an_event(db_session)
    await fit_research.store(
        db_session,
        event.id,
        {"verdict": "not_enough_evidence", "why": "Only logos.", "complete": False},
        NOW,
        run_id=None,
        source="run",
    )
    read = await fit_research.view(db_session, event)
    assert (
        read.exists and read.verdict == "not_enough_evidence" and read.complete is False
    )  # it exists: F4 still needs a person's decision, nothing maps it to Go/Skip


async def test_cost_per_expected_meeting_is_worked_out_and_says_when_the_limit_is_not_set(db_session):
    event = await an_event(db_session)
    event.expected_cost_cents, event.currency = 3_000_000, "USD"
    await fit_research.store(
        db_session,
        event.id,
        {"verdict": "go", "gates": {"expected_meetings": 10, "cost_per_meeting": None}},
        NOW,
        run_id=None,
        source="run",
    )
    gate = {g.key: g for g in (await fit_research.view(db_session, event)).gates}["cost_per_meeting"]
    assert gate.value == 3000.0 and gate.target is None and "limit not set" in (gate.note or "")


async def test_intake_makes_a_proposed_event_with_its_fit_once_and_never_overwrites_a_persons_event(db_session):
    body = SuggestedEvent(
        source_ref="s-1",
        name="New Summit",
        website="https://new.example",
        date_start=date(2027, 3, 1),
        notes="found by Studio",
        fit=ANSWER,
    )
    event, created, stored = await fit_research.intake(db_session, body, NOW)
    assert (
        created
        and stored
        and event.status == "Proposed"
        and "[studio:s-1]" in (event.notes or "")
        and event.created_by_id is None
    )
    again, created2, stored2 = await fit_research.intake(db_session, body, NOW)
    assert again.id == event.id and not created2 and not stored2  # a repeat: no second event, the fit is kept
    mine = await an_event(db_session, name="Mine Summit")
    mine.website = "https://mine.example"
    clash = SuggestedEvent(
        name="mine summit", website="https://other.example", date_start=mine.date_start, fit={"verdict": "skip"}
    )
    found, created3, stored3 = await fit_research.intake(db_session, clash, NOW)
    assert (
        found.id == mine.id and not created3 and stored3 and found.website == "https://mine.example"
    )  # the person's event is untouched; its missing fit is filled
    assert (
        len(
            (
                await db_session.scalars(select(EventRecord).where(EventRecord.name.in_(("New Summit", "Mine Summit"))))
            ).all()
        )
        == 2
    )


async def test_the_routes_need_a_service_token_or_sourcing_and_return_409_while_the_slot_is_off(
    api, db_session, monkeypatch
):
    from gtm.modules.events import fit_research_api

    async def token_ok(session, presented):
        return presented == "service-1"

    monkeypatch.setattr(fit_research_api.connection, "token_ok", token_ok)
    refused = await api.post(f"{V1}/intake/suggested", json={"name": "X"}, headers={"Authorization": "Bearer wrong"})
    assert refused.status_code == 401
    made = await api.post(
        f"{V1}/intake/suggested",
        json={"name": "Via Studio", "date_start": "2027-04-01", "fit": ANSWER},
        headers={"Authorization": "Bearer service-1"},
    )
    assert made.status_code == 200 and made.json()["created"] is True and made.json()["fit_stored"] is True
    admin = await make_user(db_session, role="admin")
    ae = await make_user(db_session, role="ae")
    await db_session.commit()
    head = bearer(token_for(admin, role="admin"))
    event_id = made.json()["event_id"]
    read = await api.get(f"{V1}/{event_id}/fit-research", headers=head)
    assert read.status_code == 200 and read.json()["exists"] is True and read.json()["verdict"] == "go_small"
    assert (await api.post(f"{V1}/{event_id}/fit-check/run", headers=head)).status_code == 409  # the slot is off
    assert (
        await api.post(f"{V1}/{event_id}/fit-check/run", headers=bearer(token_for(ae, role="ae")))
    ).status_code == 403
