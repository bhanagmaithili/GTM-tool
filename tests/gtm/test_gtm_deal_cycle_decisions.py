"""What Rakesh and Studio settled on 2026-10-31: the confirmed output shapes, a watch that only runs when something's due, the invite's real times, and approvers in order."""
from __future__ import annotations

import base64
import email
import email.policy
import json
from types import SimpleNamespace
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.integrations.google_workspace import GoogleError
from gtm.integrations.mermaid_cli import MermaidError
from gtm.modules.accounts.models import AccountRecord
from gtm.integrations.gmail import build_raw, plain_links
from gtm.modules.dealcycle import tell, calendar, contract, documents, drafts, guards, intake, meetings, mermaid, momentum, payload, replies, store, views, zones
from gtm.modules.dealcycle.models import CommitmentRecord, DealDocumentRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import BOOKED, DRAFT, ENDED, INVITE, LOST, NEEDS_PRICING, REPLY, SINGLE_SLOT, WATCH
from gtm.modules.notifications import delivery
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationSendRecord
from gtm.modules.prompts import flowcharts
from gtm.modules.prompts.deal_catalog import FLOWCHARTS, flowchart_for
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sales_library.models import LibraryItemRecord, ProofPointRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Conflict, Forbidden
from tests.gtm.deal_cycle_helpers import FakeWorkspace
from tests.gtm.factories import make_prospect
from tests.gtm.test_gtm_deal_cycle import NOW, _d, _doc, _meeting_row, fake_run, meeting, person, picture, run_of, scene

MONDAY_SIX = datetime(2026, 11, 9, 14, 30)


async def finish(session, run, output):
    await intake.finish(session, run, status="succeeded", output=output, error=None, now=NOW)


async def clear_runs(session):
    await session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))


# Studio's shapes.


async def test_a_booked_meeting_reads_the_brief_its_highlights_attendees_and_the_intro(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    output = {
        "brief": {"brief_markdown": "## Company snapshot\nLong brief", "highlights_text": "VP and CEO joining.", "attendees": [{"name": "Pat Kim", "title": "CFO", "email": "pat@acme.example", "why": "Holds the budget"}, {"name": "Ada", "email": ae.email}]},
        "intro": {"drafts": [{"prompt_key": "deal.intro_email", "to": ["pat@acme.example"], "subject": "Hello", "body": "Looking forward to it"}]},
    }
    await finish(db_session, await run_of(db_session, BOOKED), output)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.brief.startswith("## Company snapshot") and state.highlights == "VP and CEO joining." and state.attendees[0]["why"] == "Holds the budget"
    assert (await db_session.get(MeetingStateRecord, meeting_id)).highlights_sent_at == NOW
    assert await db_session.scalar(select(_d.subject).where(_d.deal_id == deal.id, _d.prompt_key == "deal.intro_email")) == "Hello"
    assert await db_session.scalar(select(ProspectRecord.title).where(ProspectRecord.email == "pat@acme.example")) == "CFO"
    assert await db_session.scalar(select(ProspectRecord.id).where(ProspectRecord.email == ae.email)) is None


async def test_after_a_meeting_it_reads_the_assessment_pack_documents_and_prep(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal, when=NOW - timedelta(days=1), attendees=[{"email": "dana@acme.example"}])
    output = {
        "assessment": {"learned": ["They run 40 implementations"], "momentum": {"status": "slowing", "reason": "No buyer yet"}, "suggested_updates": {"next_step": "Send the ROI", "close_date": {"value": "2026-12-15", "reason": "They said Q4"}, "next_meeting": {"agreed": True, "when": "2026-11-10T17:00:00Z", "who": ["pat@acme.example"]}}},
        "pack": {"drafts": [{"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Notes attached"}], "invite": {"title": "ROI review", "minutes": 45}},
        "documents": {"documents": [{"prompt_key": "deal.tech_answers", "title": "Answers", "content_markdown": "Words"}], "roi_model": {"currency": "USD", "inputs": [{"label": "Implementation team size", "value": 110}]}},
        "prep": {"objective": "Agree a pilot"},
    }
    await finish(db_session, await fake_run(db_session, deal, event=ENDED, meeting_id=str(meeting_id)), output)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.assessment["learned"] == ["They run 40 implementations"] and state.prep == {"objective": "Agree a pilot"} and state.momentum == "slowing"
    assert {(item["field"], item["value"]) for item in state.suggested_updates} == {("next_step", "Send the ROI"), ("close_date", "2026-12-15")}
    assert await db_session.scalar(select(_d.subject).where(_d.deal_id == deal.id, _d.prompt_key == "deal.mom")) == "Thanks"
    assert {row.kind for row in (await db_session.scalars(select(_doc).where(_doc.deal_id == deal.id))).all()} == {"doc", "roi_model"}
    item = state.pending_calendar[0]
    assert item["kind"] == "next_invite" and item["title"] == "ROI review" and item["minutes"] == 45 and item["attendees"] == ["pat@acme.example"] and item["from_meeting"] == str(meeting_id)
    await calendar.process_pending(db_session, FakeWorkspace(), NOW)
    invite = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.channel == INVITE))
    assert invite.invite["start"] == "2026-11-10T17:00:00Z" and "pat@acme.example" in invite.invite["attendees"] and "dana@acme.example" not in invite.invite["attendees"]


async def test_a_next_meeting_already_on_the_calendar_isnt_drafted_again(db_session):
    _, _, _, deal = await scene(db_session)
    await meeting(db_session, deal)
    await finish(db_session, await fake_run(db_session, deal, event=ENDED), {"assessment": {"suggested_updates": {"next_meeting": {"agreed": True}}}, "pack": {"invite": {"title": "Next"}}})
    assert (await db_session.get(DealStateRecord, deal.id)).pending_calendar == []
    await db_session.execute(text("DELETE FROM meetings WHERE deal_id = :id"), {"id": deal.id})
    await finish(db_session, await fake_run(db_session, deal, event=ENDED), {"assessment": {"suggested_updates": {"next_meeting": {"agreed": False}}}, "pack": {"invite": {"title": "Next"}}})
    assert (await db_session.get(DealStateRecord, deal.id)).pending_calendar == []


async def test_a_reply_is_read_from_its_classification_and_its_own_drafts_are_kept(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    await clear_runs(db_session)
    reply = {"classification": "answered_questions", "answers": [{"question": "Team size?", "answer": "40"}, "We use Workday"], "drafts": [{"prompt_key": "deal.thanks_answers", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Thanks Dana"}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": reply})
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.answers == [{"question": "Team size?", "answer": "40"}, {"answer": "We use Workday"}] and (await db_session.get(MeetingStateRecord, meeting_id)).answered_at == NOW
    assert await db_session.scalar(select(_d.subject).where(_d.deal_id == deal.id, _d.prompt_key == "deal.thanks_answers")) == "Thanks"
    # The run wrote its thank-you, so an agent isn't asked for another.
    assert await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT)) is None


