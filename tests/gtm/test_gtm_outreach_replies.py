"""A reply to a campaign email: the agent reads it, the rep decides, and only an opt-out acts by itself (spec 22.5 and 24)."""
from __future__ import annotations

from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import actions, page, pauses, replies, replies_elsewhere, touches
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import ReplyChoice
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import DRAFTER_SLOT, REPLY_HOLD, REPLY_SLOT
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences import views as sequence_views
from gtm.modules.sequences.vocabulary import OPEN_RUN
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents
from tests.gtm.test_gtm_outreach import admin_actor, company_for, person, rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, fresh, gmail, moment, read_mail, reachable, rep_actor_like, sent_scene, tick, workspace_in_utc  # noqa: F401

_d = OutreachDraftRecord


@pytest.fixture(autouse=True)
def automatic(monkeypatch):
    monkeypatch.setattr(replies.queueing, "automatic_allowed", lambda: True)


async def replied(session, gmail: FakeGmail, *, body: str = "Tell me more"):  # noqa: F811
    """They've written back, and the agent has been asked."""
    await wire_agents(session, REPLY_SLOT)
    rep, contact_id, enrollment, draft, inbox = await sent_scene(session, gmail)
    address = (await session.get(ProspectRecord, contact_id)).email
    gmail.arrives("r1", thread_id=draft.gmail_thread_id, from_=f"Dana <{address}>", subject="Re: Quick question", message_id="<r1@x>", text_body=body)
    await read_mail(session, gmail, moment(hour=15))
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT).order_by(StudioRunRecord.queued_at.desc()).limit(1))
    return rep, contact_id, enrollment, draft, inbox, run


async def read_as(session, run: StudioRunRecord, **output):
    await replies.finish(session, run, status="succeeded", output={"confidence": 0.9, "summary": "Wants to know more", "reason": "Pause campaign: they asked a question", **output}, error=None, now=moment(hour=15))
    await session.flush()


async def decisions(session, rep):
    return await replies.for_rep(session, rep.user_id)


async def open_steps(session, enrollment):
    return (await session.scalars(select(_d).where(_d.enrollment_id == enrollment.id, _d.channel == "email", _d.sent_at.is_(None)).execution_options(populate_existing=True))).all()


async def test_a_reply_holds_the_campaign_and_the_agent_gets_the_thread(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, draft, inbox, run = await replied(db_session, gmail)
    await fresh(db_session, enrollment)
    assert enrollment.status == "paused" and enrollment.pause_reason == REPLY_HOLD and enrollment.stop_reason is None and enrollment.replied_at is None
    assert run.status == "queued" and run.request["contact_id"] == str(contact_id) and run.request["rfc"] == "<r1@x>"
    assert all(step.status == "held" and step.hold_reason == REPLY_HOLD for step in await open_steps(db_session, enrollment))
    row = (await db_session.execute(text("SELECT content, metadata FROM activities WHERE email_message_id = '<r1@x>'"))).one()
    assert row.content == "Tell me more" and row.metadata["event"] == "reply_received" and row.metadata["event_type"] == "reply_received"

    studio = FakeStudio()
    await runs.tick(db_session, studio, moment(hour=15) + timedelta(minutes=1))
    assert studio.agent_calls[0]["agent_id"] == f"agent-{REPLY_SLOT}"
    sent = studio.started[0][1]
    assert sent["mode"] == "reply" and sent["channel"] == "email" and sent["reply_text"] == "Tell me more" and sent["subject"] == "Re: Quick question" and sent["crm_run_id"] == str(run.id)
    assert [item["subject"] for item in sent["thread"]] == ["Quick question"] and "Hello Dana" in sent["thread"][0]["body"] and sent["context"]


async def test_with_no_agent_a_reply_ends_the_campaign_as_before(db_session, gmail, monkeypatch):  # noqa: F811
    _, contact_id, enrollment, draft, _ = await sent_scene(db_session, gmail)
    address = (await db_session.get(ProspectRecord, contact_id)).email
    gmail.arrives("r1", thread_id=draft.gmail_thread_id, from_=f"Dana <{address}>", subject="Re: Quick question", message_id="<r1@x>", text_body="Tell me more")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, enrollment)).status == "stopped" and enrollment.stop_reason == "replied"
    assert await db_session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot == REPLY_SLOT)) is None


