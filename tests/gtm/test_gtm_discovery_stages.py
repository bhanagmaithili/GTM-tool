"""Discovery scheduled and Discovery done, before Demo scheduled (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import importlib.util
import pathlib
from datetime import timedelta

from sqlalchemy import select, text

from app.core import analytics_defaults
from app.models.deal import DEAL_STAGES
from app.services import company_stage_milestones, deal_stage_playbook, deal_stages, system_task_store
from gtm.modules.analytics import milestones, vocabulary as analytics_vocabulary
from gtm.modules.dealalerts import core as alerts
from gtm.modules.dealcycle import meetings, notes
from gtm.modules.dealcycle.vocabulary import FIRST_DEAL_STAGES, HELD_OF, HELD_STAGES, first_stage_for
from gtm.modules.deals import stages, vocabulary
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent import vocabulary as intent
from gtm.modules.linkedin_watch import match
from gtm.modules.meddpicc import readiness
from gtm.modules.migration import eligibility
from gtm.modules.myday import ownership
from gtm.modules.sequences import stops
from tests.gtm.deal_cycle_helpers import FakeWorkspace
from tests.gtm.factories import insert_row, make_account
from tests.gtm.test_gtm_deal_cycle import NOW, _meeting_row, held_meeting, person, scene, wired

SCHEDULED, DONE = "discovery_scheduled", "discovery_done"


def test_every_stage_list_that_names_stages_covers_the_two_new_ones():
    """The places that name stages by id (section 3 of the plan): a missed one would treat a new stage as unknown."""
    ids = [stage["id"] for stage in stages.DEFAULT_STAGES]
    assert ids.index("reprospect") < ids.index(SCHEDULED) < ids.index(DONE) < ids.index("demo_scheduled") < ids.index("demo_done")
    assert [SCHEDULED, DONE] == [s for s in stages.DEFAULT_FUNNEL["active"] if s.startswith("discovery")] and {SCHEDULED, DONE} <= set(stages.DEFAULT_FUNNEL["tofu"])
    assert stages.DEFAULT_PROBABILITIES[SCHEDULED] == stages.DEFAULT_PROBABILITIES[DONE] == 0.0 and 0 < stages.DEFAULT_STALL_DAYS[DONE] <= 14
    assert {SCHEDULED, DONE} <= {stage["id"] for stage in deal_stages.DEFAULT_DEAL_STAGE_SETTINGS} and {SCHEDULED, DONE} <= set(DEAL_STAGES)
    assert [s["id"] for s in deal_stages.DEFAULT_DEAL_STAGE_SETTINGS if s["id"].startswith("discovery")] == [SCHEDULED, DONE]
    # Alerts: the order, the SDR's early stages, quiet and stall days, the active states and what follows a demo.
    assert alerts.ORDER.index(SCHEDULED) < alerts.ORDER.index(DONE) < alerts.ORDER.index("demo_scheduled")
    assert SCHEDULED in alerts.EARLY and DONE not in alerts.EARLY
    assert {SCHEDULED, DONE} <= set(alerts.ACTIVE_STATE_STAGES) and {SCHEDULED, DONE} <= set(alerts.QUIET_DAYS) and {SCHEDULED, DONE} <= set(alerts.STALL_DAYS)
    assert DONE in alerts.POST_DEMO and max(alerts.STALL_DAYS[SCHEDULED], alerts.STALL_DAYS[DONE]) <= 14
    assert {SCHEDULED, DONE} <= intent.ACTIVE_STAGES and {SCHEDULED, DONE} <= eligibility.ELIGIBLE_STAGES and {SCHEDULED, DONE} <= match.OPEN_STAGES
    # Funnel steps: a booked first meeting is "meeting", Discovery done counts as "Demo held".
    assert milestones.STEP_OF_STAGE[SCHEDULED] == "meeting" and milestones.STEP_OF_STAGE[DONE] == "demo_done"
    assert company_stage_milestones.MILESTONE_STAGE_MAP[SCHEDULED] == "demo_scheduled" and company_stage_milestones.MILESTONE_STAGE_MAP[DONE] == "demo_done"
    # Classic: stuck days, probabilities, conversion steps, playbook and owner matrix.
    assert analytics_defaults.DEFAULT_STUCK_THRESHOLDS_DAYS[DONE] <= 14 and {SCHEDULED, DONE} <= set(analytics_defaults.DEFAULT_STAGE_PROBABILITIES)
    assert {"from": SCHEDULED, "to": DONE} in analytics_defaults.DEFAULT_CONVERSION_TRANSITIONS
    assert {SCHEDULED, DONE} <= set(deal_stage_playbook.PLAYBOOKS) and {SCHEDULED, DONE} <= set(system_task_store.STAGE_OWNER_MATRIX)
    assert ownership.past_demo_stages(stages.PipelineSettings(stages=[stages.Stage(s["id"], s["label"], s["group"], s["color"]) for s in stages.DEFAULT_STAGES], funnel={}, visible_cards=[]))[0] == DONE


def test_every_default_active_stage_is_in_the_alert_order():
    """A stage added to the pipeline list and forgotten in the alert order would be read as unknown."""
    exempt = {"reprospect"}  # the alert order lists it, but it is never alerted on
    active = [stage["id"] for stage in stages.DEFAULT_STAGES if stage["group"] == "active"]
    assert [stage for stage in active if stage not in alerts.ORDER and stage not in exempt] == []


def test_discovery_done_asks_for_what_demo_done_asks_and_a_deal_can_skip_to_demo_done():
    flags = {option.value: option.flags for option in vocabulary.STAGE_RULES}
    assert flags[DONE] == flags["demo_done"]
    order = ["reprospect", SCHEDULED, DONE, "demo_scheduled", "demo_done", "qualified_lead", "closed_won"]
    gates = readiness.Gates(rules=flags, order=order, closed=frozenset({"closed_won"}), labels={})
    assert readiness.needs(gates, DONE) == readiness.needs(gates, "demo_done") == {"identify_pain": 1}
    # Discovery scheduled straight to Demo done is a forward move that asks the same, and nothing is asked backwards.
    assert not readiness.exempt(gates, SCHEDULED, "demo_done") and readiness.needs(gates, "demo_done") == {"identify_pain": 1}
    assert readiness.exempt(gates, "demo_done", DONE)
    assert gates.watched(DONE) and not gates.watched(SCHEDULED)
    # Demo scheduled asks nothing new: Discovery done sits before it in the list, but a booked demo never needed the pain read.
    assert readiness.needs(gates, "demo_scheduled") == {}


def test_a_first_meeting_starts_at_discovery_or_demo_by_its_type_and_each_held_stage_follows_its_own():
    assert [first_stage_for(t) for t in ("discovery", "Discovery ", "demo", None, "other")] == [SCHEDULED, SCHEDULED, "demo_scheduled", "demo_scheduled", "demo_scheduled"]
    assert HELD_OF == {SCHEDULED: DONE, "demo_scheduled": "demo_done"} and set(HELD_STAGES) == {DONE, "demo_done"} and set(FIRST_DEAL_STAGES) == {SCHEDULED, "demo_scheduled"}
    analytics = analytics_vocabulary.first_meeting_stage(["reprospect", SCHEDULED, DONE, "demo_scheduled"])
    assert analytics == SCHEDULED and analytics_vocabulary.first_meeting_stage(["reprospect", "demo_scheduled"]) == "demo_scheduled"


async def _account_with_meeting(db_session, meeting_type):
    ae = await person(db_session)
    company = await make_account(db_session, name=f"Globex {meeting_type}", domain=f"globex-{meeting_type}.example", assigned_to_id=ae.user_id)
    await wired(db_session)
    meeting_id = await _meeting_row(db_session, title="Intro", company_id=company, scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar",
                                    external_source_id=f"gcal-{meeting_type}", meeting_type=meeting_type)  # fmt: skip
    await meetings.scan_booked(db_session, NOW)
    return ae, company, meeting_id


async def test_a_discovery_meeting_starts_the_deal_at_discovery_scheduled_and_a_demo_meeting_at_demo_scheduled(db_session):
    for meeting_type, stage in (("discovery", SCHEDULED), ("demo", "demo_scheduled"), (None, "demo_scheduled")):
        _, company, _ = await _account_with_meeting(db_session, meeting_type or "untyped")
        if meeting_type is None:
            continue
        deal = await db_session.scalar(select(DealRecord).where(DealRecord.company_id == company))
        assert deal.stage == stage
        history = (await db_session.execute(text("SELECT to_stage FROM deal_stage_history WHERE deal_id = :d"), {"d": deal.id})).scalars().all()
        assert history == [stage]


async def test_notes_on_a_discovery_meeting_move_the_deal_to_discovery_done_not_demo_done(db_session):
    ae, _, _, deal = await scene(db_session, stage=SCHEDULED)
    meeting_id, state = await held_meeting(db_session, deal, attendees=[{"email": "dana@acme.example", "name": "Dana Lee"}])
    await insert_row(db_session, "meeting_notes", client_joined="yes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id="m1", subject="Notes", sender="gemini-notes@google.com",
                     received_at=NOW, text="They want a pilot.", doc_url="https://docs.google.com/document/d/notes1/edit", matched_by="title", created_at=NOW)  # fmt: skip
    google = FakeWorkspace()
    google.exports["notes1"] = "Full notes from the doc: discovery went well."
    assert (await notes.check(db_session, google, NOW))["notes_found"] == 1
    assert deal.stage == DONE


def test_the_migration_adds_the_two_stages_once_before_demo_scheduled_and_copies_demo_dones_rule():
    path = pathlib.Path(__file__).resolve().parents[2] / "alembic" / "versions" / "439_discovery_stages.py"
    spec = importlib.util.spec_from_file_location("discovery_stages_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    stored = [{"id": "reprospect"}, {"id": "demo_scheduled"}, {"id": "demo_done"}, {"id": "closed_won", "group": "closed"}, {"id": "new_stage_18"}]
    once = module._place(stored, [module._stage(i) for i in module.NEW])
    assert [s["id"] for s in once] == ["reprospect", SCHEDULED, DONE, "demo_scheduled", "demo_done", "closed_won", "new_stage_18"]
    assert module._place(once, [module._stage(i) for i in module.NEW]) == once  # idempotent
    assert [i for i in module._place(["reprospect", "qualified_lead"], list(module.NEW))] == ["reprospect", SCHEDULED, DONE, "qualified_lead"]  # no demo stage stored: after Reprospect
    assert [i for i in module._place(["qualified_lead"], list(module.NEW))] == [SCHEDULED, DONE, "qualified_lead"]


def test_a_discovery_stage_is_not_a_whole_account_hold():
    assert stops.DISCOVERY_STAGES == (SCHEDULED, DONE)
    assert SCHEDULED not in stops.DEAL_STAGES_HOLDING and DONE not in stops.DEAL_STAGES_HOLDING  # whole-account holds start where they always did
    assert "demo_done" in stops.DEAL_STAGES_HOLDING and "qualified_lead" in stops.DEAL_STAGES_HOLDING


async def test_a_deal_at_discovery_holds_only_the_people_on_its_call_while_one_at_demo_scheduled_holds_the_account(db_session):
    from gtm.modules.sequences import enroll
    from gtm.modules.sequences.schemas import EnrollIn
    from tests.gtm.factories import link_stakeholder, make_deal
    from tests.gtm.test_gtm_outreach import admin_actor, email_step, person as prospect_of, rep_actor, sequence_with

    admin, owner = await admin_actor(db_session), await rep_actor(db_session)
    company = await make_account(db_session, name="Callco", domain="callco.example", assigned_to_id=owner.user_id)
    on_the_call, other = await prospect_of(db_session, owner, company, "Sam"), await prospect_of(db_session, owner, company, "Pat")
    deal = await make_deal(db_session, company, name="Callco - Beacon", stage=SCHEDULED, assigned_to_id=owner.user_id)
    await link_stakeholder(db_session, deal, on_the_call, role="champion")
    sequence = await sequence_with(db_session, admin, [email_step()])

    held = await enroll.enroll(db_session, admin, sequence, EnrollIn(prospect_ids=[on_the_call]))
    assert held.enrolled == 0 and "discovery" in held.skipped[0].reason  # on the call: held
    assert (await enroll.enroll(db_session, admin, sequence, EnrollIn(prospect_ids=[other]))).enrolled == 1  # the account's other people carry on

    await db_session.execute(text("DELETE FROM enrollments"))
    await db_session.execute(text("UPDATE deals SET stage = 'demo_scheduled' WHERE id = :d"), {"d": deal})
    assert (await enroll.enroll(db_session, admin, sequence, EnrollIn(prospect_ids=[other]))).enrolled == 0  # from Demo scheduled on, as it always was