async def test_a_thank_you_the_run_didnt_write_goes_to_whoever_answered(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await db_session.execute(text("INSERT INTO activities (id, deal_id, type, source, email_from, created_at) VALUES (:id, :deal, 'email', 'personal_sync', 'Dana Lee <dana@acme.example>', :at)"), {"id": uuid.uuid4(), "deal": deal.id, "at": NOW})
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": {"classification": "answered_questions", "answers": ["40"]}})
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.thanks_answers" and single.request["to"] == ["dana@acme.example"]


async def test_a_decline_waits_for_the_calendar_and_a_draft_that_promised_a_time_is_dropped(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    reply = {"classification": "decline", "drafts": [{"prompt_key": "deal.cancelled", "to": ["dana@acme.example"], "subject": "New times", "body": "Tuesday at 10?"}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": reply})
    assert await db_session.scalar(select(_d.id).where(_d.deal_id == deal.id)) is None
    assert (await db_session.get(DealStateRecord, deal.id)).pending_calendar[0]["kind"] == "cancelled"


async def test_an_answer_with_no_subject_takes_the_threads_and_answers_the_last_message(db_session):
    _, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example")  # the prospect who wrote
    await db_session.execute(text("INSERT INTO activities (id, deal_id, type, source, email_from, email_subject, email_message_id, created_at) VALUES (:id, :deal, 'email', 'personal_email_sync', 'dana@acme.example', 'Your intro', '<dana-1@acme.example>', :at)"), {"id": uuid.uuid4(), "deal": deal.id, "at": NOW})
    reply = {"classification": "other", "drafts": [{"prompt_key": "deal.reply", "to": ["dana@acme.example"], "subject": None, "thread_reply": True, "body": "Thanks Dana."}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY), {"reply": reply})
    row = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.reply"))
    assert row.subject == "Re: Your intro" and row.in_reply_to == "<dana-1@acme.example>" and row.why == "They wrote back, and this answers them."
    assert not [flag for flag in row.flags or [] if "subject" in flag]


@pytest.mark.parametrize("last", ["Your intro", "Re: Your intro", "RE: re: Your intro"])
async def test_a_threads_subject_only_ever_gets_one_re(db_session, last):
    _, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example")  # the prospect who wrote
    await db_session.execute(text("INSERT INTO activities (id, deal_id, type, source, email_from, email_subject, created_at) VALUES (:id, :deal, 'email', 'personal_email_sync', 'dana@acme.example', :subject, :at)"), {"id": uuid.uuid4(), "deal": deal.id, "subject": last, "at": NOW})
    reply = {"classification": "other", "drafts": [{"prompt_key": "deal.reply", "to": ["dana@acme.example"], "body": "Thanks Dana."}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY), {"reply": reply})
    assert await db_session.scalar(select(_d.subject).where(_d.deal_id == deal.id, _d.prompt_key == "deal.reply")) == "Re: Your intro"


async def test_an_email_with_no_subject_anywhere_says_so_before_anyone_approves_it(db_session):
    _, _, _, deal = await scene(db_session)
    reply = {"classification": "other", "drafts": [{"prompt_key": "deal.reply", "to": ["dana@acme.example"], "subject": "", "body": "Thanks Dana."}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY), {"reply": reply})
    row = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.reply"))
    assert row.subject is None and "It has no subject yet. Add one before approving." in row.flags


async def test_what_the_agent_wants_the_ae_to_know_reaches_them_once(db_session):
    ae, _, _, deal = await scene(db_session)
    reply = {"classification": "other", "ae_alert": "The MSA is waiting on their GC's signature."}
    for _ in range(2):
        await finish(db_session, await fake_run(db_session, deal, event=REPLY), {"reply": reply})
    bells = (await db_session.execute(text("SELECT title, body FROM notifications WHERE user_id = :id AND body = :body"), {"id": ae.user_id, "body": reply["ae_alert"]})).all()
    assert [row.title for row in bells] == [f"From their reply: {deal.name}"]


async def test_answers_with_the_runs_own_reply_dont_ask_for_a_second_thank_you(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    reply = {"classification": "answered_questions", "answers": [{"question": "Team size?", "choice": "b", "text": "40"}], "drafts": [{"prompt_key": "deal.reply", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Thanks Dana."}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": reply})
    assert await db_session.scalar(select(_d.id).where(_d.deal_id == deal.id, _d.prompt_key == "deal.reply")) is not None
    assert await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT)) is None


@pytest.mark.parametrize("output", [
    {"subject": "Thanks", "body": "Thanks Dana."},
    {"drafts": [{"prompt_key": "deal.thanks_answers", "subject": "Thanks", "body": "Thanks Dana."}]},
    {"drafts": [{"prompt_key": "something.else", "subject": "Thanks", "body": "Thanks Dana."}]},
], ids=["flat", "in a list", "in a list under another key"])
async def test_a_single_run_is_read_however_it_hands_back_its_draft(db_session, output):
    _, _, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal, event=REPLY)
    run.job_slot, run.request = SINGLE_SLOT, {"deal_id": str(deal.id), "prompt_key": "deal.thanks_answers", "to": ["dana@acme.example"]}
    await db_session.flush()
    await finish(db_session, run, output)
    row = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.thanks_answers"))
    assert row is not None and row.body == "Thanks Dana." and row.to_emails == ["dana@acme.example"]


async def test_a_single_run_with_no_draft_in_it_says_so(db_session):
    _, _, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal, event=REPLY)
    run.job_slot, run.request = SINGLE_SLOT, {"deal_id": str(deal.id), "prompt_key": "deal.thanks_answers"}
    await db_session.flush()
    await finish(db_session, run, {"drafts": []})
    assert await db_session.scalar(select(_d.id).where(_d.deal_id == deal.id)) is None


async def test_skipping_a_draft_waiting_on_pricing_clears_the_approvers_bell(db_session):
    ae, _, _, deal = await scene(db_session)
    await finish(db_session, await fake_run(db_session, deal, event=REPLY), {"reply": {"classification": "other", "drafts": [{"prompt_key": "deal.reply", "to": ["dana@acme.example"], "subject": "Pricing", "body": "It's $40,000 a year.", "contains_pricing": True}]}})
    row = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.reply"))
    assert row.status == "needs_pricing"
    await tell.bell(db_session, ae.user_id, "deal_cycle", "Pricing to approve", "It has pricing in it.", deal.id, NOW, dedupe=f"pricing:{row.id}:later")
    await drafts.skip(db_session, ae, row.id, NOW)
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE dedup_key LIKE :key AND dismissed_at IS NULL"), {"key": f"pricing:{row.id}%"}) == 0


async def test_writing_the_intro_clears_the_bell_that_said_there_wasnt_one(db_session):
    ae, _, _, deal = await scene(db_session)
    await tell.bell(db_session, ae.user_id, "deal_cycle", f"No intro yet: {deal.name}", "It needs something.", deal.id, NOW, dedupe=f"intro_missing:{deal.id}")
    run = await fake_run(db_session, deal, event=REPLY)
    run.job_slot, run.request = SINGLE_SLOT, {"deal_id": str(deal.id), "prompt_key": "deal.intro_email", "to": ["dana@acme.example"]}
    await db_session.flush()
    await finish(db_session, run, {"subject": "Hello", "body": "Looking forward to it."})
    assert await db_session.scalar(text("SELECT dismissed_at FROM notifications WHERE dedup_key = :key"), {"key": f"intro_missing:{deal.id}"}) is not None


async def test_a_reply_saying_something_else_only_saves_its_draft(db_session):
    _, _, _, deal = await scene(db_session)
    reply = {"classification": "other", "drafts": [{"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY), {"reply": reply})
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.pending_calendar == [] and await db_session.scalar(select(_d.subject).where(_d.deal_id == deal.id)) == "Hi"


async def test_new_attendees_can_be_addresses_and_beacons_own_people_arent_contacts(db_session):
    ae, _, _, deal = await scene(db_session)
    assert await replies.add_attendees(db_session, deal, ["pat@acme.example", {"email": ae.email}, {"name": "No address"}], NOW) == 1


async def test_a_loss_review_is_written_out_for_the_ae_and_its_date_kept_on_confirming(db_session):
    from gtm.modules.dealcycle import stages

    ae, _, _, deal = await scene(db_session, stage="closed_lost")
    detail = {"reason_category": "lost_to_competitor", "reason": "They chose a cheaper tool.", "evidence": ["Dana's email of 3 Nov"], "lessons": ["Bring ROI earlier"], "reengage_date": "2027-05-01", "nurture": True}
    await finish(db_session, await fake_run(db_session, deal, event=LOST), {"loss_review": detail})
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.loss_review.startswith("Why we lost (lost_to_competitor): They chose a cheaper tool.") and "- Bring ROI earlier" in state.loss_review and "Re-engage: 2027-05-01" in state.loss_review and "Nurture: yes" in state.loss_review
    assert state.loss_review_detail == detail and state.loss_review_confirmed_at is None
    await stages.confirm_loss_review(db_session, ae, deal.id, state.loss_review, NOW)
    assert deal.revisit_date.isoformat() == "2027-05-01"


# The before/after, in two parts.


async def test_a_before_and_after_in_two_parts_is_one_doc_with_charts_drawn_from_its_flow(db_session):
    _, _, _, deal = await scene(db_session)
    flow = {"today": [{"step": "Inbound data"}, {"step": 'Review "by hand"'}], "with_beacon": [{"step": "Inbound data", "type": "Beacon executes"}, {"step": "Review", "type": "Beacon + your sign-off"}]}
    parts = [
        {"prompt_key": "deal.before_after", "part": 2, "content_markdown": "## Stage tables\n| A |\n|---|\n| B |", "ae_checklist": ["Check step 3"]},
        {"prompt_key": "deal.before_after", "part": 1, "title": "Zellis before and after", "content_markdown": "## Their flow\nOne\n```mermaid\nflowchart LR\n X-->Y\n```", "flow": flow, "ae_checklist": ["Check step 3", "Confirm the owner"]},
    ]
    await finish(db_session, await fake_run(db_session, deal, event=ENDED), {"documents": {"documents": parts}})
    rows = (await db_session.scalars(select(_doc).where(_doc.deal_id == deal.id))).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.title == "Zellis before and after" and row.ae_checklist == ["Check step 3", "Confirm the owner"] and row.flags == []
    assert row.content_markdown.index("Their flow") < row.content_markdown.index("## Today") < row.content_markdown.index("## With Beacon") < row.content_markdown.index("Stage tables")
    assert "X-->Y" not in row.content_markdown and "#quot;by hand#quot;" in row.content_markdown and "fill:#d1fae5" in row.content_markdown and "fill:#dbeafe" in row.content_markdown
    google = FakeWorkspace()
    drawn: list[str] = []

    async def drawing(code: str) -> bytes:
        drawn.append(code)
        return b"png"

    assert await documents.make_pending(db_session, google, drawing, NOW) == 1
    assert len(drawn) == 2 and "mermaid" not in next(iter(google.docs.values()))["html"]


@pytest.mark.parametrize(("flow", "colours"), [
    ({"steps": [{"label": "One", "type": "Customer-owned"}, {"label": "Two", "type": "needs_more_detail"}]}, ("#ffedd5", "#fee2e2")),
    ({"before": {"nodes": [{"id": "a", "name": "One"}, {"id": "b", "name": "Two"}], "edges": [{"from": "b", "to": "a"}]}, "after": ["One", "Two"]}, ()),
    ({"today": "flowchart LR\n A-->B", "with_beacon": "```mermaid\nflowchart LR\n A-->C\n```"}, ()),
])  # fmt: skip
def test_the_flow_can_come_as_steps_nodes_or_mermaid(flow, colours):
    charts = mermaid.charts_from_flow(flow)
    assert charts is not None and "## Today" in charts and "## With Beacon" in charts
    assert all(colour in charts for colour in colours)


async def test_a_flow_that_cant_be_read_is_flagged_rather_than_failing(db_session):
    _, _, _, deal = await scene(db_session)
    parts = [{"prompt_key": "deal.before_after", "title": "Doc", "content_markdown": "Words", "flow": {"unknown": 1}}]
    await finish(db_session, await fake_run(db_session, deal, event=ENDED), {"documents": {"documents": parts}})
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    assert row.content_markdown == "Words" and "couldn't be read" in row.flags[0]


# The watch.


def _due(**fields):
    base = {"last_activity": NOW, "created_at": NOW - timedelta(days=30), "stage_since": NOW - timedelta(days=1), "stall_limit": 7, "meeting_times": [], "commitments_due": [], "now": NOW}
    return momentum.due_reasons(**{**base, **fields})


def test_what_makes_a_deal_due():
    assert _due() == []
    assert _due(last_activity=NOW - timedelta(days=4)) == []
    assert _due(last_activity=NOW - timedelta(days=5)) == ["no_activity"]
    assert _due(meeting_times=[("a", NOW + timedelta(hours=47), None)]) == ["meeting_soon:a"]
    assert _due(meeting_times=[("a", NOW + timedelta(hours=49), None)]) == []
    assert _due(meeting_times=[("a", NOW - timedelta(hours=3), NOW - timedelta(hours=2))]) == ["meeting_ended:a"]
    assert _due(meeting_times=[("a", NOW - timedelta(hours=24), None)]) == ["meeting_ended:a"]
    assert _due(meeting_times=[("a", NOW - timedelta(hours=30), None)]) == []
    assert _due(commitments_due=["c"]) == ["commitment_due:c"]
    assert _due(stage_since=NOW - timedelta(days=20)) == ["stage_stuck"]
    assert _due(stage_since=NOW - timedelta(days=20), stall_limit=None) == []


async def test_a_deal_with_nothing_due_gets_no_run_and_its_rules_still_update(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.stage_entered_at = MONDAY_SIX, MONDAY_SIX
    done = await momentum.daily_watch(db_session, MONDAY_SIX)
    assert done["watched"] >= 1 and await run_of(db_session, WATCH) is None
    assert (await db_session.get(DealStateRecord, deal.id)).watch_flags == ["No next meeting booked"]


def test_a_runs_flags_come_first_stamped_and_one_raised_again_isnt_kept_twice():
    first = intake._alerts_after(None, ["Budget frozen", {"text": "No buyer yet", "severity": "high"}], NOW)
    assert first == [{"text": "Budget frozen", "at": NOW.isoformat()}, {"text": "No buyer yet", "severity": "high", "at": NOW.isoformat()}]
    later = NOW + timedelta(days=1)
    second = intake._alerts_after([{"text": "From before stamps"}, *first], ["no buyer yet ", "A competitor came up"], later)
    assert [(item["text"], item.get("at")) for item in second] == [("no buyer yet ", later.isoformat()), ("A competitor came up", later.isoformat()), ("From before stamps", None), ("Budget frozen", NOW.isoformat())]
    assert len(intake._alerts_after([{"text": str(number)} for number in range(30)], ["New"], later)) == intake.MAX_ALERTS


async def test_a_watch_runs_flags_are_saved_stamped(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.stage_entered_at = MONDAY_SIX - timedelta(days=8), MONDAY_SIX
    await momentum.daily_watch(db_session, MONDAY_SIX)
    await intake.finish(db_session, await run_of(db_session, WATCH), status="succeeded", output={"prep": {"objective": "Re-open the thread"}, "alerts": ["Gone quiet"]}, error=None, now=MONDAY_SIX)
    assert (await db_session.get(DealStateRecord, deal.id)).alerts == [{"text": "Gone quiet", "at": MONDAY_SIX.isoformat()}]


async def test_a_due_deal_runs_once_and_not_again_until_something_changes(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.stage_entered_at = MONDAY_SIX - timedelta(days=8), MONDAY_SIX
    assert (await momentum.daily_watch(db_session, MONDAY_SIX))["runs"] == 1
    run = await run_of(db_session, WATCH)
    assert run.request["watch_reasons"] == ["no_activity"]
    await intake.finish(db_session, run, status="succeeded", output={"prep": {"objective": "Re-open the thread"}}, error=None, now=MONDAY_SIX)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.prep == {"objective": "Re-open the thread"} and state.watched_key == run.request["watch_key"] and state.assessment is None

    next_day = MONDAY_SIX + timedelta(days=1)
    await db_session.execute(text("UPDATE deal_cycle_settings SET last_watch_on = NULL"))
    done = await momentum.daily_watch(db_session, next_day)
    assert done["due"] >= 1 and done["runs"] == 0

    await meeting(db_session, deal, when=next_day + timedelta(days=1))
    await db_session.execute(text("UPDATE deal_cycle_settings SET last_watch_on = NULL"))
    assert (await momentum.daily_watch(db_session, next_day + timedelta(hours=1)))["runs"] == 1


async def test_a_run_that_failed_is_tried_again_tomorrow(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.stage_entered_at = MONDAY_SIX - timedelta(days=6), MONDAY_SIX
    await momentum.daily_watch(db_session, MONDAY_SIX)
    await intake.finish(db_session, await run_of(db_session, WATCH), status="no_result", output=None, error="It never came back", now=MONDAY_SIX)
    await db_session.execute(text("UPDATE deal_cycle_settings SET last_watch_on = NULL"))
    assert (await momentum.daily_watch(db_session, MONDAY_SIX + timedelta(days=1)))["runs"] == 1


async def test_the_watch_covers_a_deal_from_before_the_deal_cycle_and_a_commitment_due_makes_it_run(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.created_at, deal.last_activity_at, deal.stage_entered_at = datetime(2025, 1, 1), MONDAY_SIX, MONDAY_SIX
    (await store.settings_of(db_session)).started_at = MONDAY_SIX
    db_session.add(CommitmentRecord(id=uuid.uuid4(), deal_id=deal.id, owner_side="beacon", text="Send the ROI", due_at=MONDAY_SIX + timedelta(hours=2), status="open", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    assert (await momentum.daily_watch(db_session, MONDAY_SIX))["runs"] == 1
    assert (await run_of(db_session, WATCH)).request["watch_reasons"][0].startswith("commitment_due:")


async def test_a_deal_past_its_stage_limit_runs(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.stage_entered_at = MONDAY_SIX, MONDAY_SIX - timedelta(days=20)
    assert (await momentum.daily_watch(db_session, MONDAY_SIX))["runs"] == 1
    assert (await run_of(db_session, WATCH)).request["watch_reasons"] == ["stage_stuck"]


async def test_the_watch_run_is_told_why_and_gets_the_prep_prompt(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    run = await fake_run(db_session, deal, event=WATCH, watch_reasons=["no_activity"])
    data = json.loads((await payload.build(db_session, run, NOW))["data"])
    assert data["event"] == "deal_watch" and data["watch_reasons"] == ["no_activity"] and {"deal.deal_note", "deal.next_meeting_prep"} <= set(data["prompts"])


async def test_a_deal_moved_to_demo_scheduled_gets_its_brief_once_with_no_invite(db_session):
    _, _, _, deal = await scene(db_session)
    deal.stage_entered_at = NOW
    assert await meetings.scan_moved_to_demo(db_session, NOW - timedelta(days=1), NOW) == 1
    assert (await run_of(db_session, BOOKED)).request.get("meeting_id") is None
    await clear_runs(db_session)
    assert await meetings.scan_moved_to_demo(db_session, NOW - timedelta(days=1), NOW) == 0
    assert await meetings.scan_moved_to_demo(db_session, None, NOW) == 0


async def test_a_deal_already_in_demo_scheduled_before_the_deal_cycle_isnt_asked_about(db_session):
    _, _, _, deal = await scene(db_session)
    deal.stage_entered_at = NOW - timedelta(days=10)
    assert await meetings.scan_moved_to_demo(db_session, NOW - timedelta(days=1), NOW) == 0


# The invite's times.


async def test_a_meetings_end_comes_from_the_invite_and_follows_it(db_session):
    _, _, _, deal = await scene(db_session)
    start = NOW + timedelta(days=2)
    meeting_id = await _meeting_row(db_session, title="Acme", company_id=deal.company_id, deal_id=deal.id, scheduled_at=start, ends_at=start + timedelta(minutes=25), time_zone="Europe/London", status="scheduled", external_source="google_calendar", external_source_id="gcal:ev1", attendees=[], created_at=NOW)
    await meetings.scan_booked(db_session, NOW)
    state = await db_session.get(MeetingStateRecord, meeting_id)
    assert state.ends_at == start + timedelta(minutes=25)
    await db_session.execute(text("UPDATE meetings SET ends_at = :end WHERE id = :id"), {"end": start + timedelta(minutes=50), "id": meeting_id})
    await meetings.keep_in_step(db_session, NOW)
    assert state.ends_at == start + timedelta(minutes=50)


@pytest.mark.parametrize(("place", "zone"), [("London, United Kingdom", "Europe/London"), ("Bengaluru, India", "Asia/Kolkata"), ("Austin, TX", "America/Chicago")])
async def test_the_prospects_zone_is_the_contacts_location(db_session, place, zone):
    _, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example", enrichment_data={"prospecting": {"location": place}})
    assert await zones.prospect_zone(db_session, deal, [{"email": "dana@acme.example"}]) == zone


async def test_the_prospects_zone_falls_back_to_hq_then_pacific(db_session):
    _, _, company, deal = await scene(db_session)
    assert await zones.prospect_zone(db_session, deal) == "America/Los_Angeles"
    (await db_session.get(AccountRecord, company)).headquarters = "Paris, France"
    await db_session.flush()
    assert await zones.prospect_zone(db_session, deal) == "Europe/Paris"
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example", timezone="Asia/Tokyo")
    assert await zones.prospect_zone(db_session, deal, [{"email": "dana@acme.example"}]) == "Asia/Tokyo"


async def test_the_day_before_follow_up_is_on_the_prospects_morning(db_session):
    _, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example", timezone="Asia/Kolkata")
    # 03:00 in Kolkata on Friday 6 Nov, so their day before is Thursday 5 Nov.
    await meeting(db_session, deal, when=datetime(2026, 11, 5, 21, 30), attendees=[{"email": "dana@acme.example"}])
    await meetings.scan_booked(db_session, NOW)
    await clear_runs(db_session)
    # 09:00 in Kolkata on the 4th: a day early. In Pacific that was already the 4th, the day it'd have chased.
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 4, 3, 30)))["followups"] == 0
    # 07:30 in Kolkata on the 5th: not yet morning there.
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 5, 2, 0)))["followups"] == 0
    await clear_runs(db_session)
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 5, 3, 0)))["followups"] == 1


async def test_a_reschedule_keeps_the_meetings_length_reads_their_clock_and_invites_on_the_events_zone(db_session):
    ae, _, company, deal = await scene(db_session, with_sdr=False)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example", timezone="Europe/London")
    start = NOW + timedelta(days=2)
    meeting_id = await _meeting_row(db_session, title="Acme", company_id=deal.company_id, deal_id=deal.id, scheduled_at=start, ends_at=start + timedelta(minutes=45), time_zone="America/New_York", status="scheduled", external_source="google_calendar", external_source_id="gcal:ev2", attendees=[{"email": "dana@acme.example"}, {"email": ae.email.lower()}], created_at=NOW)
    await meetings.scan_booked(db_session, NOW)
    await clear_runs(db_session)
    # No offset, so it's 15:00 where Dana is.
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": {"classification": "reschedule", "proposed_slots": ["2026-11-06T15:00:00"]}})
    await calendar.process_pending(db_session, FakeWorkspace(), NOW)
    invite = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.channel == INVITE))
    assert invite.invite["start"] == "2026-11-06T15:00:00Z" and invite.invite["end"] == "2026-11-06T15:45:00Z" and invite.invite["time_zone"] == "America/New_York" and "America/New_York" in invite.body
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert "Europe/London" in single.request["instruction"]
    google = FakeWorkspace()
    await drafts._send_invite(invite, google)
    assert google.events[0]["start"]["timeZone"] == "America/New_York"


async def test_offered_slots_are_working_hours_where_the_prospect_is(db_session):
    _, _, company, deal = await scene(db_session, with_sdr=False)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example", timezone="Asia/Kolkata")
    meeting_id = await meeting(db_session, deal, attendees=[{"email": "dana@acme.example"}])
    (await store.state_of(db_session, deal.id)).pending_calendar = [{"kind": "cancelled", "meeting_id": str(meeting_id)}]
    await calendar.process_pending(db_session, FakeWorkspace(), NOW)
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert "Asia/Kolkata" in single.request["instruction"]
    assert all(9 <= zones.in_zone(datetime.fromisoformat(slot.removesuffix("Z")), "Asia/Kolkata").hour < 17 for slot in single.request["slots"])


def test_a_calendar_event_keeps_its_end_and_zone():
    from app.clients.google_calendar import _parse_event

    event = _parse_event({"id": "e1", "summary": "Call", "start": {"dateTime": "2026-11-05T10:00:00-08:00", "timeZone": "America/Los_Angeles"}, "end": {"dateTime": "2026-11-05T10:25:00-08:00", "timeZone": "America/Los_Angeles"}})
    assert event.time_zone == "America/Los_Angeles" and (event.end_dt - event.start_dt).seconds == 1500


# Pricing, in order.


async def _approvers(session):
    john, rakesh = await person(session, "sales_head", "John"), await person(session, "admin", "Rakesh")
    settings = await store.settings_of(session)
    settings.pricing_approvers = [john.email.lower(), rakesh.email.lower()]
    return john, rakesh


async def _bells(session, user):
    return (await session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = 'deal_pricing_approval'"), {"id": user.user_id})).scalar()


async def test_pricing_goes_to_john_then_rakesh_who_gives_the_final_approval(db_session):
    ae, _, _, deal = await scene(db_session)
    john, rakesh = await _approvers(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "It's $40,000 a year."}, NOW)
    assert draft.status == NEEDS_PRICING and await _bells(db_session, john) == 1 and await _bells(db_session, rakesh) == 0
    with pytest.raises(Forbidden):
        await drafts.approve_pricing(db_session, ae, draft.id, NOW)
    card = (await views.page(db_session, john, rep_id=None, now=NOW)).cards[0]
    assert card.can_approve_pricing and card.pricing_waiting_on == "John" and not card.pricing_first_approved

    await drafts.approve_pricing(db_session, john, draft.id, NOW)
    assert draft.status == NEEDS_PRICING and draft.pricing_first_by_id == john.user_id and draft.pricing_approved_at is None and await _bells(db_session, rakesh) == 1
    with pytest.raises(Conflict):
        await drafts.approve(db_session, ae, draft.id, NOW)
    with pytest.raises(Conflict):
        await drafts.approve_pricing(db_session, john, draft.id, NOW)
    assert not (await views.page(db_session, john, rep_id=None, now=NOW)).cards[0].can_approve_pricing
    final = (await views.page(db_session, rakesh, rep_id=None, now=NOW)).cards[0]
    assert final.can_approve_pricing and final.pricing_first_approved and final.pricing_waiting_on == "Rakesh"

    await drafts.approve_pricing(db_session, rakesh, draft.id, NOW)
    assert draft.status == DRAFT and draft.pricing_approved_by_id == rakesh.user_id


async def test_rakesh_can_give_the_final_approval_if_john_is_away(db_session):
    _, _, _, deal = await scene(db_session)
    _, rakesh = await _approvers(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "It's $40,000 a year."}, NOW)
    await drafts.approve_pricing(db_session, rakesh, draft.id, NOW)
    assert draft.status == DRAFT


async def test_editing_a_price_starts_the_approvals_over(db_session):
    ae, _, _, deal = await scene(db_session)
    john, _ = await _approvers(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "It's $40,000 a year."}, NOW)
    await drafts.approve_pricing(db_session, john, draft.id, NOW)
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(body="It's $30,000 a year."), NOW)
    assert draft.pricing_first_at is None and draft.status == NEEDS_PRICING