async def test_an_opt_out_stops_by_itself_and_the_rep_can_only_look(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail, body="Please stop emailing me")
    await read_as(db_session, run, category="opt_out", summary="Asked to be removed", draft_reply="Sorry about that")
    contact = await db_session.get(ProspectRecord, contact_id)
    await db_session.refresh(contact)
    assert contact.do_not_contact and "Asked to be removed" in contact.do_not_contact_reason and contact.sequence_status == "not_interested"
    assert (await fresh(db_session, enrollment)).status == "stopped" and enrollment.stop_reason == "do_not_contact"
    drafts = (await db_session.scalars(select(_d).where(_d.contact_id == contact_id, _d.sent_at.is_(None)))).all()
    assert all(item.status == "discarded" for item in drafts) and not [item for item in drafts if item.channel == "reply_email"]
    [notice] = await decisions(db_session, rep)
    assert notice.opted_out and not notice.campaign_waiting and notice.category_label == "Opted out"
    with pytest.raises(Unprocessable, match="opted out"):
        await replies.decide(db_session, rep, notice.task_id, ReplyChoice(choice="continue"), moment(hour=16))
    await replies.decide(db_session, rep, notice.task_id, ReplyChoice(choice="acknowledge"), moment(hour=16))
    assert await decisions(db_session, rep) == []


@pytest.mark.parametrize("category", ["bananas", None])
async def test_what_the_agent_says_is_tidied_and_a_blank_answer_goes_to_the_rep(db_session, gmail, category):  # noqa: F811
    rep, _, enrollment, _, _, run = await replied(db_session, gmail)
    if category:
        await read_as(db_session, run, category=category, suggested_action="dance", return_date="not a date")
        [found] = await decisions(db_session, rep)
        assert found.category == "other" and found.suggested_action == "pause_campaign" and found.return_date is None and found.excerpt == "Tell me more"
    else:
        await replies.finish(db_session, run, status="succeeded", output={}, error=None, now=moment(hour=15))
        [found] = await decisions(db_session, rep)
        assert found.category is None and "couldn't read" in found.reason
    assert found.campaign_waiting and (await fresh(db_session, enrollment)).status == "paused"


async def test_a_run_that_never_answers_leaves_it_held_and_tells_the_rep(db_session, gmail):  # noqa: F811
    rep, _, enrollment, _, _, run = await replied(db_session, gmail)
    run.status, run.error = "no_result", "Studio never answered"
    await replies.note_failure(db_session, run, moment(hour=16))
    await db_session.flush()
    [found] = await decisions(db_session, rep)
    assert found.category is None and found.campaign_waiting and found.held == len(await open_steps(db_session, enrollment))
    assert (await fresh(db_session, enrollment)).status == "paused"


async def test_continue_anyway_lets_the_campaign_go_on_and_writes_the_held_steps_again(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="question", draft_reply="Happy to explain")
    [found] = await decisions(db_session, rep)
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="continue"), moment(hour=16))
    assert (await fresh(db_session, enrollment)).status == "active" and enrollment.pause_reason is None
    assert all(step.status == "draft" and step.hold_reason is None and step.body is None for step in await open_steps(db_session, enrollment))
    assert await decisions(db_session, rep) == []
    row = (await db_session.execute(text("SELECT metadata FROM activities WHERE email_message_id = '<r1@x>'"))).one()
    assert row.metadata["reply_category"] == "question" and row.metadata["reply_decision"] == "continue" and row.metadata["reply_decided_by"] == str(rep.user_id)
    with pytest.raises(Exception, match="already been dealt with"):
        await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="continue"), moment(hour=16))


