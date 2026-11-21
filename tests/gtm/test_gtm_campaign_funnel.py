"""The campaign funnel: sent, replies, positive, negative and meetings, the same for every campaign, step and rep with channel."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.analytics.campaign_funnel import MEETING_WITHIN_DAYS, reply_outcome
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_user, token_for
from tests.gtm.test_gtm_outreach import call_step, company_for, email_step, enrolled, person, rep_actor, sequence_with

BASE = "/api/v2/analytics/campaigns"
ADMIN: list = []


async def an_admin(session) -> None:
    ADMIN[:] = [await make_user(session, role="admin", name="Head")]


async def campaign(session, rep, name: str, steps: int = 2):
    sequence = await sequence_with(session, rep, [email_step(index) for index in range(steps)], name=f"{name} {uuid.uuid4().hex[:4]}")
    return sequence


async def contact_in(session, rep, sequence: uuid.UUID, first: str, *, company: uuid.UUID | None = None):
    company = company or await company_for(session, rep, name=first)
    contact = await person(session, rep, company, first)
    enrollment = await enrolled(session, rep, sequence, contact)
    enrollment.sender_id = rep.user_id
    await session.flush()
    return contact, company, enrollment


async def sent(session, enrollment: EnrollmentRecord, step: int, ago_hours: float, *, kind: str = "email", variant: str | None = None, status: str = "sent", outcome: str | None = None):
    at = utc_now_naive() - timedelta(hours=ago_hours)
    existing = await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == step).execution_options(populate_existing=True))
    if existing is None:
        existing = RunRecord(enrollment_id=enrollment.id, step_number=step, kind=kind, status=status, created_at=at, updated_at=at)
        session.add(existing)
    existing.kind, existing.status, existing.done_at, existing.variant, existing.outcome = kind, status, at, variant, outcome
    await session.flush()


async def replied(session, enrollment: EnrollmentRecord, ago_hours: float, *, tone: str | None = None, stop: str | None = None) -> None:
    enrollment.replied_at = utc_now_naive() - timedelta(hours=ago_hours)
    enrollment.reply_tone, enrollment.stop_reason = tone, stop
    await session.flush()


async def meeting(session, title: str, company: uuid.UUID, rep, created, attendees: list[dict]) -> None:
    await insert_row(
        session, "meetings", title=title, company_id=company, owner_user_id=rep.user_id, scheduled_at=created + timedelta(days=3), created_at=created, updated_at=created,
        attendees=attendees, is_internal=False, status="scheduled", meeting_type="discovery", manually_linked=False, external_source="google_calendar",
    )  # fmt: skip


async def get(api, rep_or_user, path: str, role: str = "admin", **params):
    token = token_for(rep_or_user, role) if role != "admin" else token_for(ADMIN[0], "admin")
    response = await api.get(f"{BASE}{path}", params={"window_days": 7, **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


def test_a_reps_tag_wins_then_the_facts_that_are_not_tone():
    assert reply_outcome("positive", "not_interested") == "positive"
    assert reply_outcome("negative", None) == "negative"
    assert reply_outcome(None, "meeting_booked") == "positive"
    assert reply_outcome(None, "unsubscribed") == "negative"
    assert reply_outcome(None, "not_interested") == "negative"
    assert reply_outcome("neutral", "replied") == "other"
    assert reply_outcome(None, None) == "other"


async def test_every_campaign_shows_the_same_funnel_and_replies_add_up(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Funnel")
    for first, tone, stop in (("Ann", "positive", None), ("Bob", "negative", None), ("Cy", None, "unsubscribed"), ("Di", None, None)):
        _, _, enrollment = await contact_in(db_session, rep, sequence, first)
        await sent(db_session, enrollment, 1, 30)
        await replied(db_session, enrollment, 10, tone=tone, stop=stop)
    _, _, quiet = await contact_in(db_session, rep, sequence, "Eve")
    await sent(db_session, quiet, 1, 20)
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel")
    row = next(r for r in body["campaigns"] if r["id"] == str(sequence))
    assert (row["sent"], row["replies"], row["positive"], row["negative"], row["other"]) == (5, 4, 1, 2, 1)
    assert row["positive"] + row["negative"] + row["other"] == row["replies"]
    assert body["total"]["sent"] >= 5
    assert body["note"]["meeting_window_days"] == MEETING_WITHIN_DAYS


async def test_a_reply_counts_at_the_last_step_sent_before_it_and_by_variant(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Steps", steps=3)
    _, _, enrollment = await contact_in(db_session, rep, sequence, "Ann")
    await sent(db_session, enrollment, 1, 60, variant="A")
    await sent(db_session, enrollment, 2, 40, variant="B")
    await sent(db_session, enrollment, 3, 5)
    await replied(db_session, enrollment, 20, tone="positive")
    await db_session.commit()
    detail = await get(api, rep.user_id, f"/{sequence}/funnel")
    by_key = {r["key"]: r for r in detail["steps"]}
    assert by_key["step:2:email:B"]["replies"] == 1 and by_key["step:2:email:B"]["positive"] == 1
    assert by_key["step:3:email:"]["replies"] == 0 and by_key["step:3:email:"]["sent"] == 1
    assert by_key["step:1:email:A"]["sent"] == 1


async def test_rep_and_channel_rows_show_who_dials_and_who_does_not(api, db_session):
    await an_admin(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step(0), call_step(0)], name=f"Mixed {uuid.uuid4().hex[:4]}")
    _, _, mine = await contact_in(db_session, rep, sequence, "Ann")
    await sent(db_session, mine, 1, 10)
    await sent(db_session, mine, 2, 9, kind="call", status="done", outcome="connected")
    _, _, theirs = await contact_in(db_session, other, sequence, "Bob")
    await sent(db_session, theirs, 1, 10)
    await db_session.commit()
    rows = (await get(api, rep.user_id, f"/{sequence}/funnel"))["reps"]
    calls = [r for r in rows if r["detail"] == "Call"]
    assert len(calls) == 1 and calls[0]["dials"] == 1 and calls[0]["connected"] == 1 and calls[0]["uses_calls"]
    emails = [r for r in rows if r["detail"] == "Email"]
    assert len(emails) == 2 and all(not r["uses_calls"] for r in emails)


async def test_a_meeting_counts_only_from_a_positive_reply_by_the_person_or_else_their_account(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Meetings")
    ann_contact, ann_company, ann = await contact_in(db_session, rep, sequence, "Ann")
    bob_contact, bob_company, bob = await contact_in(db_session, rep, sequence, "Bob")
    cy_contact, cy_company, cy = await contact_in(db_session, rep, sequence, "Cy")
    for enrollment, tone in ((ann, "positive"), (bob, "positive"), (cy, "negative")):
        await sent(db_session, enrollment, 1, 30)
        await replied(db_session, enrollment, 10, tone=tone)
    from app.models.contact import Contact

    ann_email = (await db_session.scalar(select(Contact.email).where(Contact.id == ann_contact))).lower()
    when = utc_now_naive() - timedelta(hours=5)
    await meeting(db_session, "Intro", ann_company, rep, when, [{"email": ann_email}])
    await meeting(db_session, "Other", bob_company, rep, when, [{"email": "someone@else.example"}])
    await meeting(db_session, "Cy's", cy_company, rep, when, [])
    await db_session.commit()
    row = next(r for r in (await get(api, rep.user_id, "/funnel"))["campaigns"] if r["id"] == str(sequence))
    assert (row["positive"], row["meetings"], row["meetings_at_account"]) == (2, 1, 1)
    assert row["meetings"] <= row["positive"]


async def test_a_click_opens_the_same_people_the_number_counts(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Lists")
    for first, tone in (("Ann", "positive"), ("Bob", "positive"), ("Cy", "negative")):
        _, _, enrollment = await contact_in(db_session, rep, sequence, first)
        await sent(db_session, enrollment, 1, 30)
        await replied(db_session, enrollment, 10, tone=tone)
    await db_session.commit()
    row = next(r for r in (await get(api, rep.user_id, "/funnel"))["campaigns"] if r["id"] == str(sequence))
    for measure in ("sent", "replies", "positive", "negative", "other", "meetings"):
        listed = await get(api, rep.user_id, f"/{sequence}/people", measure=measure)
        expected = {"sent": row["sent"], "replies": row["replies"], "positive": row["positive"], "negative": row["negative"], "other": row["other"], "meetings": row["meetings"]}[measure]
        assert listed["total"] == len(listed["people"]) == expected, measure
    step_list = await get(api, rep.user_id, f"/{sequence}/people", measure="positive", key="step:1:email:")
    assert step_list["total"] == 2


async def test_a_rep_without_scorecards_sees_only_their_own_campaigns(api, db_session):
    await an_admin(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Shared")
    _, _, mine = await contact_in(db_session, rep, sequence, "Ann")
    _, _, theirs = await contact_in(db_session, other, sequence, "Bob")
    await sent(db_session, mine, 1, 5)
    await sent(db_session, theirs, 1, 5)
    await db_session.commit()
    own = next(r for r in (await get(api, rep.user_id, "/funnel", role="ae"))["campaigns"] if r["id"] == str(sequence))
    everyone = next(r for r in (await get(api, rep.user_id, "/funnel"))["campaigns"] if r["id"] == str(sequence))
    assert (own["sent"], everyone["sent"]) == (1, 2)


async def test_an_unknown_campaign_is_not_found(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    response = await api.get(f"{BASE}/{uuid.uuid4()}/funnel", headers=bearer(token_for(ADMIN[0], "admin")))
    assert response.status_code == 404


async def test_a_meetings_card_names_the_channel_the_title_and_the_reply_that_led_to_it(api, db_session):
    from app.models.contact import Contact

    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step(0), call_step(0)], name=f"Card {uuid.uuid4().hex[:4]}")
    ann_contact, ann_company, ann = await contact_in(db_session, rep, sequence, "Ann")
    bob_contact, bob_company, bob = await contact_in(db_session, rep, sequence, "Bob")
    await sent(db_session, ann, 1, 30)  # Ann: an email, then a connected call, then her reply: the source is the phone
    await sent(db_session, ann, 2, 20, kind="call", status="done", outcome="connected")
    await replied(db_session, ann, 10, tone="positive")
    await sent(db_session, bob, 1, 30)  # Bob: an email only
    await replied(db_session, bob, 10, tone="positive")
    await db_session.execute(Contact.__table__.update().where(Contact.id == ann_contact).values(title="VP Engineering"))
    ann_email = (await db_session.scalar(select(Contact.email).where(Contact.id == ann_contact))).lower()
    when = utc_now_naive() - timedelta(hours=5)
    await meeting(db_session, "Ann intro", ann_company, rep, when, [{"email": ann_email}])
    await meeting(db_session, "Bob's team", bob_company, rep, when, [])
    await db_session.commit()
    from sqlalchemy import text

    ids = {title: str(i) for i, title in (await db_session.execute(text("SELECT id, title FROM meetings"))).all()}
    for measure in ("meetings", "meetings_at_account", "replies"):
        listed = (await get(api, rep.user_id, f"/{sequence}/people", measure=measure))["people"]
        by_name = {p["name"].split()[0]: p for p in listed}
        if measure == "meetings":
            assert set(by_name) == {"Ann"}
            ann_card = by_name["Ann"]
            assert (ann_card["source"], ann_card["designation"], ann_card["meeting_id"]) == ("Phone", "VP Engineering", ids["Ann intro"]) and ann_card["reply_at"] and ann_card["meeting_at"]
        elif measure == "meetings_at_account":
            assert set(by_name) == {"Bob"} and by_name["Bob"]["source"] == "Email" and by_name["Bob"]["meeting_id"] == ids["Bob's team"] and by_name["Bob"]["designation"] is None
        else:
            assert {p["name"].split()[0]: p["source"] for p in listed} == {"Ann": "Phone", "Bob": "Email"}


async def test_replies_are_the_answers_by_every_channel_with_their_own_tone_and_a_call_is_connected_by_its_record(api, db_session):
    """S-1.3: connected calls, LinkedIn replies and email replies are the campaign's replies; the tone is the answer's own; an accepted connect is not a reply."""
    from tests.gtm.factories import add_activity

    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step(0), call_step(0)], name=f"Answers {uuid.uuid4().hex[:4]}")
    now = utc_now_naive()
    people = {}
    for first in ("Ann", "Bob", "Cy", "Di", "Eve"):
        contact, _, enrollment = await contact_in(db_session, rep, sequence, first)
        await sent(db_session, enrollment, 1, 30)
        people[first] = (contact, enrollment)
    await sent(db_session, people["Ann"][1], 2, 20, kind="call", status="done")  # the step's own outcome is empty, as in production
    await sent(db_session, people["Bob"][1], 2, 20, kind="call", status="done")
    stamp = dict(created_at=now - timedelta(hours=18), created_by_id=rep.user_id)
    await add_activity(db_session, type="call", medium="call", source="manual", contact_id=people["Ann"][0], call_outcome="connected", metadata={"call_disposition": "demo_scheduled_booked"}, **stamp)
    await add_activity(db_session, type="call", medium="call", source="manual", contact_id=people["Bob"][0], call_outcome="connected", metadata={"call_disposition": "connected_not_interested"}, **stamp)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", contact_id=people["Cy"][0], content="Sounds good", metadata={"event": "reply_received", "reply_tone": "positive", "reply_tone_confidence": "high"}, **stamp)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", contact_id=people["Di"][0], content="ok", metadata={"event": "linkedin_connect_accepted"}, **stamp)  # not an answer
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel")
    row = next(r for r in body["campaigns"] if r["id"] == str(sequence))
    assert (row["replies"], row["positive"], row["negative"], row["other"]) == (3, 2, 1, 0)
    assert row["dials"] == 2 and row["connected"] == 2 and row["reached"] == 5


async def test_one_meeting_counts_once_the_rest_are_a_no_campaign_row_bounces_and_the_strip_show_and_the_test_campaign_does_not(api, db_session):
    """S-1.6: Meetings are distinct meetings tied to a reply (never above replies); a meeting no reply led to is in the No campaign row; Bounced is a sub-label on Email; Test is hidden."""
    from app.models.contact import Contact
    from sqlalchemy import text

    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Strip")
    hidden = await sequence_with(db_session, rep, [email_step(0)], name="Test")
    company = await company_for(db_session, rep, name="Shared Co")
    ann_contact, _, ann = await contact_in(db_session, rep, sequence, "Ann", company=company)
    bob_contact, _, bob = await contact_in(db_session, rep, sequence, "Bob", company=company)
    _, _, ghost = await contact_in(db_session, rep, hidden, "Ghost")
    for enrollment in (ann, bob, ghost):
        await sent(db_session, enrollment, 1, 30)
    for enrollment in (ann, bob):
        await replied(db_session, enrollment, 10, tone="positive")
    await db_session.execute(text("UPDATE sequence_step_runs SET bounced_at = now() - interval '2 hours' WHERE enrollment_id = :e"), {"e": ann.id})
    emails = [(await db_session.scalar(select(Contact.email).where(Contact.id == c))).lower() for c in (ann_contact, bob_contact)]
    when = utc_now_naive() - timedelta(hours=5)
    await meeting(db_session, "Both of them", company, rep, when, [{"email": emails[0]}, {"email": emails[1]}])  # one meeting, two people
    await meeting(db_session, "Nobody replied", await company_for(db_session, rep, name="Other Co"), rep, when, [])
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel")
    row = next(r for r in body["campaigns"] if r["id"] == str(sequence))
    assert row["meetings"] == 1 and row["meetings"] <= row["replies"] == 2 and row["bounced"] == 1
    assert body["no_campaign"]["meetings"] == 1 and "Test" not in [r["label"] for r in body["campaigns"]]
    assert body["total"]["sent"] == row["sent"]  # the hidden campaign is not in the total either
    assert body["strip"]["inboxes"] >= 0 and "manual_linkedin" in body["strip"]
    lines = (await api.get(f"{BASE}/breakup", params={"window_days": 7, "parent": f"{sequence}~all"}, headers=bearer(token_for(ADMIN[0], "admin")))).json()["breakups"][0]["channels"]
    assert next(line for line in lines if line["channel"] == "email")["note"] == "1 bounced"


async def _answer_call(session, rep, contact, hours_ago: float, disposition: str = "demo_scheduled_booked"):
    from tests.gtm.factories import add_activity

    await add_activity(session, type="call", medium="call", source="manual", created_by_id=rep.user_id, created_at=utc_now_naive() - timedelta(hours=hours_ago), contact_id=contact, call_outcome="connected", metadata={"call_disposition": disposition})


async def test_an_answer_counts_only_for_the_campaign_that_touched_the_person_first_once_and_replies_stay_within_reached(api, db_session):
    """Build, 21 Nov: no step before the answer, an enrolment that never started, an answer before the step, and a person in three campaigns: one answer, one campaign."""
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep, name="Triple Co")
    first = await campaign(db_session, rep, "First")
    second = await campaign(db_session, rep, "Second")
    third = await campaign(db_session, rep, "Third")
    quiet = await campaign(db_session, rep, "Quiet")
    ann, _, in_first = await contact_in(db_session, rep, first, "Ann", company=company)
    # The same person is in three more campaigns (the helper makes a person per call, so enrol Ann by hand).
    others = []
    for sequence in (second, third, quiet):
        await db_session.execute(text("UPDATE enrollments SET status = 'ended', stop_reason = 'not_interested' WHERE contact_id = :c AND status NOT IN ('ended', 'completed')"), {"c": ann})
        others.append(await enrolled(db_session, rep, sequence, ann))
    await sent(db_session, in_first, 1, 24 * 20)  # First touched her 20 days ago
    await sent(db_session, others[0], 1, 24 * 5)  # Second touched her 5 days ago: the latest step before the answer
    await sent(db_session, others[1], 1, 2)  # Third touched her AFTER the answer
    # Quiet never sent her anything (not started, or ended before sending).
    await _answer_call(db_session, rep, ann, 10)
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel", window_days=30)
    by_id = {r["id"]: r for r in body["campaigns"]}
    assert by_id[str(second)]["replies"] == 1  # the campaign whose latest step came before the answer
    assert str(first) not in by_id or by_id[str(first)]["replies"] == 0  # one answer, one campaign
    assert by_id[str(third)]["replies"] == 0 and (str(quiet) not in by_id or by_id[str(quiet)]["replies"] == 0)
    assert body["total"]["replies"] == 1  # each answer once in All campaigns
    assert all(r["replies"] <= r["reached"] for r in (*body["campaigns"], body["total"]))


async def test_an_answer_with_no_step_inside_sixty_days_counts_for_no_campaign(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Old step")
    ann, _, enrollment = await contact_in(db_session, rep, sequence, "Ann")
    await sent(db_session, enrollment, 1, 24 * 61)  # last step 61 days before the answer
    await _answer_call(db_session, rep, ann, 10)
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel", window_days=30)
    row = next((r for r in body["campaigns"] if r["id"] == str(sequence)), None)
    assert row is None or row["replies"] == 0
    assert body["total"]["replies"] == 0


async def test_partnerships_keeps_its_own_rule_for_a_reply(api, db_session):
    from gtm.modules.analytics import campaign_funnel
    from gtm.modules.analytics.window import Window
    from gtm.platform import workspace

    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Partner rule")
    ann, _, enrollment = await contact_in(db_session, rep, sequence, "Ann")
    await _answer_call(db_session, rep, ann, 10)  # a call answer with no step: Sales' new rule would not count it, either way
    await replied(db_session, enrollment, 5, tone="positive")
    await db_session.commit()
    now = utc_now_naive()
    found = await campaign_funnel.facts(db_session, Window(now - timedelta(days=30), now), [], by_answers=False)
    mine = [r for r in found.replies if r.sequence_id == sequence]
    assert len(mine) == 1 and mine[0].outcome == "positive"  # from replied_at alone, as before
    assert workspace.SALES  # the default for Sales stays by-answers (see the tests above)


async def test_reached_in_it_now_and_no_campaign_each_open_the_list_they_count(api, db_session):
    """S-1.3: every number opens its list: Reached and In it now as people, No campaign as meetings."""
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Lists")
    for first in ("Ann", "Bob"):
        _, _, enrollment = await contact_in(db_session, rep, sequence, first)
        await sent(db_session, enrollment, 1, 30)
        if first == "Bob":
            await sent(db_session, enrollment, 2, 20)  # two touches, still one person reached
    await meeting(db_session, "Nobody replied", await company_for(db_session, rep, name="Lonely Co"), rep, utc_now_naive() - timedelta(hours=5), [])
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel")
    row = next(r for r in body["campaigns"] if r["id"] == str(sequence))
    for measure, count in (("reached", row["reached"]), ("active", row["active"])):
        listed = await get(api, rep.user_id, f"/{sequence}/people", measure=measure, key="all")
        assert count == 2 and listed["total"] == len(listed["people"]) == count, measure
    meetings_list = await get(api, rep.user_id, "/no-campaign-meetings")
    assert meetings_list["total"] == len(meetings_list["meetings"]) == body["no_campaign"]["meetings"] >= 1
    assert "Lonely Co" in {m["account"] for m in meetings_list["meetings"]}


async def test_the_new_list_routes_follow_the_same_scope_as_the_row_they_open_for_each_role(api, db_session):
    """Access: someone who only sees their own campaigns gets none of the team's No campaign meetings and only their own people and drafts; the full-view role gets all."""
    await an_admin(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Scoped")
    _, _, mine = await contact_in(db_session, rep, sequence, "Ann")
    _, _, theirs = await contact_in(db_session, other, sequence, "Bob")
    await sent(db_session, mine, 1, 5)
    await sent(db_session, theirs, 1, 5)
    await meeting(db_session, "Team meeting", await company_for(db_session, other, name="Elsewhere Co"), other, utc_now_naive() - timedelta(hours=3), [])
    await db_session.commit()
    # Own-only role: the team's meetings are not theirs, the row is hidden, the list is empty.
    own_funnel = await get(api, rep.user_id, "/funnel", role="ae")
    assert own_funnel["no_campaign"] is None
    assert (await get(api, rep.user_id, "/no-campaign-meetings", role="ae")) == {"total": 0, "meetings": []}
    # Full-view role: the row and its list agree and hold the team's meeting.
    full_funnel = await get(api, rep.user_id, "/funnel")
    full = await get(api, rep.user_id, "/no-campaign-meetings")
    assert full["total"] == len(full["meetings"]) == full_funnel["no_campaign"]["meetings"] >= 1 and "Elsewhere Co" in {m["account"] for m in full["meetings"]}
    # People behind Reached and In it now: own-only sees only their own enrolments.
    for measure in ("reached", "active"):
        own = await get(api, rep.user_id, f"/{sequence}/people", role="ae", measure=measure, key="all")
        everyone = await get(api, rep.user_id, f"/{sequence}/people", measure=measure, key="all")
        assert own["total"] == 1 and everyone["total"] == 2, measure
        assert {p["name"] for p in own["people"]} <= {p["name"] for p in everyone["people"]} and len(own["people"]) == 1
    # The strip's drafts by rep: own-only sees only themselves.
    assert {r["id"] for r in own_funnel["strip"]["drafts_by_rep"]} <= {str(rep.user_id)}


async def test_the_later_of_the_enrolments_reply_and_an_answer_wins(api, db_session):
    """Reply first, call after = the call; call first, reply after = the reply (on the last message step before it)."""
    from gtm.modules.analytics import campaign_funnel
    from gtm.modules.analytics.window import Window

    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step(0), call_step(0)], name=f"Later {uuid.uuid4().hex[:4]}")
    ann, _, call_last = await contact_in(db_session, rep, sequence, "Ann")
    bob, _, reply_last = await contact_in(db_session, rep, sequence, "Bob")
    for enrollment in (call_last, reply_last):
        await sent(db_session, enrollment, 1, 60)
        await sent(db_session, enrollment, 2, 50, kind="call", status="done")
    await replied(db_session, call_last, 40, tone="positive")  # replied 40 h ago, then a call 20 h ago
    await _answer_call(db_session, rep, ann, 20)
    await replied(db_session, reply_last, 10, tone="positive")  # call 40 h ago, then replied 10 h ago
    await _answer_call(db_session, rep, bob, 40)
    await db_session.commit()
    now = utc_now_naive()
    found = await campaign_funnel.facts(db_session, Window(now - timedelta(days=7), now), [])
    by_enrollment = {r.enrollment_id: r for r in found.replies}
    assert by_enrollment[call_last.id].source == "call" and by_enrollment[call_last.id].kind == "call"  # the call is later
    assert by_enrollment[reply_last.id].kind == "email" and by_enrollment[reply_last.id].at > now - timedelta(hours=12)  # the reply (10 h ago) is later: at its own time, on the last message step before it