async def test_a_document_with_pricing_needs_both_too(db_session):
    ae, _, _, deal = await scene(db_session)
    john, rakesh = await _approvers(db_session)
    row = DealDocumentRecord(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.pilot_proposal", title="Pilot", content_markdown="$10,000", owner_id=ae.user_id, status="ready", pricing_required=True, created_at=NOW, updated_at=NOW)
    db_session.add(row)
    await db_session.flush()
    await drafts.approve_document_pricing(db_session, john, row.id, NOW)
    assert row.pricing_approved_at is None and row.pricing_first_by_id == john.user_id
    with pytest.raises(Conflict):
        await drafts.approve_document(db_session, ae, row.id, NOW)
    await drafts.approve_document_pricing(db_session, rakesh, row.id, NOW)
    assert (await drafts.approve_document(db_session, ae, row.id, NOW)).status == "approved"


def test_with_nobody_listed_pricing_waits_on_nobody_rather_than_breaking_the_page():
    assert views._waiting_on([], None, {}) is None and views._waiting_on(["a@x"], None, {"a@x": "Ann"}) == "Ann" and views._waiting_on(["a@x", "b@x"], NOW, {}) == "b@x"


def test_calendar_write_is_only_asked_for_once_its_turned_on(monkeypatch):
    from app.services import gmail_oauth

    monkeypatch.setattr(gmail_oauth.settings, "GOOGLE_CALENDAR_WRITE_SCOPE", False)
    assert "calendar.events" not in gmail_oauth.build_gmail_connect_url("state") and "calendar.readonly" in gmail_oauth.build_gmail_connect_url("state")
    monkeypatch.setattr(gmail_oauth.settings, "GOOGLE_CALENDAR_WRITE_SCOPE", True)
    assert "calendar.events" in gmail_oauth.build_gmail_connect_url("state")


# Deal folders.


async def test_a_new_deal_folder_is_shared_with_john_and_annie(db_session):
    ae, _, _, deal = await scene(db_session)
    settings = await store.settings_of(db_session)
    settings.document_editors = ["john@beacon.li", "annie@beacon.li"]
    state = await store.state_of(db_session, deal.id)
    db_session.add(DealDocumentRecord(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.tech_answers", title="One", content_markdown="Words", owner_id=ae.user_id, status="pending", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    google = FakeWorkspace()
    assert await documents.make_pending(db_session, google, picture, NOW) == 1
    assert google.shared[state.drive_folder_id] == ["john@beacon.li", "annie@beacon.li"] and state.folder_shared_at == NOW
    db_session.add(DealDocumentRecord(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.tech_answers", title="Two", content_markdown="Words", owner_id=ae.user_id, status="pending", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    await documents.make_pending(db_session, google, picture, NOW)
    assert google.shared[state.drive_folder_id] == ["john@beacon.li", "annie@beacon.li"]


async def test_a_folder_google_wont_share_still_gets_its_document_and_tries_again(db_session):
    ae, _, _, deal = await scene(db_session)
    (await store.settings_of(db_session)).document_editors = ["john@beacon.li"]
    state = await store.state_of(db_session, deal.id)
    db_session.add(DealDocumentRecord(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.tech_answers", title="One", content_markdown="Words", owner_id=ae.user_id, status="pending", created_at=NOW, updated_at=NOW))
    await db_session.flush()

    class WontShare(FakeWorkspace):
        async def share_with_editors(self, user_id, file_id, emails):
            raise GoogleError("Google refused sharing a folder (403).", status=403)

    assert await documents.make_pending(db_session, WontShare(), picture, NOW) == 1
    assert state.folder_shared_at is None and state.drive_folder_id


async def test_a_roi_model_not_in_dollars_is_flagged(db_session):
    from tests.gtm.deal_cycle_helpers import full_google
    from gtm.modules.sales_library import sync as library_sync

    ae, _, _, deal = await scene(db_session)
    google = full_google()
    await library_sync.sync(db_session, google, NOW, by_id=ae.user_id)
    await finish(db_session, await fake_run(db_session, deal, event=ENDED), {"documents": {"documents": [], "roi_model": {"currency": "GBP", "inputs": [{"label": "Implementation team size", "value": 110}]}}})
    await documents.make_pending(db_session, google, picture, NOW)
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    assert any("in GBP" in flag for flag in row.flags)


# Links and claims.


async def test_a_link_that_failed_its_check_is_taken_off_whichever_way_its_named(db_session):
    link, video = "https://docs.google.com/document/d/broken/edit", "https://www.youtube.com/watch?v=broken"
    db_session.add(LibraryItemRecord(motion="M1", tab="M1", row=1, name="Broken deck", status="Live", link=link, audience="client", link_ok=False, row_hash="a", first_seen_at=NOW, updated_at=NOW))
    db_session.add(LibraryItemRecord(motion="M1", tab="M1", row=2, name="Draft deck", status="Draft", link="https://docs.google.com/document/d/draft/edit", audience="client", row_hash="b", first_seen_at=NOW, updated_at=NOW))
    db_session.add(ProofPointRecord(industry="HRMS", client="Darwinbox", video_name="Broken video", video_link=video, link_ok=False, row_hash="c", first_seen_at=NOW, updated_at=NOW))
    await db_session.flush()
    for raw in ([{"name": "Broken deck", "url": link}], [{"name": "Broken deck", "url": "https://docs.google.com/document/d/brokeN/edit"}], [{"name": "Broken video", "url": video}], [{"name": "Broken video", "url": "https://youtu.be/nope"}]):
        kept, flags = await guards.clean_attachments(db_session, raw)
        assert kept == [] and "failed the check" in flags[0]
    kept, flags = await guards.clean_attachments(db_session, [{"name": "Draft deck", "url": "https://docs.google.com/document/d/draft/edit"}])
    assert kept == [] and "as Draft" in flags[0]


@pytest.mark.parametrize("claim", ["We're ISO 42001 certified", "iso/iec 42001", "ISO42001"])
async def test_iso_42001_in_a_draft_is_flagged(db_session, claim):
    _, _, _, deal = await scene(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": claim}, NOW)
    assert any("ISO 42001" in flag for flag in draft.flags)


async def test_a_document_claiming_iso_42001_is_flagged(db_session):
    _, _, _, deal = await scene(db_session)
    await finish(db_session, await fake_run(db_session, deal, event=ENDED), {"documents": {"documents": [{"prompt_key": "deal.tech_answers", "title": "Answers", "content_markdown": "ISO 42001 and SOC 2"}]}})
    assert any("ISO 42001" in flag for flag in (await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))).flags)


# The briefing, with no webhook yet.


async def test_with_no_briefing_webhook_the_chat_post_is_skipped_and_the_ae_still_hears(db_session):
    ae, _, _, deal = await scene(db_session)
    await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    await finish(db_session, await run_of(db_session, BOOKED), {"brief": {"brief_markdown": "Long", "highlights_text": "Short"}})
    sends = {row.channel: row for row in (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.highlights"))).all()}
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "ae_daily_briefing"))
    assert space is not None and space.webhook_sealed is None
    url, problem = await delivery.chat_target(db_session, sends["chat"])
    assert url is None and "no webhook" in problem
    assert sends["email"].recipients == [ae.email.lower()]
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = 'deal_brief_ready'"), {"id": ae.user_id})).scalar() == 1


# Flowcharts.


def test_each_prompt_links_its_own_flowchart_and_neither_is_the_spec():
    assert flowchart_for("Pre-meeting: account brief").key == "pre_meeting" and flowchart_for("After meeting: documents").key == "full_cycle" and flowchart_for("Keep it moving").key == "full_cycle"
    assert all("drive.google.com/file" in chart.url and "14cjEdNMwKZMCA80" not in chart.url for chart in FLOWCHARTS.values())


async def test_the_flowcharts_are_drawn_once_and_a_failure_still_gives_the_link(monkeypatch):
    monkeypatch.setattr(flowcharts, "_drawn", {})
    drawn: list[str] = []

    async def drawing(code: str) -> bytes:
        drawn.append(code)
        return b"png"

    first = await flowcharts.images(drawing)
    assert [chart.key for chart in first.charts] == ["pre_meeting", "full_cycle"] and all(chart.image.startswith("data:image/png;base64,") and chart.error is None for chart in first.charts)
    assert "Meeting booked" in drawn[0] and "Escalation ladder" in drawn[1]
    await flowcharts.images(drawing)
    assert len(drawn) == 2

    async def broken(code: str) -> bytes:
        raise MermaidError("mermaid-cli isn't installed on this server.")

    monkeypatch.setattr(flowcharts, "_drawn", {})
    failed = await flowcharts.images(broken)
    assert all(chart.image is None and chart.error and chart.source_url for chart in failed.charts)


def test_a_flowchart_source_exists_for_each_chart():
    assert all((flowcharts._FOLDER / f"{key}.mmd").read_text().startswith("flowchart") for key in FLOWCHARTS)


def test_contract_says_which_replies_count_as_positive():
    assert contract.ANSWERED in contract.POSITIVE and contract.DECLINE not in contract.POSITIVE


def test_prep_in_a_block_is_unwrapped_and_its_momentum_reason_is_kept():
    reading = contract.read({"prep": {"prep": {"objective": "Agree a pilot"}, "deal_note": {"stands": "Waiting"}, "momentum": "stalled", "momentum_reason": "No reply in two weeks", "alerts": ["Risk"]}})
    assert reading.prep == {"objective": "Agree a pilot"}
    assert reading.deal_note == {"stands": "Waiting"} and reading.momentum == "stalled" and reading.alerts == ["Risk"]
    assert reading.momentum_reason == "No reply in two weeks" and reading.unread == []


def test_a_saved_prep_block_reads_the_same_and_a_flat_one_is_untouched():
    assert contract.unwrap_prep({"prep": {"objective": "Agree a pilot"}, "deal_note": "Waiting"}) == {"objective": "Agree a pilot"}
    assert contract.unwrap_prep({"objective": "Agree a pilot"}) == {"objective": "Agree a pilot"}
    assert contract.unwrap_prep(None) is None


async def test_a_run_with_no_invite_tells_whoever_sends_the_intro_why_there_isnt_one(db_session):
    ae, sdr, _, deal = await scene(db_session)
    output = {"brief": "Brief", "highlights": "Highlights", "intro": {"drafts": [], "missing_collateral": ["meeting title", "date", "attendees"]}}
    await finish(db_session, await fake_run(db_session, deal, event=BOOKED), output)
    who = sdr.user_id if deal.sdr_id else ae.user_id
    told = (await db_session.execute(text("SELECT title, body FROM notifications WHERE user_id = :id AND title LIKE 'No intro yet%'"), {"id": who})).all()
    assert len(told) == 1 and "meeting title; date; attendees." in told[0].body and "when the invite is on the deal" in told[0].body


def test_a_written_intro_says_nothing_about_what_was_missing():
    reading = contract.read({"intro": {"drafts": [{"prompt_key": "deal.intro_email", "to": ["a@b.example"], "subject": "Hi", "body": "Hello"}], "missing_collateral": ["explainer video"]}})
    assert reading.intro_missing is None


async def test_a_test_prospect_is_marked_as_a_stand_in_and_the_meeting_source_goes_to_the_agent(db_session):
    _, _, company, deal = await scene(db_session)
    deal.meeting_booked_from = "linkedin"
    await make_prospect(db_session, company, email="rakesh+tp1@beacon.li", first_name="Alex", last_name="Morgan")
    await make_prospect(db_session, company, email="dana@acme.example", first_name="Dana", last_name="Reed")
    data = json.loads((await payload.build(db_session, await fake_run(db_session, deal, event=BOOKED), NOW))["data"])
    people = {person["email"]: person for person in data["contacts"]}
    assert people["rakesh+tp1@beacon.li"]["test_stand_in"] and "test_stand_in" not in people["dana@acme.example"]
    assert data["deal"]["meeting_booked_from"] == "linkedin"


def test_a_loss_review_reads_evidence_sent_as_objects():
    text = contract.loss_text({"reason": "Timing", "evidence": [{"source": "Stage note", "quote_or_fact": "Lost on timing", "date": "2026-11-01"}, "Plain line"], "lessons": [{"lesson": "Ask sooner"}]})
    assert "- Lost on timing (Stage note, 2026-11-01)" in text and "- Plain line" in text and "- Ask sooner" in text and "{" not in text


def test_an_email_never_shows_markdown_links_or_lists_a_link_twice():
    assert plain_links("See our [explainer video](https://x.example/v) and https://x.example/d.") == "See our explainer video (https://x.example/v) and https://x.example/d."
    assert plain_links("[https://x.example/v](https://x.example/v)") == "https://x.example/v"
    raw = build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="See [video](https://x.example/v)")
    sent = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=email.policy.default)
    assert sent.get_body(preferencelist=("plain",)).get_content().strip() == "See video (https://x.example/v)"
    row = SimpleNamespace(body="See [video](https://x.example/v)", attachments=[{"name": "video", "url": "https://x.example/v"}, {"name": "deck", "url": "https://x.example/d"}])
    assert drafts._with_attachments(row) == "See [video](https://x.example/v)\n\n- [deck](https://x.example/d)"


def _sent(raw):
    return email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=email.policy.default)


def test_a_deal_email_links_the_words_with_a_plain_copy_beside_it():
    body = 'Hi Dana,\n\nSee our [explainer video](https://x.example/v?a=1&b=2) & https://x.example/d.\n<b>Not bold</b> [bad](javascript:alert(1))'
    sent = _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body=body))
    assert sent.is_multipart() and sent.get_content_type() == "multipart/alternative"
    plain = sent.get_body(preferencelist=("plain",)).get_content()
    assert "explainer video (https://x.example/v?a=1&b=2)" in plain and "<a " not in plain
    markup = sent.get_body(preferencelist=("html",)).get_content()
    assert '<a href="https://x.example/v?a=1&amp;b=2">explainer video</a> &amp; <a href="https://x.example/d">https://x.example/d</a>.' in markup
    assert "Hi Dana,<br>\n<br>\nSee our" in markup and "&lt;b&gt;Not bold&lt;/b&gt;" in markup and "<b>" not in markup and 'href="javascript' not in markup
    assert "<img" not in markup and "style=" not in markup


def test_a_deal_email_shows_bold_and_the_plain_copy_doesnt_show_the_stars():
    body = "**1)** Team size\n**a)** under 20  **b)** <20-50>\nAnd **[a video](https://x.example/v)**"
    sent = _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body=body))
    markup = sent.get_body(preferencelist=("html",)).get_content()
    assert "<strong>1)</strong> Team size<br>" in markup and "<strong>a)</strong> under 20  <strong>b)</strong> &lt;20-50&gt;" in markup
    assert '<strong><a href="https://x.example/v">a video</a></strong>' in markup and "**" not in markup
    plain = sent.get_body(preferencelist=("plain",)).get_content()
    assert "1) Team size\na) under 20  b) <20-50>" in plain and "a video (https://x.example/v)" in plain and "**1" not in plain
    assert _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="**1)** Team size")).is_multipart()
    assert plain_links("**1)** Team size") == "1) Team size"