async def test_pause_puts_it_under_paused_with_a_resume_that_works(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="not_now", summary="Not this quarter")
    [found] = await decisions(db_session, rep)
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="pause"), moment(hour=16))
    assert (await fresh(db_session, enrollment)).status == "paused" and enrollment.pause_reason != REPLY_HOLD
    [paused] = await pauses.open_for_rep(db_session, rep.user_id)
    assert paused.reason == "replied_not_now" and "Not this quarter" in paused.comment
    assert all(step.status == "held" and step.hold_reason == pauses.HOLD for step in await open_steps(db_session, enrollment))
    # Coming back doesn't end it, as having replied isn't held against them.
    await pauses.resume(db_session, rep, paused.id, _resume_body(), moment(hour=17))
    assert (await fresh(db_session, enrollment)).status == "active"
    assert all(step.status == "draft" for step in await open_steps(db_session, enrollment))


def _resume_body():
    from gtm.modules.outreach.schemas import ResumeBody

    return ResumeBody(comment="They asked us to carry on after all")


async def test_reschedule_needs_a_later_date_and_comes_back_by_itself(db_session, gmail):  # noqa: F811
    rep, _, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="out_of_office", return_date=(moment() + timedelta(days=30)).date().isoformat())
    [found] = await decisions(db_session, rep)
    assert found.suggested_action == "reschedule_after" and found.return_date == (moment() + timedelta(days=30)).date()
    for bad in (None, moment().date()):
        with pytest.raises(Unprocessable, match="after today"):
            await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="reschedule", on=bad), moment(hour=16))
    back = (moment() + timedelta(days=1)).date()
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="reschedule", on=back), moment(hour=16))
    assert (await fresh(db_session, enrollment)).status == "paused" and enrollment.paused_until.date() == back and enrollment.pause_reason != REPLY_HOLD
    # The day comes.
    enrollment.paused_until = engine.now_utc() - timedelta(days=1)
    await db_session.flush()
    await engine.resume_due(db_session)
    assert (await fresh(db_session, enrollment)).status == "active"


async def test_meeting_booked_ends_it_and_the_answer_goes_in_their_thread(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, draft, inbox, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="meeting_request", draft_reply="Tuesday works")
    [found] = await decisions(db_session, rep)
    assert found.suggested_action == "mark_meeting_booked"
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="meeting_booked"), moment(hour=16))
    await db_session.refresh(await db_session.get(ProspectRecord, contact_id))
    assert (await db_session.get(ProspectRecord, contact_id)).sequence_status == "meeting_booked"
    assert (await fresh(db_session, enrollment)).status == "stopped" and enrollment.stop_reason == "meeting_booked" and enrollment.replied_at is not None

    # It's still on the page, as the one thing left to do, and goes only once the rep says.
    view = await page.build(db_session, rep, None, "UTC", moment(hour=16))
    [card] = view.replies
    assert card.channel == "reply_email" and "Tuesday works" in card.body and view.reply_decisions == []
    assert await page.count_for(db_session, rep, "UTC", moment(hour=16)) == 1
    before = len(gmail.sent)
    await tick(db_session, gmail, moment(hour=16))
    assert len(gmail.sent) == before
    await actions.approve(db_session, rep, card.id, moment(hour=16))
    await tick(db_session, gmail, moment(hour=16) + timedelta(minutes=30))
    assert len(gmail.sent) == before + 1
    answer = gmail.sent[-1]
    assert answer["thread_id"] == draft.gmail_thread_id and answer["message"]["In-Reply-To"] == "<r1@x>" and answer["message"]["Subject"] == "Re: Quick question" and "<r1@x>" in answer["message"]["References"]
    assert "Tuesday works" in answer["text"] and answer["message"]["From"].endswith(f"<{inbox.email}>")
    sent = await db_session.get(_d, card.id)
    await db_session.refresh(sent)
    assert sent.status == "sent" and sent.outreach_inbox_id == inbox.id


async def test_an_answer_can_go_while_the_campaign_still_waits_and_only_with_a_good_address(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="question", draft_reply="Happy to explain")
    [card] = (await page.build(db_session, rep, None, "UTC", moment(hour=16))).replies
    contact = await db_session.get(ProspectRecord, contact_id)
    contact.email_status = "bounced"
    await db_session.flush()
    with pytest.raises(Unprocessable, match="can't be sent to"):
        await actions.approve(db_session, rep, card.id, moment(hour=16))
    contact.email_status = "valid"
    await db_session.flush()
    await actions.approve(db_session, rep, card.id, moment(hour=16))
    before = len(gmail.sent)
    await tick(db_session, gmail, moment(hour=16) + timedelta(minutes=30))
    assert len(gmail.sent) == before + 1 and (await fresh(db_session, enrollment)).status == "paused"
    assert all(step.status == "held" for step in await open_steps(db_session, enrollment))