async def test_a_call_answer_to_a_person_reached_by_email_reads_reached_by_email_answered_by_call_and_the_numbers_do_not_move(api, db_session):
    """S-1.12: the channel line says how the reply ANSWERED when that is not how the campaign REACHED the person; same channel says nothing extra; no figure changes."""
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step(0)], name=f"Split {uuid.uuid4().hex[:4]}")
    people = {}
    for first in ("Gus", "Hal"):
        contact, _, enrollment = await contact_in(db_session, rep, sequence, first)
        await sent(db_session, enrollment, 1, 30)
        people[first] = contact
        if first == "Hal":
            await replied(db_session, enrollment, 10)  # emailed, answered by email
    await _answer_call(db_session, rep, people["Gus"], 18, "connected_not_interested")  # emailed, answered by a connected call
    await db_session.commit()
    body = await get(api, rep.user_id, "/funnel")
    row = next(r for r in body["campaigns"] if r["id"] == str(sequence))
    lines = (await api.get(f"{BASE}/breakup", params={"window_days": 7, "parent": f"{sequence}~all"}, headers=bearer(token_for(ADMIN[0], "admin")))).json()["breakups"][0]["channels"]
    email = next(line for line in lines if line["channel"] == "email")
    assert email["answered"] == ["1 · reached by email / answered by call"]
    assert email["replies"] == row["replies"] == 2  # the line adds up to its row as before
