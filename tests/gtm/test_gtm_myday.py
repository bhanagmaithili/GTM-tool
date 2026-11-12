"""My day: today's follow-ups and tasks (week-old ones held for catch-up), meetings, new leads, replies, decisions and deals."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text

from gtm.platform.clock import local_day
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for


async def _my_day(api, user, role="sdr", **params):
    query = "&".join(f"{key}={value}" for key, value in {"tz": "UTC", **params}.items())
    return await api.get(f"/api/v2/my-day?{query}", headers=bearer(token_for(user, role)))


def _naive(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


async def test_todays_follow_ups_and_tasks_are_listed_and_week_old_ones_wait_for_catch_up(api, db_session):
    me, other = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Day Co", sdr_id=me)
    parked = await make_account(db_session, name="Parked Co", account_status="not_a_fit", sdr_id=me)
    day = local_day("UTC")
    now = day.now

    async def prospect(first_name, account_id=account, **columns):
        return await make_prospect(db_session, account_id, first_name=first_name, **columns)

    recent = await prospect("Recent", sdr_id=me, phone="+15550101", next_followup_at=now - timedelta(days=1))
    await db_session.execute(text("UPDATE contacts SET call_notes = 'Call after the board meeting' WHERE id = :id"), {"id": recent})
    await prospect("Mine as AE", assigned_to_id=me, next_followup_at=now - timedelta(hours=3))
    await prospect("Stale", sdr_id=me, next_followup_at=now - timedelta(days=20))
    await prospect("Said no", sdr_id=me, sequence_status="not_interested", next_followup_at=now - timedelta(hours=1))
    await prospect("Parked", parked, sdr_id=me, next_followup_at=now - timedelta(hours=1))
    await prospect("Theirs", sdr_id=other, assigned_to_id=me, next_followup_at=now - timedelta(hours=1))
    contact = await prospect("Task", sdr_id=me)

    async def task(title, **columns):
        values = {"entity_type": "contact", "entity_id": contact, "assigned_to_id": me, "created_at": now, "updated_at": now, **columns}
        return await insert_row(db_session, "tasks", title=title, **values)

    await task("Two days late", due_at=now - timedelta(days=2))
    await task("Tonight", due_at=now + (day.end - now) / 2)
    old_due = now - timedelta(days=30)
    await task("A month late", due_at=old_due)
    await task("Auto-generated", task_type="system", due_at=now - timedelta(hours=1))
    await task("Not mine", assigned_to_id=other, due_at=now - timedelta(hours=1))
    await task("Closed", status="completed", completed_at=now, due_at=now - timedelta(hours=1))

    body = (await _my_day(api, me)).json()

    assert [f["prospect"]["name"] for f in body["followups"]] == ["Recent Lee", "Mine as AE Lee"]
    assert body["followups"][0]["note"] == "Call after the board meeting" and body["followups"][0]["prospect"]["account"]["name"] == "Day Co"
    assert [t["title"] for t in body["tasks"]] == ["Two days late", "Tonight"]
    assert (body["catch_up"]["tasks"], body["catch_up"]["followups"], _naive(body["catch_up"]["oldest"])) == (1, 1, old_due)
    assert (body["counts"]["overdue"], body["counts"]["due_today"]) == (3, 1)
    # The sidebar badge counts what "Do now" lists.
    badge = (await api.get("/api/v2/my-day/count?tz=UTC", headers=bearer(token_for(me, "sdr")))).json()
    assert badge == {"due_now": 4} == {"due_now": len(body["followups"]) + len(body["tasks"])}


async def test_a_follow_up_is_met_by_our_email_a_linkedin_message_or_a_meeting_not_by_theirs_or_a_campaign(api, db_session):
    me = await make_user(db_session, role="sdr", email="riley@beacon.li")
    account = await make_account(db_session, name="Touch Co")
    now = local_day("UTC").now
    due = now - timedelta(days=1)

    async def prospect(first_name):
        email = f"{first_name.lower()}@touch.example"
        return await make_prospect(db_session, account, first_name=first_name, email=email, sdr_id=me, next_followup_at=due), email

    emailed, _ = await prospect("Emailed")
    messaged, _ = await prospect("Messaged")
    met, met_email = await prospect("Met")
    replied, replied_email = await prospect("Replied")
    campaign, _ = await prospect("Campaign")
    earlier, _ = await prospect("Earlier")
    await add_activity(db_session, type="email", contact_id=emailed, created_by_id=me, email_from="riley@beacon.li", created_at=now - timedelta(hours=1))
    await add_activity(db_session, type="linkedin", contact_id=messaged, created_by_id=me, created_at=now - timedelta(hours=1))
    await insert_row(db_session, "meetings", title="Touch Co call", scheduled_at=now - timedelta(hours=1), status="completed", is_internal=False,
                     attendees=[{"email": met_email}], manually_linked=False)  # fmt: skip
    # Not ours, an automatic send, and a touch from before the follow-up was set (on the call that set it) don't meet it.
    await add_activity(db_session, type="email", contact_id=replied, created_by_id=me, email_from=replied_email, created_at=now - timedelta(hours=1))
    await add_activity(db_session, type="email", contact_id=campaign, created_by_id=me, source="sequence", email_from="riley@beacon.li", created_at=now - timedelta(hours=1))
    await add_activity(db_session, type="email", contact_id=earlier, created_by_id=me, email_from="riley@beacon.li", created_at=now - timedelta(hours=6))
    await add_activity(db_session, type="call", contact_id=earlier, created_by_id=me, created_at=now - timedelta(hours=5))

    open_ = [f["prospect"]["name"] for f in (await _my_day(api, me)).json()["followups"]]
    assert sorted(open_) == ["Campaign Lee", "Earlier Lee", "Replied Lee"]
    headers = bearer(token_for(me, "sdr"))
    listed = (await api.get("/api/v2/prospects?followup=overdue&mine=true", headers=headers)).json()["items"]
    assert sorted(p["name"] for p in listed) == ["Campaign Lee", "Earlier Lee", "Replied Lee"]
    assert (await api.get(f"/api/v2/prospects/{emailed}", headers=headers)).json()["next_followup_at"] is None
    assert (await api.get(f"/api/v2/prospects/{replied}", headers=headers)).json()["next_followup_at"] is not None


async def test_todays_meetings_are_the_external_ones_i_own_or_that_are_on_my_deals(api, db_session):
    me, other = await make_user(db_session, role="ae"), await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Meet Co", domain="meet.example")
    deal = await make_deal(db_session, account, name="Meet Co - Beacon", assigned_to_id=me)
    day = local_day("UTC")
    later = day.now + (day.end - day.now) / 2

    async def meeting(title, **columns):
        values = {"manually_linked": False, "scheduled_at": later, "company_id": account, "owner_user_id": me, **columns}
        return await insert_row(db_session, "meetings", title=title, **values)

    await meeting("Discovery", pre_brief="An old brief", meeting_url="https://meet.example/abc")
    await meeting("Demo", owner_user_id=other, deal_id=deal, scheduled_at=later - timedelta(minutes=1), attendees=[{"email": "buyer@meet.example"}])
    await db_session.execute(text("INSERT INTO deal_cycle_state (deal_id, brief) VALUES (:deal, 'Their CFO joins')"), {"deal": deal})
    await meeting("Internal sync", is_internal=True)
    await meeting("Cancelled", status="cancelled")
    await meeting("Tomorrow", scheduled_at=day.end + timedelta(hours=1))
    await meeting("Someone else's", owner_user_id=other)

    body = (await _my_day(api, me, "ae")).json()

    assert [m["title"] for m in body["meetings"]] == ["Demo", "Discovery"] and body["counts"]["meetings"] == 2
    assert body["meetings"][0]["deal"] == {"id": str(deal), "name": "Meet Co - Beacon"} and body["meetings"][0]["has_brief"] is True
    assert body["meetings"][1]["has_brief"] is False and body["meetings"][1]["url"] == "https://meet.example/abc"


async def test_new_leads_unanswered_replies_and_decisions_waiting_on_me(api, db_session):
    me = await make_user(db_session, role="sdr")
    now = utc_now_naive()
    fresh = await make_account(db_session, name="Fresh Co", marketing_channel="webinar")
    await make_prospect(db_session, fresh, first_name="Em", last_name="Ace")
    await make_prospect(db_session, fresh, first_name="Cal", last_name="Zed", phone="+15550102")
    worked = await make_account(db_session, name="Worked Co")
    worked_contact = await make_prospect(db_session, worked, first_name="Wes")
    for account in (fresh, worked):
        await insert_row(db_session, "marketing_assignment_reminders", company_id=account, user_id=me, role="sdr", assigned_at=now - timedelta(hours=2),
                         remind_at=now + timedelta(hours=22), status="pending")  # fmt: skip
    await add_activity(db_session, contact_id=worked_contact, type="call", created_by_id=me, created_at=now - timedelta(hours=1))

    replier = await make_prospect(db_session, None, first_name="Ria", sdr_id=me, email="ria@ria.example")
    await add_activity(db_session, contact_id=replier, type="email", email_from="ria@ria.example", email_subject="Re: Intro", content="Sounds good, send times",
                       metadata={"event_type": "reply_received"}, created_at=now - timedelta(hours=3))  # fmt: skip
    answered = await make_prospect(db_session, None, first_name="Ans", sdr_id=me, email="ans@ans.example")
    await add_activity(db_session, contact_id=answered, type="email", email_from="ans@ans.example", metadata={"event_type": "reply_received"}, created_at=now - timedelta(hours=3))
    await add_activity(db_session, contact_id=answered, type="email", email_to="ans@ans.example", created_by_id=me, created_at=now - timedelta(hours=1))

    async def notification(**columns):
        return await insert_row(db_session, "notifications", user_id=me, type="meeting_booked_suggest_deal", title="Meeting booked: create a deal?",
                                action_payload=json.dumps({"contact_id": str(replier)}), created_at=now - timedelta(hours=1), **columns)  # fmt: skip

    waiting = await notification()
    await notification(dismissed_at=now)

    body = (await _my_day(api, me)).json()

    assert [lead["account"]["name"] for lead in body["new_leads"]] == ["Fresh Co"]
    assert body["new_leads"][0]["channel"] == "webinar" and [p["name"] for p in body["new_leads"][0]["prospects"]] == ["Cal Zed", "Em Ace"]
    assert [(r["prospect"]["name"], r["subject"]) for r in body["replies"]] == [("Ria Lee", "Re: Intro")]
    assert [(s["notification_id"], s["prospect_id"]) for s in body["suggestions"]] == [(str(waiting), str(replier))]


async def test_someone_marked_do_not_contact_leaves_my_callbacks_steps_leads_and_replies(api, db_session):
    me = await make_user(db_session, role="sdr")
    day = local_day("UTC")
    now = day.now
    soon = now + (day.end - now) / 2
    account = await make_account(db_session, name="Off Limits Co")
    off = await make_prospect(db_session, account, first_name="Off", last_name="Limits", sdr_id=me, next_followup_at=soon, phone="+15550103", do_not_contact=True, email="off@offlimits.example")
    fine = await make_prospect(db_session, account, first_name="Fine", last_name="Lee", sdr_id=me, next_followup_at=soon, phone="+15550104", email="fine@offlimits.example")
    await insert_row(db_session, "marketing_assignment_reminders", company_id=account, user_id=me, role="sdr", assigned_at=now - timedelta(hours=2), remind_at=now + timedelta(hours=22), status="pending")
    for person, address in ((off, "off@offlimits.example"), (fine, "fine@offlimits.example")):
        await add_activity(db_session, contact_id=person, type="email", email_from=address, email_subject="Re: Hi", metadata={"event_type": "reply_received"}, created_at=now - timedelta(hours=1))

    async def step(title, person, **columns):
        return await insert_row(db_session, "tasks", title=title, entity_type="contact", entity_id=person, task_type="manual", status="open", assigned_to_id=me, due_at=soon, created_at=now, updated_at=now, **columns)

    await step("Call step, off limits", off, source="cadence")
    kept_step = await step("Call step, fine", fine, source="cadence")
    own_task = await step("My own note on them", off)

    token = bearer(token_for(me, "sdr"))
    body = (await _my_day(api, me)).json()

    assert [f["prospect"]["name"] for f in body["followups"]] == ["Fine Lee"]
    assert [r["prospect"]["name"] for r in body["replies"]] == ["Fine Lee"]
    assert [p["name"] for p in body["new_leads"][0]["prospects"]] == ["Fine Lee"]
    assert {t["id"] for t in body["tasks"]} == {str(kept_step), str(own_task)}
    assert (await api.get("/api/v2/my-day/count?tz=UTC", headers=token)).json()["due_now"] == 3


async def test_my_inbox_panel_leaves_out_alerts_a_panel_here_already_lists(api, db_session):
    me = await make_user(db_session, role="ae")
    now = utc_now_naive()
    mine = await make_account(db_session, name="Lead Co")
    theirs = await make_account(db_session, name="Teammate Lead Co")
    await insert_row(db_session, "marketing_assignment_reminders", company_id=mine, user_id=me, role="ae", assigned_at=now - timedelta(hours=2), remind_at=now + timedelta(hours=22), status="pending")
    replier = await make_prospect(db_session, None, first_name="Ria", assigned_to_id=me, email="ria@ria.example")
    await add_activity(db_session, contact_id=replier, type="email", email_from="ria@ria.example", metadata={"event_type": "reply_received"}, created_at=now - timedelta(hours=1))
    missing_deal = await make_deal(db_session, mine, name="Missing notes", assigned_to_id=me)
    coming_deal = await make_deal(db_session, mine, name="Coming up", assigned_to_id=me)
    quiet_deal = await make_deal(db_session, mine, name="Recording failed", assigned_to_id=me)

    async def tracked(deal, state, at):
        meeting = await insert_row(db_session, "meetings", title="Call", company_id=mine, deal_id=deal, scheduled_at=at, manually_linked=False)
        await db_session.execute(text("INSERT INTO deal_cycle_meetings (meeting_id, deal_id, scheduled_at, ends_at, notes_state) VALUES (:meeting, :deal, :at, :at, :state)"), {"meeting": meeting, "deal": deal, "at": at, "state": state})

    await tracked(missing_deal, "missing", now - timedelta(days=1))
    await tracked(coming_deal, "waiting", now + timedelta(days=1))

    async def alert(kind, title, **payload):
        await insert_row(db_session, "notifications", user_id=me, type=kind, title=title, action_payload=json.dumps({key: str(value) for key, value in payload.items()}), created_at=now)

    await alert("reply_received", "Listed reply", contact_id=replier)
    await alert("reply_received", "Reply to a teammate's prospect", contact_id=await make_prospect(db_session, None, first_name="Tess"))
    await alert("lead_pickup_overdue", "Listed lead", company_id=mine)
    await alert("marketing_assignment_untouched", "Teammate's lead", company_id=theirs)
    await alert("deal_notes_missing", "Listed notes", deal_id=missing_deal)
    await alert("deal_notes_missing", "Recording couldn't be written out", deal_id=quiet_deal)
    await alert("deal_brief_ready", "Listed brief", deal_id=coming_deal)
    await alert("at_risk", "Retired card", deal_id=quiet_deal)
    await alert("deal_update_asked", "Update asked for", deal_id=coming_deal)

    titles = {item["title"] for item in (await _my_day(api, me, "ae")).json()["inbox"]}

    assert titles == {"Reply to a teammate's prospect", "Teammate's lead", "Recording couldn't be written out", "Update asked for"}


async def test_a_lead_shows_once_when_i_am_both_its_ae_and_its_sdr(api, db_session):
    me = await make_user(db_session, role="ae")
    now = utc_now_naive()
    both = await make_account(db_session, name="Both Roles Co")
    other = await make_account(db_session, name="One Role Co")
    await make_prospect(db_session, both, first_name="Ada", last_name="Quinn")
    for account, role in ((both, "ae"), (both, "sdr"), (other, "ae")):
        await insert_row(db_session, "marketing_assignment_reminders", company_id=account, user_id=me, role=role, assigned_at=now - timedelta(hours=2), remind_at=now + timedelta(hours=22), status="pending")

    leads = (await _my_day(api, me, "ae")).json()["new_leads"]

    assert sorted(lead["account"]["name"] for lead in leads) == ["Both Roles Co", "One Role Co"]


async def test_a_booked_meeting_asks_to_open_the_deal_it_already_has_rather_than_create_one(api, db_session):
    me = await make_user(db_session, role="sdr")
    now = utc_now_naive()
    account = await make_account(db_session, name="Booked Co")
    on_account = await make_prospect(db_session, account, first_name="Open")
    await make_deal(db_session, account, name="Booked Co - Beacon")
    on_deal = await make_prospect(db_session, await make_account(db_session, name="Other Co"), first_name="Linked")
    third = await make_deal(db_session, await make_account(db_session, name="Third Co"), name="Third Co - Beacon")
    await db_session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, added_at) VALUES (:deal, :contact, now())"), {"deal": third, "contact": on_deal})
    closed = await make_account(db_session, name="Lost Co")
    only_lost = await make_prospect(db_session, closed, first_name="Lost")
    await make_deal(db_session, closed, name="Lost Co - Beacon", stage="closed_lost")
    none = await make_prospect(db_session, await make_account(db_session, name="New Co"), first_name="None")
    for person in (on_account, on_deal, only_lost, none):
        await insert_row(db_session, "notifications", user_id=me, type="meeting_booked_suggest_deal", title=str(person), action_payload=json.dumps({"contact_id": str(person)}), created_at=now)

    found = {s["prospect_id"]: s["has_open_deal"] for s in (await _my_day(api, me)).json()["suggestions"]}

    assert found == {str(on_account): True, str(on_deal): True, str(only_lost): False, str(none): False}


async def test_a_campaign_reply_shows_what_the_reply_agent_made_of_it_and_leaves_once_its_decided(api, db_session):
    me = await make_user(db_session, role="sdr")
    now = utc_now_naive()
    ago = now - timedelta(hours=2)

    async def reply(first_name, **metadata):
        person = await make_prospect(db_session, None, first_name=first_name, last_name="Lee", sdr_id=me, email=f"{first_name}@acme.example")
        activity = await add_activity(db_session, contact_id=person, type="email", source="campaign", email_from=f"{first_name}@acme.example", email_subject="Re: Hello", content="Tell me more", metadata=metadata, created_at=ago)
        return person, activity

    _, read = await reply("Read", event="reply_received", event_type="reply_received", reply_category="interested", reply_summary="Wants pricing")
    await insert_row(db_session, "tasks", entity_type="contact", entity_id=uuid.uuid4(), task_type="system", title="Replied", status="open", source="outreach", system_key=f"reply:{read}", created_at=now, updated_at=now)
    _, older = await reply("Older", event="reply_received")
    await reply("Decided", event="reply_received", event_type="reply_received", reply_category="not_now", reply_decision="continue")

    replies = {r["prospect"]["name"]: r for r in (await _my_day(api, me)).json()["replies"]}

    assert set(replies) == {"Read Lee", "Older Lee"}
    assert (replies["Read Lee"]["category"], replies["Read Lee"]["summary"], replies["Read Lee"]["on_review_send"]) == ("Interested", "Wants pricing", True)
    assert (replies["Older Lee"]["activity_id"], replies["Older Lee"]["category"], replies["Older Lee"]["on_review_send"]) == (str(older), None, False)
    assert replies["Older Lee"]["snippet"] == "Tell me more"


async def test_deals_that_need_a_move_say_why_the_most_pressing_first(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Deal Co")
    now = utc_now_naive()
    await make_deal(db_session, account, name="No step", assigned_to_id=me, value=90000)
    await make_deal(db_session, account, name="Overdue step", assigned_to_id=me, next_step="Send the proposal", next_step_due_at=now - timedelta(days=2), value=50000)

    deals = (await _my_day(api, me, "ae")).json()["deals"]

    assert [d["name"] for d in deals] == ["Overdue step", "No step"]
    assert deals[0]["reasons"][0] == "next_step_overdue" and deals[1]["reasons"][0] == "no_next_step" and deals[0]["next_step"] == "Send the proposal"


async def test_a_deal_asks_its_ae_for_a_move_not_someone_whos_only_its_sdr(api, db_session):
    me = await make_user(db_session, role="ae")
    other = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Deal Co")
    await make_deal(db_session, account, name="Mine", assigned_to_id=me, sdr_id=other)
    await make_deal(db_session, account, name="Both", assigned_to_id=me, sdr_id=me)
    await make_deal(db_session, account, name="No AE yet", sdr_id=me)
    await make_deal(db_session, account, name="Theirs", assigned_to_id=other, sdr_id=me)

    assert sorted(d["name"] for d in (await _my_day(api, me, "ae")).json()["deals"]) == ["Both", "Mine", "No AE yet"]
    assert [d["name"] for d in (await _my_day(api, other, "ae")).json()["deals"]] == ["Theirs"]


async def test_reprospect_and_marketing_leads_ask_for_a_move_only_when_a_client_is_waiting(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Lane Co")
    await make_deal(db_session, account, name="Reprospect, quiet", stage="reprospect", assigned_to_id=me)
    await make_deal(db_session, account, name="Marketing lead, quiet", stage="new_stage_18", assigned_to_id=me)
    worked = await make_deal(db_session, account, name="In a demo, quiet", stage="demo_done", assigned_to_id=me)
    waiting = await make_deal(db_session, account, name="Reprospect, waiting", stage="reprospect", assigned_to_id=me)
    buyer = await make_prospect(db_session, account, first_name="Ana", email="ana@lane.example")
    await link_stakeholder(db_session, waiting, buyer)
    now = utc_now_naive()
    await add_activity(db_session, deal_id=waiting, contact_id=buyer, type="email", source="gmail", created_by_id=me, email_from="rae@beacon.li", email_to="ana@lane.example", created_at=now - timedelta(days=5))
    await add_activity(db_session, deal_id=waiting, contact_id=buyer, type="email", source="gmail", created_by_id=me, email_from="ana@lane.example", email_to="rae@beacon.li", created_at=now - timedelta(days=2))

    deals = {deal["id"]: deal["reasons"] for deal in (await _my_day(api, me, "ae")).json()["deals"]}

    assert set(deals) == {str(worked), str(waiting)}
    assert deals[str(waiting)] == ["waiting_on_us"] and "no_next_step" in deals[str(worked)]


async def test_my_deals_the_forecast_cant_place_are_asked_about_oldest_first(api, db_session):
    me, sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Dates Co")
    today = utc_now_naive().date()
    await make_deal(db_session, account, name="Slipped", stage="demo_done", assigned_to_id=me, close_date=today - timedelta(days=30), value=40000)
    await make_deal(db_session, account, name="Slipped more", stage="poc_wip", assigned_to_id=me, close_date=today - timedelta(days=90))
    await make_deal(db_session, account, name="Undated", stage="qualified_lead", assigned_to_id=me)
    await make_deal(db_session, account, name="On track", stage="poc_wip", assigned_to_id=me, close_date=today + timedelta(days=20))
    # A meeting-stage deal needn't have a close date yet, a closed one is done, and the SDR's aren't theirs to date.
    await make_deal(db_session, account, name="Early", stage="demo_done", assigned_to_id=me)
    await make_deal(db_session, account, name="Won", stage="closed_won", assigned_to_id=me, close_date=today - timedelta(days=5))
    await make_deal(db_session, account, name="SDR's", stage="poc_wip", sdr_id=me, assigned_to_id=sdr, close_date=today - timedelta(days=5))

    dates = (await _my_day(api, me, "ae")).json()["close_dates"]

    assert [(d["name"], d["close_date"]) for d in dates] == [
        ("Slipped more", str(today - timedelta(days=90))), ("Slipped", str(today - timedelta(days=30))), ("Undated", None)]
    assert dates[1]["stage_label"] == "DEMO DONE" and dates[1]["value"] == 40000 and dates[1]["account"]["name"] == "Dates Co"


async def test_admins_can_open_a_teammates_day_and_reps_cannot(api, db_session):
    rep, other, admin = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr"), await make_user(db_session, role="admin")

    assert (await _my_day(api, rep, person=other)).status_code == 403
    response = await _my_day(api, admin, "admin", person=rep)
    assert response.status_code == 200 and response.json()["person"]["id"] == str(rep)


async def test_meetings_that_ended_without_an_outcome_are_asked_about_until_the_rep_answers(api, db_session):
    me = await make_user(db_session, role="ae")
    now = utc_now_naive()

    async def meeting(title, **columns):
        values = {"manually_linked": False, "owner_user_id": me, "status": "scheduled", **columns}
        return await insert_row(db_session, "meetings", title=title, **values)

    ended = await meeting("Ended this morning", scheduled_at=now - timedelta(hours=3))
    await meeting("Still going", scheduled_at=now - timedelta(minutes=20))
    await meeting("Held", scheduled_at=now - timedelta(hours=5), status="completed")
    last_week = await meeting("Last week", scheduled_at=now - timedelta(days=5))
    old = await meeting("Last month", scheduled_at=now - timedelta(days=30))
    await meeting("Months ago", scheduled_at=now - timedelta(days=60))
    await meeting("Moved already", scheduled_at=now - timedelta(days=10), status="rescheduled")
    await meeting("Internal sync", scheduled_at=now - timedelta(hours=4), is_internal=True)

    body = (await _my_day(api, me, "ae")).json()

    assert [m["id"] for m in body["to_close"]] == [str(ended), str(last_week), str(old)]  # newest first; answered and very old ones are not asked

    # The rep's answer is final and the meeting is never asked about again.
    await db_session.execute(text("UPDATE meetings SET status = 'no_show', outcome_source = 'manual' WHERE id = :id"), {"id": old})  # what the rep's answer writes
    await db_session.commit()
    assert [m["id"] for m in (await _my_day(api, me, "ae")).json()["to_close"]] == [str(ended), str(last_week)]


async def test_first_meetings_waiting_on_my_call_for_the_sales_plan_are_listed_until_i_mark_them(api, db_session):
    me, sdr, other_ae = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Mahesh"), await make_user(db_session, role="ae")
    held = utc_now_naive().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)

    async def first_meeting(name, ae):
        account = await make_account(db_session, name=name, assigned_to_id=ae, sdr_id=sdr, motion="M1")
        deal = await make_deal(db_session, account, name=f"{name} - Beacon", assigned_to_id=ae, sdr_id=sdr)
        return await insert_row(db_session, "meetings", title=f"Discovery with {name}", company_id=account, deal_id=deal, scheduled_at=held, status="completed",
                                manually_linked=False)  # fmt: skip

    mine = await first_meeting("Gringotts", me)
    await first_meeting("Not my call", other_ae)

    body = (await _my_day(api, me, "ae")).json()

    assert [(m["meeting_id"], m["account"]["name"], m["sdr"]["name"], m["status"]) for m in body["first_meetings"]] == [(str(mine), "Gringotts", "Mahesh", "waiting")]
    marked = await api.put(f"/api/v2/plan/meetings/{mine}", json={"outcome": "not_qualified", "note": "No VP in the room"}, headers=bearer(token_for(me, "ae")))
    assert marked.status_code == 200
    assert (await _my_day(api, me, "ae")).json()["first_meetings"] == []