async def test_a_rewrite_of_an_answer_still_knows_what_it_answers(db_session, gmail):  # noqa: F811
    from gtm.modules.outreach import drafter

    rep, _, _, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="question", draft_reply="Happy to explain")
    [card] = (await page.build(db_session, rep, None, "UTC", moment(hour=16))).replies
    draft = await db_session.get(_d, card.id)
    assert drafter.prompt_key(draft) == drafter.EMAIL_REPLY
    rewrite = StudioRunRecord(job_slot=DRAFTER_SLOT, workflow_id="x", status="running", is_test=False, queued_at=moment(hour=16), counts={}, skipped=[], request={"mode": "single"})
    db_session.add(rewrite)
    await db_session.flush()
    draft.drafting_run_id = rewrite.id
    await db_session.flush()
    await drafter.finish(db_session, rewrite, status="succeeded", output={"body": "A better answer", "inputs": {"touches": ["a"]}}, error=None, now=moment(hour=16))
    assert "A better answer" in draft.body and draft.inputs["answers"]["rfc"] == "<r1@x>" and draft.inputs["touches"] == ["a"]


async def test_a_referral_adds_the_person_and_prospecting_checks_them(db_session, gmail):  # noqa: F811
    await wire_agents(db_session, "prospecting.fix")
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="referral", referral={"name": "Sam Example", "title": "VP Services", "email": "sam@acme.example", "linkedin_url": None})
    [found] = await decisions(db_session, rep)
    assert found.suggested_action == "create_referral_contact" and found.referral_name == "Sam Example"
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="referral"), moment(hour=16))
    contact = await db_session.get(ProspectRecord, contact_id)
    sam = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.company_id == contact.company_id, ProspectRecord.first_name == "Sam"))
    assert sam.last_name == "Example" and sam.title == "VP Services" and sam.email == "sam@acme.example"
    assert (await fresh(db_session, enrollment)).status == "stopped" and enrollment.stop_reason == "replied"
    check = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))
    assert check.request["mode"] == "fix_contact" and check.request["contact_id"] == str(sam.id)


async def test_a_referral_with_nobody_named_is_left_as_it_was(db_session, gmail):  # noqa: F811
    rep, _, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="referral")
    [found] = await decisions(db_session, rep)
    with pytest.raises(Unprocessable, match="didn't say who"):
        await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="referral"), moment(hour=16))
    assert (await fresh(db_session, enrollment)).status == "paused" and await decisions(db_session, rep)


async def test_wrong_person_with_nobody_named_looks_for_a_replacement(db_session, gmail):  # noqa: F811
    await wire_agents(db_session, "prospecting.fix")
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="wrong_person")
    [found] = await decisions(db_session, rep)
    assert found.suggested_action == "replace_contact"
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="replace"), moment(hour=16))
    assert (await fresh(db_session, enrollment)).status == "stopped"
    check = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))
    assert check.request["mode"] == "replace" and check.request["contact_id"] == str(contact_id)


async def test_writing_again_replaces_what_was_waiting(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, draft, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="question", draft_reply="First answer")
    [first] = await decisions(db_session, rep)
    address = (await db_session.get(ProspectRecord, contact_id)).email
    gmail.arrives("r2", thread_id=draft.gmail_thread_id, from_=f"Dana <{address}>", subject="Re: Quick question", message_id="<r2@x>", text_body="And another thing")
    await read_mail(db_session, gmail, moment(hour=16))
    second = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT, StudioRunRecord.id != run.id))
    assert second.request["rfc"] == "<r2@x>" and second.request["enrollment_id"] == str(enrollment.id)
    await read_as(db_session, second, category="interested", draft_reply="Second answer")
    [latest] = await decisions(db_session, rep)
    assert latest.task_id != first.task_id and latest.category == "interested" and latest.excerpt == "And another thing"
    [card] = (await page.build(db_session, rep, None, "UTC", moment(hour=16))).replies
    assert "Second answer" in card.body


