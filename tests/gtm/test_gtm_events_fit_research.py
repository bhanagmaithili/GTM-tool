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
    "own_commitment": "Summit partner and speaker.",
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
    ev = data["event"]
    assert (ev["name"], ev["website"], ev["organiser"], ev["location"], ev["notes"]) == (
        "CCO Summit London",
        "https://cco.example",
        "Gainsight",
        "London",
        "a note",
    )
    assert ev["start_date"] == event.date_start.isoformat() and ev["end_date"] == event.date_end.isoformat()
    assert data["event_id"] == str(event.id) and data["crm_run_id"] == str(run.id)
    assert data["expected_cost"] == 33500.0 and isinstance(data["expected_cost"], float)  # a plain number: Studio reads Number(expected_cost)
    assert data["expected_cost_detail"] == {"amount": 33500.0, "amount_cents": 3_350_000, "currency": "GBP"}
    assert data["own_domain"] == "beacon.li" and data["max_qualify"] == 60
    assert set(data) == {
        "event",
        "event_id",
        "crm_run_id",
        "expected_cost",
        "expected_cost_detail",
        "own_domain",
        "max_qualify",
    }  # nothing of the CRM's own goes out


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
    assert (row.research_verdict, row.confidence, row.workspace, row.source, row.complete) == (
        "go_small",
        "medium",
        "sales",
        "run",
        True,
    )
    assert (
        row.verdict == "skip"
    )  # the CRM's own verdict: 7 ICP accounts is under the Go small minimum (8), and no company is Tier 1 or in a deal
    assert row.own_commitment == "Summit partner and speaker." and row.audience_profile == "Mostly CS leaders."
    assert [c["domain"] for c in row.companies] == [
        "acme.com",
        "globex.com",
    ]  # keyed by registrable domain, lower-case; Beacon and the junk row are not accounts
    acme = row.companies[0]
    assert (
        acme["titles"] == ["VP Services"]
        and acme["crm"]
        == {"in_crm": False}  # not an account here: the agent's own crm key is not trusted, the CRM joins its own
        and acme["icp_verdict"] == "M1"
        and acme["persona_match"] == "yes"
        and acme["name"] == "Acme"
    )
    read = await fit_research.view(db_session, event)
    assert (
        read.exists
        and read.verdict == "skip"
        and read.research_verdict == "go_small"
        and [g.key for g in read.gates]
        == ["icp_with_persona", "tier1_or_deal", "expected_meetings", "cost_per_meeting"]
    )
    gates = {g.key: g for g in read.gates}
    assert (
        gates["tier1_or_deal"].value == 0
        and gates["tier1_or_deal"].target == 3
        and gates["tier1_or_deal"].small_target == 1
    )
    assert gates["icp_with_persona"].value == 7 and (
        gates["icp_with_persona"].target,
        gates["icp_with_persona"].small_target,
    ) == (15, 8)
    assert "Tier 1 list not loaded yet" in (gates["tier1_or_deal"].note or "")  # no account in the CRM has an ABM tier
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
        got["research_verdict"] == "not_enough_evidence"
        and got["complete"] is False
        and got["confidence"] is None
        and got["evidence_mix"] == {}
        and got["gates"] == {}
        and got["companies"] == []
        and got["sources"] == []
    )
    assert (
        fit_research.clean({"verdict": "maybe"})["research_verdict"] == "unknown"
        or fit_research.clean({"verdict": "maybe"})["research_verdict"] is None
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
        {},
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
        {"verdict": "go", "why": "Two named buyers.", "gates": {"expected_meetings": 10, "cost_per_meeting": None}},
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
    assert read.status_code == 200 and read.json()["exists"] is True and read.json()["verdict"] == "skip"  # 7 ICP accounts is under the Go small threshold (8)
    assert read.json()["research_verdict"] == "go_small"  # what the research agent said is kept apart
    assert (await api.post(f"{V1}/{event_id}/fit-check/run", headers=head)).status_code == 409  # the slot is off
    slot = await db_session.get(StudioJobSlotRecord, fit_research.SLOT)
    slot.enabled, slot.kind, slot.webhook_sealed = True, "workflow", "sealed-webhook"  # the slot ON path: the route finds the event and queues a run
    await db_session.commit()
    started = await api.post(f"{V1}/{event_id}/fit-check/run", headers=head)
    assert started.status_code == 202, started.text
    assert (await api.post(f"{V1}/{event_id}/fit-check/run", headers=head)).status_code == 409  # one at a time
    assert (
        await api.post(f"{V1}/{event_id}/fit-check/run", headers=bearer(token_for(ae, role="ae")))
    ).status_code == 403


# ---- the new callback fields, the CRM's own join and the final verdict (Rakesh-approved 17 Nov) ----

T = {"fit_go_icp": 15, "fit_go_tier1": 3, "fit_small_icp": 8, "fit_small_tier1": 1}


def test_the_final_verdict_arithmetic_at_every_boundary():
    fv = fit_research.final_verdict
    assert fv("go", 15, 3, None, None, T) == "go"
    assert fv("go", 14, 3, None, None, T) == "go_small"  # one ICP short of Go, still Go small
    assert fv("go", 15, 2, None, None, T) == "go_small"  # one Tier 1 / deal short of Go
    assert fv("go", 8, 1, None, None, T) == "go_small"
    assert fv("go", 7, 1, None, None, T) == "skip" and fv("go", 8, 0, None, None, T) == "skip"
    assert fv("go", None, 5, None, None, T) == "skip"  # no ICP figure counts as zero
    assert fv("skip", 20, 5, None, None, T) == "go"  # the research's own word does not decide it: the CRM's figures do


def test_the_cost_limit_blocks_go_only_when_it_is_set_and_the_cost_is_known_and_over_it():
    fv = fit_research.final_verdict
    assert fv("go", 20, 5, 1000.0, 1500.0, T) == "go" and fv("go", 20, 5, 1500.0, 1500.0, T) == "go"
    assert fv("go", 20, 5, 1501.0, 1500.0, T) == "go_small"  # over the limit: falls to Go small, which has no cost test
    assert fv("go", 20, 5, 9999.0, None, T) == "go"  # limit not set: never blocks
    assert fv("go", 20, 5, None, 1500.0, T) == "go"  # cost not known: never blocks


def test_not_enough_evidence_is_kept_whatever_the_figures_say():
    assert fit_research.final_verdict("not_enough_evidence", 50, 9, None, None, T) == "not_enough_evidence"


def test_conflicts_are_listed_both_ways():
    rows = [
        {
            "name": "A",
            "domain": "a.com",
            "icp_verdict": "M1",
            "crm": {"in_crm": True, "not_a_fit": True, "status": "none"},
        },
        {
            "name": "B",
            "domain": "b.com",
            "icp_verdict": "partner_led",
            "crm": {"in_crm": True, "status": "prospecting"},
        },
        {
            "name": "C",
            "domain": "c.com",
            "icp_verdict": "not_fit",
            "crm": {"in_crm": True, "open_deal": True, "status": "active_deal"},
        },
        {
            "name": "D",
            "domain": "d.com",
            "icp_verdict": "M2",
            "crm": {"in_crm": True, "status": "none"},
        },  # agreed: nothing to flag
        {"name": "E", "domain": "e.com", "icp_verdict": "M1", "crm": {"in_crm": False}},
    ]
    got = fit_research.conflicts_of(rows)
    assert [(c["domain"], c["kind"]) for c in got] == [
        ("a.com", "target_but_set_aside"),
        ("b.com", "excluded_but_in_play"),
        ("c.com", "excluded_but_in_play"),
    ]
    assert "not a fit" in got[0]["crm"] and "being prospected" in got[1]["crm"] and "open deal" in got[2]["crm"]


def test_the_new_callback_fields_are_read_tolerantly():
    got = fit_research.clean(
        {
            "evidence_mix": {"logo_wall_only": 4, "named_person": 1},
            "competitors_present": ["Rival", 5, ""],
            "themes": "nope",
            "gaps": ["No 2024 list."],
            "issues": ["A page failed."],
            "own_commitment": "Summit partner.",
            "companies": [
                {
                    "company": "L",
                    "domain": "l.com",
                    "evidence": "logo_wall_only",
                    "logo_wall": True,
                    "rule": "R1",
                    "category": "SaaS",
                    "icp_verdict": "review",
                }
            ],
        }
    )
    assert (
        got["evidence_mix"] == {"logo_wall_only": 4, "named_person": 1}
        and got["competitors_present"] == ["Rival"]
        and got["themes"] == []
    )
    assert (
        got["gaps"] == ["No 2024 list."]
        and got["issues"] == ["A page failed."]
        and got["own_commitment"] == "Summit partner."
    )
    row = got["companies"][0]
    assert (row["logo_wall"], row["rule"], row["category"], row["icp_verdict"], row["evidence"]) == (
        True,
        "R1",
        "SaaS",
        "review",
        "logo_wall_only",
    )


async def test_the_crm_joins_its_own_data_counts_tier_1_or_deals_and_computes_the_verdict(db_session):
    from sqlalchemy import text

    from tests.gtm.factories import make_account, make_deal

    event = await an_event(db_session)
    owner = await make_user(db_session, role="ae")
    names = []
    for i in range(3):  # three Tier 1 accounts ...
        a = await make_account(db_session, name=f"T{i}", domain=f"t{i}.com", assigned_to_id=owner)
        await db_session.execute(text("UPDATE companies SET abm_tier = 'Tier 1' WHERE id = :id"), {"id": a})
        names.append(f"t{i}.com")
    d = await make_account(
        db_session, name="Deal Co", domain="dealco.com", assigned_to_id=owner
    )  # ... and one with an open deal
    await make_deal(db_session, d, name="Deal Co - Beacon", stage="demo_done", assigned_to_id=owner)
    answer = {
        "verdict": "go",
        "gates": {"icp_with_persona": 16, "expected_meetings": 8},
        "companies": [
            {"company": n, "domain": n, "evidence": "named_person", "icp_verdict": "M1", "persona_match": "yes"}
            for n in [*names, "dealco.com", "ghost.example"]
        ],
    }
    row = await fit_research.store(db_session, event.id, answer, NOW, run_id=None, source="run")
    assert {g: v["value"] for g, v in row.gates.items() if isinstance(v, dict)}["tier1_or_deal"] == 4
    assert row.verdict == "go"  # 16 >= 15 ICP and 4 >= 3 Tier 1 or deal; no limit set
    by = {c["domain"]: c["crm"] for c in row.companies}
    assert (
        by["t0.com"]["tier1"] is True
        and by["dealco.com"]["open_deal"] is True
        and by["dealco.com"]["status"] == "active_deal"
        and by["ghost.example"] == {"in_crm": False}
    )
    assert row.thresholds["tier1_list_loaded"] is True and row.thresholds["fit_go_icp"] == 15
    read = await fit_research.view(db_session, event)
    assert {g.key: g for g in read.gates}["tier1_or_deal"].note is None  # the Tier 1 list is loaded, so no note


async def test_the_verdict_follows_the_thresholds_in_settings_and_the_limit_currency(db_session):
    from gtm.modules.events import config

    event = await an_event(db_session)
    event.expected_cost_cents, event.currency = 4_000_000, "USD"
    admin = await make_user(db_session, role="admin")
    answer = {"verdict": "go", "why": "Two named buyers.", "gates": {"icp_with_persona": 9, "tier1_or_deal": None, "expected_meetings": 10}}
    first = await fit_research.store(db_session, event.id, answer, NOW, run_id=None, source="run")
    assert first.verdict == "skip"  # 9 ICP but no Tier 1 or deal
    await config.save(
        db_session,
        admin,
        approval_chain=None,
        tasks_enabled=None,
        now=NOW,
        fit_thresholds_change={"fit_small_tier1": 0, "fit_small_icp": 9},
    )
    second = await fit_research.store(db_session, event.id, answer, NOW, run_id=None, source="run")
    assert second.verdict == "go_small" and second.thresholds["fit_small_icp"] == 9
    await config.save(
        db_session,
        admin,
        approval_chain=None,
        tasks_enabled=None,
        now=NOW,
        cost_per_meeting_limit={"amount": 100, "currency": "GBP"},
    )
    third = await fit_research.store(db_session, event.id, answer, NOW, run_id=None, source="run")
    assert (
        third.thresholds["cost_limit_comparable"] is False
    )  # the limit is in pounds, the event in dollars: not compared
    gate = {g.key: g for g in (await fit_research.view(db_session, event)).gates}["cost_per_meeting"]
    assert gate.value == 4000.0 and "not compared" in (gate.note or "")


def test_a_company_graded_competitor_is_kept_as_competitor_never_a_target_and_never_seeded():
    from gtm.modules.events.fit_verdict import EXCLUDED_ICP, TARGET_ICP

    got = fit_research.clean({"companies": [{"company": "Rocketlane", "domain": "rocketlane.com", "evidence": "company_only", "icp_verdict": "competitor", "persona_match": "yes"}]})
    assert got["companies"][0]["icp_verdict"] == "competitor"  # a known value, not turned into 'unknown'
    assert "competitor" in EXCLUDED_ICP and "competitor" not in TARGET_ICP


async def test_an_empty_answer_with_no_reason_is_no_usable_result_not_skip_and_is_not_a_fit_summary(db_session):
    from gtm.modules.events import fit_gate
    from tests.gtm.events_go import fit_check_on

    assert fit_research.usable([], None) is False and fit_research.usable([], "  ") is False
    assert fit_research.usable([], "No past editions found.") is True and fit_research.usable([{"name": "A"}], None) is True
    admin = await make_user(db_session, role="admin")
    event = await an_event(db_session)
    await fit_check_on(db_session)
    db_session.add(EventFitResearchRecord(id=uuid.uuid4(), event_id=event.id, workspace=event.workspace, verdict="skip", companies=[], why=None, gates={}, scored_at=NOW))
    await db_session.flush()
    view = await fit_research.view(db_session, event)
    assert (view.exists, view.usable, view.verdict, view.gates) == (True, False, None, [])  # shown as 'No usable result', computed at display time
    assert await fit_gate.fit_summary_exists(db_session, event.id) is False
    assert "a fit summary" in await fit_gate.missing_for_qualified(db_session, event.id)  # the Qualified gate does not accept it
    row = await db_session.scalar(select(EventFitResearchRecord).where(EventFitResearchRecord.event_id == event.id))
    row.why = "The agent found no past editions."
    await db_session.flush()
    assert (await fit_research.view(db_session, event)).usable is True and await fit_gate.fit_summary_exists(db_session, event.id) is True
    assert admin


async def test_the_fit_slot_must_be_a_workflow_an_agent_id_is_refused_and_the_slot_is_never_ready_as_an_agent(db_session):
    from gtm.modules.sourcing import settings as slot_settings
    from gtm.modules.sourcing.models import WRONG_KIND_MESSAGE
    from gtm.modules.sourcing.schemas import SlotChange
    from gtm.platform.errors import Unprocessable

    admin = await make_user(db_session, role="admin")
    event = await an_event(db_session)
    slot = await db_session.get(StudioJobSlotRecord, fit_research.SLOT)
    slot.kind, slot.enabled, slot.studio_id = "agent", True, "6afb9de8588bc691ea9ca2cf"  # the workflow's ID given to an agent slot (what happened on 17 Nov)
    await db_session.commit()
    assert slot.ready is False  # never ready as an agent: the gate and the button stay off
    with pytest.raises(Conflict, match="needs type Workflow"):
        await fit_research.queue(db_session, event, NOW)
    with pytest.raises(Unprocessable, match="needs type Workflow"):
        await slot_settings.save_slot(db_session, admin, fit_research.SLOT, SlotChange(enabled=True))
    assert WRONG_KIND_MESSAGE.startswith("This slot needs type Workflow")
    await slot_settings.save_slot(db_session, admin, fit_research.SLOT, SlotChange(kind="workflow"))  # setting the right type is allowed
    assert (await db_session.get(StudioJobSlotRecord, fit_research.SLOT)).kind == "workflow"


async def test_the_payload_sends_expected_cost_as_a_number_and_null_stays_null(db_session):
    event = await an_event(db_session)
    event.expected_cost_cents, event.currency = 4_000_000, "USD"
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=fit_research.SLOT, status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(event.id)})
    db_session.add(run)
    await db_session.flush()
    data = json.loads((await fit_research.build(db_session, run, NOW))["data"])
    assert data["expected_cost"] == 40000.0 and not isinstance(data["expected_cost"], dict)
    assert data["expected_cost_detail"]["amount_cents"] == 4_000_000 and data["expected_cost_detail"]["currency"] == "USD"
    event.expected_cost_cents = None
    data = json.loads((await fit_research.build(db_session, run, NOW))["data"])
    assert data["expected_cost"] is None and data["expected_cost_detail"]["amount"] is None