def test_only_a_body_with_formatting_gets_an_html_part():
    assert not _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="Thanks Dana.")).is_multipart()
    assert not _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="See https://x.example/d")).is_multipart()
    assert _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="See [video](https://x.example/v)")).is_multipart()
    assert _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="Three things:\n- one\n- two")).is_multipart()


def test_lists_go_as_real_lists_with_plain_lines_beside_them():
    body = "Three things:\n- one\n- **two**\n\nThen:\n1. first\n2. [second](https://x.example/s)\n\nBest,\nSam"
    sent = _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body=body))
    markup = sent.get_body(preferencelist=("html",)).get_content()
    assert "Three things:\n<ul><li>one</li><li><strong>two</strong></li></ul>\nThen:\n<ol><li>first</li><li><a href=\"https://x.example/s\">second</a></li></ol>\nBest,<br>\nSam" in markup
    assert "style=" not in markup and "<img" not in markup
    plain = sent.get_body(preferencelist=("plain",)).get_content()
    assert "- one\n- two\n\nThen:\n1. first\n2. second (https://x.example/s)" in plain and "**" not in plain


def test_a_numbered_list_keeps_where_it_starts_but_the_intro_emails_shape_isnt_a_list():
    numbered = _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="3. third\n4. fourth")).get_body(preferencelist=("html",)).get_content()
    assert '<ol start="3">' in numbered
    intro = _sent(build_raw(from_email="a@b.example", from_name=None, to="c@d.example", subject="S", body="**1)** Length\n**a)** short")).get_body(preferencelist=("html",)).get_content()
    assert "<ol" not in intro and "<strong>1)</strong> Length" in intro