async def test_colleagues_wait_with_them_and_carry_on_with_them(db_session, gmail):  # noqa: F811
    await wire_agents(db_session, REPLY_SLOT)
    rep, contact_id, enrollment, draft, _ = await sent_scene(db_session, gmail)
    contact = await db_session.get(ProspectRecord, contact_id)
    sequence_id = enrollment.sequence_id
    from tests.gtm.test_gtm_outreach import enrolled, person

    colleague_id = await person(db_session, rep, contact.company_id, "Colin", timezone="UTC")
    colleague = await enrolled(db_session, rep, sequence_id, colleague_id)
    await db_session.execute(text("UPDATE enrollments SET group_id = :group WHERE id IN (:one, :two)"), {"group": enrollment.id, "one": enrollment.id, "two": colleague.id})
    await db_session.refresh(enrollment)
    await db_session.refresh(colleague)
    gmail.arrives("r1", thread_id=draft.gmail_thread_id, from_=f"Dana <{contact.email}>", subject="Re: Quick question", message_id="<r1@x>", text_body="Tell me more")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, colleague)).status == "paused"
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT))
    await read_as(db_session, run, category="question")
    [found] = await decisions(db_session, rep)
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="continue"), moment(hour=16))
    assert (await fresh(db_session, colleague)).status == "active"


async def test_a_campaign_paused_by_hand_stays_as_it_was_left(db_session, gmail):  # noqa: F811
    from gtm.modules.outreach.schemas import PauseBody

    await wire_agents(db_session, REPLY_SLOT)
    rep, contact_id, enrollment, draft, _ = await sent_scene(db_session, gmail)
    await pauses.pause_one(db_session, rep, enrollment.id, PauseBody(reason="account_on_hold", comment="They're restructuring until January"), moment(hour=14))
    address = (await db_session.get(ProspectRecord, contact_id)).email
    gmail.arrives("r1", thread_id=draft.gmail_thread_id, from_=f"Dana <{address}>", subject="Re: Quick question", message_id="<r1@x>", text_body="Thanks for waiting")
    await read_mail(db_session, gmail, moment(hour=15))
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT))
    await read_as(db_session, run, category="other")
    [found] = await decisions(db_session, rep)
    assert not found.campaign_waiting
    with pytest.raises(Unprocessable, match="isn't waiting"):
        await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="continue"), moment(hour=16))
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="acknowledge"), moment(hour=16))
    assert (await fresh(db_session, enrollment)).status == "paused" and await pauses.open_for_rep(db_session, rep.user_id)


async def test_only_their_rep_or_an_admin_decides(api, db_session, gmail):  # noqa: F811
    rep, _, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="question")
    [found] = await decisions(db_session, rep)
    with pytest.raises(Forbidden):
        await replies.decide(db_session, await rep_actor(db_session, role="sdr"), found.task_id, ReplyChoice(choice="continue"), moment(hour=16))
    assert await page.count_for(db_session, rep, "UTC", moment(hour=15)) >= 1
    await db_session.commit()
    stranger = await make_user(db_session, role="sdr")
    await db_session.commit()
    url = f"/api/v2/outreach/replies/{found.task_id}/decide"
    assert (await api.post(url, json={"choice": "continue"}, headers=bearer(token_for(stranger, "sdr")))).status_code == 403
    view = (await api.get("/api/v2/outreach/review", params={"tz": "UTC"}, headers=bearer(token_for(rep.user_id, rep.role)))).json()
    assert view["reply_decisions"][0]["task_id"] == str(found.task_id) and view["reply_decisions"][0]["category_label"] == "Has a question"
    assert (await api.post(url, json={"choice": "dance"}, headers=bearer(token_for(rep.user_id, rep.role)))).status_code == 422
    assert (await api.post(url, json={"choice": "continue"}, headers=bearer(token_for(rep.user_id, rep.role)))).status_code == 204
    admin = await admin_actor(db_session)
    with pytest.raises(Exception, match="already been dealt with"):
        await replies.decide(db_session, admin, found.task_id, ReplyChoice(choice="continue"), moment(hour=16))
    state = (await db_session.execute(select(tasks.c.status).where(tasks.c.id == found.task_id))).scalar()
    assert state == "completed"


async def test_the_card_quotes_their_own_words_not_the_email_they_answered(db_session, gmail):  # noqa: F811
    body = "Ask me again in January.\n\nOn Mon, Nov 2, 2026 at 12:34 AM Rak <rak@beaconli.com>\nwrote:\n> Hi Dana, one more thought\n> just reply 'no thanks'"
    rep, _, _, _, _, run = await replied(db_session, gmail, body=body)
    await read_as(db_session, run, category="not_now", suggested_action="reschedule_after")
    [found] = await decisions(db_session, rep)
    assert found.excerpt == "Ask me again in January."


@pytest.mark.parametrize(("text_", "own"), [
    ("Yes please.\n> quoted", "Yes please."),
    ("Yes please.\n\n-----Original Message-----\nFrom: Rak", "Yes please."),
    ("Yes please.\nFrom: Rak\nSent: Monday", "Yes please."),
    ("Please take me off your list.\r\n\r\nOn Mon, Nov 02, 2026 09:57 AM, Rak <rak@beaconli.com> wrote:\r\n> Hi Dana\r\n", "Please take me off your list."),
    ("Yes please.\r\n\r\nOn Mon, Nov 2, 2026 at 12:34 AM Rak <rak@beaconli.com>\r\nwrote:\r\n\r\n> Hi Dana\r\n", "Yes please."),
    ("On Tuesday we can talk. He wrote: nothing else\r\nThanks", "On Tuesday we can talk. He wrote: nothing else\r\nThanks"),
    ("> only quoted", "> only quoted"),
    ("Nothing quoted here, and on Monday I wrote it down.", "Nothing quoted here, and on Monday I wrote it down."),
    (None, ""),
])
def test_their_own_words_stop_where_the_quoting_starts(text_, own):
    assert touches.own_words(text_) == own


async def test_a_reschedule_comes_back_when_their_day_opens_not_at_midnight_utc(db_session, gmail):  # noqa: F811
    rep, _, enrollment, _, _, run = await replied(db_session, gmail)
    enrollment.timezone = "America/Los_Angeles"
    await db_session.flush()
    await read_as(db_session, run, category="not_now", suggested_action="reschedule_after")
    [found] = await decisions(db_session, rep)
    back = (moment() + timedelta(days=60)).date()
    await replies.decide(db_session, rep, found.task_id, ReplyChoice(choice="reschedule", on=back), moment(hour=16))
    until = (await fresh(db_session, enrollment)).paused_until
    local = until.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/Los_Angeles"))
    # When their working day opens on that date, whatever the workspace's hours are set to.
    assert local.date() == back and 6 <= local.hour <= 10


async def test_a_paused_campaign_shows_nothing_due_and_fills_in_names(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, _, _, run = await replied(db_session, gmail)
    await read_as(db_session, run, category="not_now", suggested_action="reschedule_after")
    await replies.decide(db_session, rep, (await decisions(db_session, rep))[0].task_id, ReplyChoice(choice="reschedule", on=(moment() + timedelta(days=60)).date()), moment(hour=16))
    view = await sequence_views.enrollment_view(db_session, await fresh(db_session, enrollment))
    waiting = [item for item in view.runs if item.status in OPEN_RUN]
    assert view.status == "paused" and all(item.due_at is None and item.task_id is None and item.status_label == "On hold" for item in waiting)
    assert not any("{{" in item.summary for item in view.runs)


async def test_an_opt_out_a_rep_s_own_mailbox_read_first_is_still_honoured(db_session, gmail):  # noqa: F811
    await wire_agents(db_session, REPLY_SLOT)
    rep, contact_id, enrollment, draft, _ = await sent_scene(db_session, gmail)
    contact = await db_session.get(ProspectRecord, contact_id)
    # The rep's own mailbox logged it and ended the campaign, as personal sync does.
    logged = await touches.log_email(db_session, contact_id=contact_id, by=None, source="personal_sync", content="Please take me off your list.", subject="Re: Quick question", sender=contact.email, to="rep@beacon.li", message_id="<r9@x>", now=moment(hour=14), metadata={})
    await engine.end(db_session, enrollment, "replied", now=moment(hour=14))
    # Then the alias inbox reads the same message.
    gmail.arrives("r9", thread_id=draft.gmail_thread_id, from_=f"Dana <{contact.email}>", subject="Re: Quick question", message_id="<r9@x>", text_body="Please take me off your list.")
    await read_mail(db_session, gmail, moment(hour=15))
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT, StudioRunRecord.request["activity_id"].astext == str(logged)))
    assert run is not None
    await read_as(db_session, run, category="opt_out", suggested_action="stop")
    await db_session.refresh(contact)
    assert contact.do_not_contact is True
    # And it isn't asked twice.
    assert await replies_elsewhere.unread(db_session, contact_id, "<r9@x>") is None