async def test_a_corrected_answer_replaces_the_old_one_for_that_question(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    first = {"classification": "answered_questions", "answers": [{"question": "Team size?", "text": "40"}, {"question": "Which HRIS?", "text": "Workday"}, "No question here"]}
    second = {"classification": "answered_questions", "answers": [{"question": "team size? ", "text": "45"}, "Another without one"]}
    for reply in (first, second):
        await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": reply})
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.answers == [{"question": "team size? ", "text": "45"}, {"question": "Which HRIS?", "text": "Workday"}, {"answer": "No question here"}, {"answer": "Another without one"}]


@pytest.mark.parametrize(("said", "kept"), [
    ("Re: Re: Re: Beacon + SD Worx", "Re: Beacon + SD Worx"),
    ("RE: re:Beacon + SD Worx", "Re: Beacon + SD Worx"),
    ("Re: Beacon + SD Worx", "Re: Beacon + SD Worx"),
    ("Beacon + SD Worx", "Beacon + SD Worx"),
    ("Regarding your rollout", "Regarding your rollout"),
])
async def test_a_reply_subject_carries_one_re_however_the_agent_wrote_it(db_session, said, kept):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    reply = {"classification": "answered_questions", "answers": ["40"], "drafts": [{"prompt_key": "deal.thanks_answers", "to": ["dana@acme.example"], "subject": said, "body": "Thanks Dana"}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": reply})
    assert await db_session.scalar(select(_d.subject).where(_d.deal_id == deal.id, _d.prompt_key == "deal.thanks_answers")) == kept


@pytest.mark.parametrize("output", [
    {"reply": {"classification": "answered_questions", "drafts": [{"prompt_key": "deal.reply", "subject": "Re: Hi", "body": "Rewritten"}]}},
    {"drafts": [{"prompt_key": "deal.reply", "subject": "Re: Hi", "body": "Rewritten"}]},
    {"prompt_key": "deal.reply", "subject": "Re: Hi", "body": "Rewritten"},
])
async def test_a_rewrite_is_found_wherever_the_agent_put_it(output):
    assert intake._the_one_written(output, "deal.reply")["body"] == "Rewritten"


async def test_a_rewrite_with_no_words_anywhere_stays_as_it_came():
    output = {"reply": {"classification": "other", "drafts": []}}
    assert intake._the_one_written(output, "deal.reply") == output


async def test_a_draft_being_rewritten_cant_be_approved_until_its_new_words_arrive(db_session):
    _, sdr, _, deal = await scene(db_session)  # Thanks for the answers is the SDR's to send (spec 52).
    meeting_id = await meeting(db_session, deal)
    reply = {"classification": "answered_questions", "answers": ["40"], "drafts": [{"prompt_key": "deal.thanks_answers", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Thanks Dana"}]}
    await finish(db_session, await fake_run(db_session, deal, event=REPLY, meeting_id=str(meeting_id)), {"reply": reply})
    draft = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.thanks_answers"))
    draft.drafting_run_id = (await fake_run(db_session, deal, event=REPLY)).id
    await db_session.flush()
    with pytest.raises(Conflict, match="being rewritten"):
        await drafts.approve(db_session, sdr, draft.id, NOW)
    draft.drafting_run_id = None
    await db_session.flush()
    assert (await drafts.approve(db_session, sdr, draft.id, NOW)).status == "approved"