@pytest.mark.parametrize(("category", "marked", "cards"), [("opt_out", True, 1), ("not_now", False, 0)])
async def test_a_reply_only_in_a_rep_s_mailbox_is_read_for_an_opt_out_and_nothing_else(db_session, gmail, category, marked, cards):  # noqa: F811
    await wire_agents(db_session, REPLY_SLOT)
    rep, contact_id, enrollment, _, _ = await sent_scene(db_session, gmail)
    contact = await db_session.get(ProspectRecord, contact_id)
    await touches.log_email(db_session, contact_id=contact_id, by=None, source="personal_sync", content="Please take me off your list.", subject="Hello", sender=contact.email, to="rep@beacon.li", message_id="<m1@x>", now=moment(hour=14), metadata={})
    await engine.end(db_session, enrollment, "replied", now=moment(hour=14))
    assert await replies_elsewhere.read_from_mailbox(db_session, contact_id, message_id="<m1@x>", subject="Hello", sender=contact.email, now=moment(hour=14)) is True
    # Once only.
    assert await replies_elsewhere.read_from_mailbox(db_session, contact_id, message_id="<m1@x>", subject="Hello", sender=contact.email, now=moment(hour=14)) is False
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT, StudioRunRecord.request["rfc"].astext == "<m1@x>"))
    assert run.request["from_mailbox"] is True
    await read_as(db_session, run, category=category, suggested_action="stop", draft_reply="Sure")
    await db_session.refresh(contact)
    assert bool(contact.do_not_contact) is marked and len(await decisions(db_session, rep)) == cards


async def test_nobody_is_read_twice_or_without_a_campaign_behind_them(db_session, gmail):  # noqa: F811
    await wire_agents(db_session, REPLY_SLOT)
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    stranger = await person(db_session, rep, company, "Sam")
    await touches.log_email(db_session, contact_id=stranger, by=None, source="personal_sync", content="Hi", subject="Hello", sender="sam@x.example", to="rep@beacon.li", message_id="<m2@x>", now=moment(hour=14), metadata={})
    assert await replies_elsewhere.read_from_mailbox(db_session, stranger, message_id="<m2@x>", subject="Hello", sender="sam@x.example", now=moment(hour=14)) is False


async def test_a_campaign_reply_rings_the_owner_and_whoever_sends_it_once(db_session, gmail):  # noqa: F811
    rep, contact_id, enrollment, _, _, _ = await replied(db_session, gmail)
    rows = (await db_session.execute(text("SELECT user_id, type, title, body, dedup_key FROM notifications WHERE dedup_key = 'alert:reply:<r1@x>'"))).all()
    assert [row.user_id for row in rows] == [rep.user_id] and rows[0].type == "reply_received" and "replied" in rows[0].title and rows[0].body == "Tell me more"
    # The same message read again doesn't ring twice.
    assert await replies_elsewhere.tell_the_rep(db_session, contact_id, enrollment.sender_id, message_id="<r1@x>", subject="Re: Quick question", text="Tell me more", now=moment(hour=15)) == 0


async def test_a_reply_with_no_message_id_rings_nobody(db_session, gmail):  # noqa: F811
    _, contact_id, enrollment, _, _, _ = await replied(db_session, gmail)
    assert await replies_elsewhere.tell_the_rep(db_session, contact_id, enrollment.sender_id, message_id=None, subject=None, text="Hi", now=moment(hour=15)) == 0
