"""Every count on a rep's own page opens the list of exactly what it counts (Rakesh, 12 Nov).

For each measure the page's number, the Accounts, Prospects or Deals page it opens and its ids must agree; someone else's figures need the
right to see every scorecard.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

RECENT = timedelta(hours=3)
OLD = timedelta(days=60)
PAGES = {"accounts": "/api/v2/accounts", "people": "/api/v2/prospects", "deals": "/api/v2/deals"}


async def _world(db):
    tag = uuid.uuid4().hex[:6]
    admin = await make_user(db, role="admin", name="Head", email=f"head.{tag}@beacon.li")
    sdr = await make_user(db, role="sdr", name="Sam SDR", email=f"sam.{tag}@beacon.li")
    ae = await make_user(db, role="ae", name="Ada AE", email=f"ada.{tag}@beacon.li")
    for user, role in ((sdr, "sdr"), (ae, "ae")):
        await db.execute(text("INSERT INTO sales_plan_people (user_id, plan_role, active, updated_at) VALUES (:u, :r, true, now())"), {"u": user, "r": role})
    now = utc_now_naive()
    first = await make_account(db, name="First Co", sdr_id=sdr, assigned_to_id=ae, sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    second = await make_account(db, name="Second Co", sdr_id=sdr, sdr_assigned_at=now - OLD, prospected_at=now - OLD)
    gone = await make_account(db, name="Gone Co", sdr_id=sdr, deleted_at=now)
    people = [await make_prospect(db, first, sdr_id=sdr, assigned_to_id=ae, email=f"p{i}.{tag}@first.example") for i in range(2)]
    other = await make_prospect(db, second, sdr_id=sdr, email=f"q.{tag}@second.example")
    lost = await make_prospect(db, gone, sdr_id=sdr, email=f"r.{tag}@gone.example")
    call = dict(type="call", medium="call", source="manual", created_by_id=sdr, created_at=now - RECENT)
    await add_activity(db, **call, contact_id=people[0], call_outcome="connected")
    await add_activity(db, **call, contact_id=people[1], call_outcome="attempted")
    await add_activity(db, **call, contact_id=other, call_outcome="attempted")
    await add_activity(db, **call, contact_id=lost, call_outcome="connected")
    sent = dict(type="email", medium="email", source="instantly", external_source="instantly", email_from=f"sam.{tag}@beacon.li", created_at=now - RECENT)
    await add_activity(db, **sent, contact_id=people[0], email_to=f"p0.{tag}@first.example", email_message_id="live-1", metadata={"event_type": "email_sent"}, created_by_id=sdr)
    await add_activity(db, type="email", medium="email", source="personal_email_sync", contact_id=other, email_from=f"q.{tag}@second.example", email_to=f"sam.{tag}@beacon.li", email_message_id="in-1", created_by_id=sdr, created_at=now - RECENT)
    # The deals sit at accounts of their own: a call, email or LinkedIn touch at an account where a deal is being worked, or that is a customer, is not outreach (20 Nov).
    deal = await make_deal(db, await make_account(db, name="Deal Co A", sdr_id=sdr, assigned_to_id=ae), name="First Co deal", stage="demo_done", assigned_to_id=ae, sdr_id=sdr)
    later = await make_deal(db, await make_account(db, name="Deal Co B", sdr_id=sdr), name="Second Co deal", stage="qualified_lead", assigned_to_id=ae, sdr_id=sdr)
    for moved, stage in ((deal, "demo_scheduled"), (deal, "demo_done"), (later, "demo_scheduled"), (later, "qualified_lead")):
        await insert_row(db, "deal_stage_history", deal_id=moved, from_stage=None, to_stage=stage, changed_at=now - (OLD if moved == later and stage == "demo_scheduled" else RECENT))
    await db.commit()
    return {"admin": token_for(admin, role="admin"), "sdr": token_for(sdr, role="sdr"), "ae": token_for(ae, role="ae"), "sdr_id": sdr, "ae_id": ae}


async def _get(api, path, who, **params):
    response = await api.get(path, params={"window_days": 7, **params}, headers=bearer(who))
    assert response.status_code == 200, response.text
    return response.json()


def _count(body, key):
    steps = {step["key"]: step["count"] for step in body["steps"]}
    tiles = {"people_reached": body["activity"]["reached"], "people_responded": body["activity"]["responded"], "new_meetings": body["activity"]["new_meetings"]}
    return steps[key] if key in steps else tiles[key]


async def _listed(api, kind, who, key, **params):
    body = await _get(api, PAGES[kind], who, drill=key, drill_days=7, limit=100, **{k: v for k, v in params.items()})
    if "columns" in body:
        return {card["id"] for column in body["columns"] for card in column["deals"]}
    assert body.get("total", len(body["items"])) == len(body["items"])
    return {item["id"] for item in body["items"]}


async def test_every_count_on_my_numbers_is_the_length_of_the_list_it_opens(api, db_session):
    from gtm.modules.analytics.drill import KINDS

    w = await _world(db_session)
    seen = {}
    for who, role in (("sdr", "sdr"), ("ae", "ae")):
        body = await _get(api, "/api/v2/analytics/mine", w[who])
        for key, kind in KINDS.items():
            if key not in {step["key"] for step in body["steps"]} and key not in ("people_reached", "people_responded", "new_meetings"):
                continue
            ids = await _listed(api, kind, w[who], key)
            assert len(ids) == _count(body, key), (role, key)
            seen[(role, key)] = len(ids)
    # The world has something behind the interesting ones, so equal is not just zero equals zero.
    assert seen[("sdr", "reached")] == 2 and seen[("sdr", "responded")] == 2 and seen[("sdr", "assigned")] == 1 and seen[("sdr", "prospected")] == 1
    assert seen[("sdr", "meeting")] == 1 and seen[("sdr", "demo_done")] == 1 and seen[("ae", "new_meetings")] == 1
    assert seen[("sdr", "people_reached")] == 3 and seen[("sdr", "people_responded")] == 2  # the deleted account's person is not listed or counted


async def test_the_calls_and_emails_tiles_are_the_length_of_their_lists(api, db_session):
    w = await _world(db_session)
    body = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    for kind, count in (("calls", body["activity"]["calls"]), ("emails", body["activity"]["emails"])):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind=kind)
        assert listed["total"] == len(listed["items"]) == count and count > 0, kind
        assert {item["channel"] for item in listed["items"]} == {kind[:-1]}


async def test_a_figure_that_is_nobody_elses_to_open_is_refused_without_the_scorecards_right(api, db_session):
    w = await _world(db_session)
    for kind, path in PAGES.items():
        key = {"accounts": "reached", "people": "people_reached", "deals": "meeting"}[kind]
        mine = await api.get(path, params={"drill": key, "drill_user": str(w["ae_id"])}, headers=bearer(w["sdr"]))
        assert mine.status_code == 403, kind
        assert (await api.get(path, params={"drill": key, "drill_user": str(w["sdr_id"])}, headers=bearer(w["sdr"]))).status_code == 200
        assert (await api.get(path, params={"drill": key, "drill_user": str(w["sdr_id"])}, headers=bearer(w["admin"]))).status_code == 200
        assert (await api.get(path, params={"drill": "nonsense"}, headers=bearer(w["admin"]))).status_code == 422
    assert (await api.get("/api/v2/analytics/mine/activity-rows", params={"kind": "calls", "user_id": str(w["ae_id"])}, headers=bearer(w["sdr"]))).status_code == 403
    # A measure belongs to one kind of page.
    assert (await api.get(PAGES["deals"], params={"drill": "reached"}, headers=bearer(w["admin"]))).status_code == 422


async def test_the_lines_under_the_tiles_open_exactly_what_they_count(api, db_session):
    """Connected calls, positive and negative replies: the number under a tile is the length of the list behind it."""
    w = await _world(db_session)
    # The tone is the call's own (its disposition's flags), not the person's old label (S-1.4).
    await db_session.execute(text("UPDATE activities SET metadata = COALESCE(metadata, '{}'::jsonb) || CAST(:m AS jsonb) WHERE type = 'call' AND contact_id IN (SELECT id FROM contacts WHERE email LIKE 'p0.%')"), {"m": '{"call_disposition": "demo_scheduled_booked"}'})
    # q.* answered by email: the tone is that reply's own read.
    await db_session.execute(text("UPDATE activities SET metadata = COALESCE(metadata, '{}'::jsonb) || CAST(:m AS jsonb) WHERE type = 'email' AND contact_id IN (SELECT id FROM contacts WHERE email LIKE 'q.%')"), {"m": '{"reply_tone": "negative", "reply_tone_confidence": "high"}'})
    await db_session.commit()
    body = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    activity = body["activity"]
    assert activity["connected"] == 2 and (activity["positive"], activity["negative"]) == (1, 1)
    connected = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls", connected=True)
    assert connected["all_total"] == connected["total"] == len(connected["items"]) == activity["connected"]
    assert {item["outcome"] for item in connected["items"]} == {"connected", "demo_scheduled_booked"}
    for key, count in (("people_positive", activity["positive"]), ("people_negative", activity["negative"])):
        assert len(await _listed(api, "people", w["sdr"], key)) == count, key


async def test_an_activity_list_can_be_searched_by_person_or_company_filtered_by_channel_and_paged(api, db_session):
    from gtm.modules.plan.activity_rows import QuotaActivityRows, _Raw, page

    when = utc_now_naive()
    raws = [_Raw(at=when - timedelta(minutes=n), channel="email" if n % 2 else "call", kind="send", person=f"Person {n}") for n in range(450)]
    raws.append(_Raw(at=when, channel="whatsapp", kind="touch", person="Wanda Other"))
    everything = await page(db_session, raws)
    assert isinstance(everything, QuotaActivityRows) and everything.all_total == everything.total == 451 and len(everything.items) == 200 and (everything.offset, everything.limit) == (0, 200)
    second = await page(db_session, raws, offset=200)
    assert len(second.items) == 200 and second.items[0].at < everything.items[-1].at and (await page(db_session, raws, offset=400)).items.__len__() == 51
    found = await page(db_session, raws, q="  person 4 ")
    assert found.total == 61 and found.all_total == 451 and all("Person 4" in (item.person or "") for item in found.items)
    emails = await page(db_session, raws, channel="email")
    assert emails.total == 225 and {item.channel for item in emails.items} == {"email"}
    assert (await page(db_session, raws, channel="other")).total == 1 and (await page(db_session, raws, channel="linkedin")).total == 0
    assert (await page(db_session, raws, q="wanda", channel="other")).items[0].person == "Wanda Other"


async def test_the_activity_endpoints_take_a_search_a_channel_and_a_page(api, db_session):
    w = await _world(db_session)
    everything = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls")
    assert everything["all_total"] == everything["total"] >= 3
    one = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls", limit=1, offset=1)
    assert len(one["items"]) == 1 and one["total"] == everything["total"] and one["offset"] == 1
    firm = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls", q="first co")
    assert 0 < firm["total"] < everything["total"] and firm["all_total"] == everything["all_total"] and {i["account"] for i in firm["items"]} == {"First Co"}
    assert (await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls", channel="email"))["total"] == 0


async def test_linkedin_connects_and_messages_are_counted_apart_and_each_opens_its_list(api, db_session):
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Li Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    people = [await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"li{i}.{uuid.uuid4().hex[:6]}@li.example") for i in range(3)]
    sent = dict(type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await add_activity(db_session, **sent, contact_id=people[0], content="Hi", metadata={"event": "linkedin_connect"})
    await add_activity(db_session, **sent, contact_id=people[1], content="Hi", metadata={"event": "linkedin_connect"})
    await add_activity(db_session, **sent, contact_id=people[2], content="Thanks for connecting", metadata={"event": "linkedin_message"})
    await db_session.commit()
    body = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    me = body["activity"]
    assert (me["linkedin_connects"], me["linkedin_messages"], me["linkedin"]) == (2, 1, 3)
    for kind, count in (("linkedin_connects", 2), ("linkedin_messages", 1)):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind=kind)
        assert listed["total"] == len(listed["items"]) == count, kind
        assert {item["channel"] for item in listed["items"]} == {"linkedin"}
    team = await _get(api, "/api/v2/analytics/activity", w["admin"])
    row = next(r for r in team["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert (row["linkedin_connects"], row["linkedin_messages"]) == (2, 1)


async def test_accepted_follows_the_watchtower_link_and_every_email_number_opens_its_list(api, db_session):
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Acc Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    people = [await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"ac{i}.{uuid.uuid4().hex[:6]}@acc.example") for i in range(3)]
    sent = dict(type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT)
    # The words a rep types never decide it: only the link Watchtower keeps for the rep and the person does.
    await add_activity(db_session, **sent, contact_id=people[0], content="Hi", metadata={"event": "linkedin_connect"})
    await add_activity(db_session, **sent, contact_id=people[1], content="accepted, follow-up booked", metadata={"event": "linkedin_connect"})
    await insert_row(db_session, "contact_linkedin_link", contact_id=people[0], user_id=w["sdr_id"], status="connected", source="watchtower", updated_at=now)
    # A bounced campaign email, for the rep who sent it.
    sequence = await insert_row(db_session, "sequences", name="Cadence", shared=True, owner_id=w["sdr_id"], created_at=now, updated_at=now)
    enrollment = await insert_row(db_session, "enrollments", contact_id=people[2], sequence_id=sequence, enrolled_by=w["sdr_id"], sender_id=w["sdr_id"], enrolled_at=now, current_step=1, status="active")
    await insert_row(db_session, "outreach_draft", enrollment_id=enrollment, contact_id=people[2], workspace="sales", channel="email", subject="Hello", status="sent", sent_at=now - RECENT, bounced_at=now - RECENT)
    await db_session.commit()

    team = await _get(api, "/api/v2/analytics/activity", w["admin"])
    row = next(r for r in team["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert (row["linkedin_connects"], row["accepted"], row["email_bounced"]) == (2, 1, 1)
    for kind, key in (("linkedin_accepted", "accepted"), ("linkedin_connects", "linkedin_connects"), ("email_bounced", "email_bounced"), ("email_replies", "email_replies"), ("emails", "emails"), ("calls", "calls")):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind=kind, user_id=str(w["sdr_id"]))
        assert listed["total"] == len(listed["items"]) == row[key], kind
    for tone, key in (("positive", "email_positive"), ("negative", "email_negative")):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind="email_replies", user_id=str(w["sdr_id"]), tone=tone)
        assert listed["total"] == len(listed["items"]) == row[key], tone
    connected = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind="calls", user_id=str(w["sdr_id"]), connected=True)
    assert connected["total"] == row["connected"]


async def test_responded_breaks_up_by_way_of_answering_and_every_line_carries_what_was_written(api, db_session):
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Say Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    people = [await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"sy{i}.{uuid.uuid4().hex[:6]}@say.example") for i in range(2)]
    sent = dict(type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await add_activity(db_session, **sent, contact_id=people[0], content="Hello Ana, saw your launch", metadata={"event": "linkedin_message"})
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", created_at=now - RECENT, contact_id=people[0], content="Sounds interesting, send details", metadata={"event": "reply_received"})
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", created_at=now - RECENT, contact_id=people[1], content="Not for us", metadata={"event": "reply_received"})
    await db_session.commit()

    team = await _get(api, "/api/v2/analytics/activity", w["admin"])
    row = next(r for r in team["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert row["linkedin_replies"] == 2 and row["linkedin_messages"] == 1
    path = "/api/v2/analytics/mine/activity-rows"
    asked = dict(user_id=str(w["sdr_id"]))
    messages = await _get(api, path, w["admin"], kind="linkedin_messages", **asked)
    assert [item["text"] for item in messages["items"]] == ["Hello Ana, saw your launch"]
    for kind, count in (("linkedin_replies", row["linkedin_replies"]), ("responded", row["responded"]), ("email_replies", row["email_replies"])):
        listed = await _get(api, path, w["admin"], kind=kind, **asked)
        assert listed["total"] == len(listed["items"]) == count, kind
    replies = await _get(api, path, w["admin"], kind="linkedin_replies", **asked)
    assert {item["text"] for item in replies["items"]} == {"Sounds interesting, send details", "Not for us"}
    # The search reaches the words too.
    found = await _get(api, path, w["admin"], kind="linkedin_replies", q="send details", **asked)
    assert found["total"] == 1 and found["all_total"] == 2
    # Each person once in Responded, however many ways they answered: the loop above already holds its length to the number.
    everyone = await _get(api, path, w["admin"], kind="responded", tone="negative", **asked)
    assert everyone["total"] == len(everyone["items"]) <= row["responded"]


async def test_the_team_line_is_every_reps_work_in_one_and_each_number_opens_the_list_it_counts(api, db_session):
    """R4.8: reached, calls (connected), emails (replies, positive, negative), LinkedIn connects (accepted), messages (replies, positive, negative), responded, meetings."""
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Team Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    people = [await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"tm{i}.{uuid.uuid4().hex[:6]}@team.example") for i in range(3)]
    sent = dict(type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await add_activity(db_session, **sent, contact_id=people[0], content="Hi", metadata={"event": "linkedin_connect"})
    await add_activity(db_session, **sent, contact_id=people[1], content="Hello there", metadata={"event": "linkedin_message"})
    await insert_row(db_session, "contact_linkedin_link", contact_id=people[0], user_id=w["sdr_id"], status="connected", source="watchtower", updated_at=now)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", created_at=now - RECENT, contact_id=people[1], content="Sounds good", metadata={"event": "reply_received"})
    await db_session.execute(text("UPDATE activities SET metadata = metadata || CAST(:m AS jsonb) WHERE contact_id = :p AND metadata->>'event' = 'reply_received'"), {"p": people[1], "m": '{"reply_tone": "positive", "reply_tone_confidence": "high"}'})
    await db_session.commit()

    body = await _get(api, "/api/v2/analytics/activity", w["admin"])
    line, rows = body["team"], [*body["sdrs"], *body["aes"], *body["others"]]
    assert line["calls"] == sum(r["calls"] for r in rows) > 0 and line["connected"] == sum(r["connected"] for r in rows) > 0 and line["emails"] == sum(r["emails"] for r in rows) > 0
    assert line["accepted"] == 1 and line["linkedin_connects"] == 1 and line["linkedin_messages"] == 1 and line["linkedin_replies"] == 1 and line["linkedin_positive"] == 1
    path = "/api/v2/analytics/activity/team-rows"
    for kind, key, extra in (
        ("calls", "calls", {}), ("calls", "connected", {"connected": True}), ("emails", "emails", {}), ("email_replies", "email_replies", {}), ("email_replies", "email_positive", {"tone": "positive"}), ("email_replies", "email_negative", {"tone": "negative"}),
        ("linkedin_connects", "linkedin_connects", {}), ("linkedin_accepted", "accepted", {}), ("linkedin_messages", "linkedin_messages", {}), ("linkedin_replies", "linkedin_replies", {}), ("linkedin_replies", "linkedin_positive", {"tone": "positive"}),
        ("linkedin_replies", "linkedin_negative", {"tone": "negative"}), ("responded", "responded", {}), ("responded", "responded_positive", {"tone": "positive"}), ("responded", "responded_negative", {"tone": "negative"}),
    ):
        listed = await _get(api, path, w["admin"], kind=kind, **extra)
        assert listed["all_total"] == listed["total"] == len(listed["items"]) == line[key], (kind, key, extra)
    for key, number in (("team_people_reached", line["reached"]), ("team_people_responded", line["responded"]), ("team_people_positive", line["responded_positive"]), ("team_people_negative", line["responded_negative"])):
        assert len(await _listed(api, "people", w["admin"], key)) == number, key
    assert line["reached"] >= 3 and line["responded"] >= 3
    assert (await api.get(path, params={"kind": "calls"}, headers=bearer(w["sdr"]))).status_code == 403
    assert (await api.get(PAGES["people"], params={"drill": "team_people_reached"}, headers=bearer(w["sdr"]))).status_code == 403


async def test_every_funnel_number_opens_its_list_and_by_person_agrees_with_activity(api, db_session):
    """R4.8 / Verify's findings: the team's steps, the people header and each By-person cell open what they count; By person Responded is the Activity tab's Responded."""
    from gtm.modules.analytics.drill import KINDS

    w = await _world(db_session)
    funnel = await _get(api, "/api/v2/analytics/funnel", w["admin"])
    steps = {step["key"]: step["count"] for step in funnel["steps"]}
    for key in ("new_accounts", "assigned", "prospected", "reached", "responded", "meeting", "demo_done", "qualified", "poc", "commercial", "won"):
        ids = await _listed(api, KINDS[f"team_{key}"], w["admin"], f"team_{key}")
        assert len(ids) == steps[key], key
    assert steps["reached"] >= 1 and steps["responded"] >= 1
    people = funnel["people"]
    for key, count in (("team_people_reached", people["reached"]), ("team_people_responded", people["responded"]), ("team_people_positive", people["positive"]), ("team_people_negative", people["negative"])):
        assert len(await _listed(api, "people", w["admin"], key)) == count, key
    activity = await _get(api, "/api/v2/analytics/activity", w["admin"])
    for row in funnel["by_rep"]:
        mine = next(r for r in [*activity["sdrs"], *activity["aes"], *activity["others"]] if r["id"] == row["id"])
        assert row["reached"] <= mine["reached"] and row["responded"] <= mine["responded"]  # the same people sets; the funnel leaves out people at a deleted or merged account
        for key in ("reached", "responded"):
            listed = await api.get(PAGES["people"], params={"drill": f"people_{key}", "drill_user": row["id"], "drill_days": 7, "limit": 100}, headers=bearer(w["admin"]))
            assert listed.status_code == 200 and len(listed.json()["items"]) == row[key], (row["name"], key)
        for key in ("meeting", "demo_done", "qualified", "won"):
            assert len(await _listed(api, "deals", w["admin"], key, drill_user=row["id"])) == row[key if key != "meeting" else "meeting"], (row["name"], key)
    assert (await api.get(PAGES["accounts"], params={"drill": "team_reached"}, headers=bearer(w["sdr"]))).status_code == 403


async def _touched(db, w, name, *, stage=None, customer=False):
    """An account with one person the SDR called, emailed and messaged on LinkedIn, and a deal at ``stage`` or a won one."""
    now = utc_now_naive()
    tag = uuid.uuid4().hex[:6]
    account = await make_account(db, name=name, sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
    person = await make_prospect(db, account, sdr_id=w["sdr_id"], email=f"x.{tag}@{name.lower()}.example")
    sam = await db.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    if customer:
        await make_deal(db, account, name=f"{name} won", stage="closed_won", assigned_to_id=w["ae_id"])
    if stage:
        await make_deal(db, account, name=f"{name} open", stage=stage, assigned_to_id=w["ae_id"])
    await add_activity(db, type="call", medium="call", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT, contact_id=person, call_outcome="connected")
    await add_activity(db, type="email", medium="email", source="instantly", external_source="instantly", email_from=sam, email_to=f"x.{tag}@{name.lower()}.example", email_message_id=f"o-{tag}", metadata={"event_type": "email_sent"}, created_by_id=w["sdr_id"], contact_id=person, created_at=now - RECENT)
    await add_activity(db, type="email", medium="email", source="personal_email_sync", contact_id=person, email_from=f"x.{tag}@{name.lower()}.example", email_to=sam, email_message_id=f"i-{tag}", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT, contact_id=person, content="Hi", metadata={"event": "linkedin_connect"})
    await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT, contact_id=person, content="Thanks", metadata={"event": "linkedin_message"})
    await db.commit()


async def test_touches_at_customers_and_at_accounts_with_a_deal_being_worked_are_not_outreach_anywhere(api, db_session):
    w = await _world(db_session)
    sdr_row = lambda body: next(r for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))  # noqa: E731
    before = sdr_row(await _get(api, "/api/v2/analytics/activity", w["admin"]))
    keys = ("calls", "connected", "emails", "email_replies", "linkedin_connects", "linkedin_messages", "reached", "responded")
    # Zellis: a customer that also has an open deal at Qualified lead. Another: an open deal at Demo scheduled. Neither counts.
    await _touched(db_session, w, "Zellis", stage="qualified_lead", customer=True)
    await _touched(db_session, w, "Demoing", stage="demo_scheduled")
    # Kyriba shape in the same breath: a deal being worked (commercial negotiation).
    await _touched(db_session, w, "Kyriba", stage="commercial_negotiation")
    assert {k: sdr_row(await _get(api, "/api/v2/analytics/activity", w["admin"]))[k] for k in keys} == {k: before[k] for k in keys}
    # A customer with nothing open is not outreach either; a Marketing Lead (MQL) or a reprospect deal still is.
    await _touched(db_session, w, "Customer Only", customer=True)
    assert {k: sdr_row(await _get(api, "/api/v2/analytics/activity", w["admin"]))[k] for k in keys} == {k: before[k] for k in keys}
    await _touched(db_session, w, "Lead Only", stage="new_stage_18")
    await _touched(db_session, w, "Parked", stage="reprospect")
    after = sdr_row(await _get(api, "/api/v2/analytics/activity", w["admin"]))
    for key in ("calls", "emails", "email_replies", "linkedin_connects", "linkedin_messages"):
        assert after[key] == before[key] + 2, key
    # The lists agree with the numbers, and so does the Quota card list's pass.
    for kind, key in (("calls", "calls"), ("emails", "emails"), ("email_replies", "email_replies"), ("linkedin_connects", "linkedin_connects"), ("linkedin_messages", "linkedin_messages")):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind=kind, user_id=str(w["sdr_id"]))
        assert listed["total"] == len(listed["items"]) == after[key], kind


async def test_the_quota_card_shows_the_activity_tabs_numbers_and_each_opens_the_same_list(api, db_session, monkeypatch):
    """Quota == Activity for the same person and period, and every Quota activity figure's list is the pass that counted it (R4.6, R3.6).

    The pay gate's Touches and Dials keep their old rule until ``PAY_GATE_USES_ACTIVITY_PASS`` is switched on: they then equal Activity too.
    """
    from gtm.modules.plan import activity as plan_activity

    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Quota Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"qq.{uuid.uuid4().hex[:6]}@quota.example")
    await add_activity(db_session, type="linkedin", medium="linkedin", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT, contact_id=person, content="Hello there", metadata={"event": "linkedin_message"})
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", created_at=now - RECENT, contact_id=person, content="Yes please", metadata={"event": "reply_received"})
    # A call on a deal past the demo is the AE working it: out of Activity.
    late = await make_deal(db_session, await make_account(db_session, name="Past Demo Co"), name="Late", stage="poc_wip", assigned_to_id=w["ae_id"])
    await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=w["sdr_id"], created_at=now - RECENT, contact_id=person, call_outcome="attempted", deal_id=late)
    # A calendar answer is not a reply.
    await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=person, email_from="qq@quota.example", email_to="sam@beacon.li", email_subject="Accepted: Intro call", email_message_id=f"cal-{uuid.uuid4().hex[:6]}", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await db_session.commit()

    async def check(gate_on: bool):
        monkeypatch.setattr(plan_activity, "PAY_GATE_USES_ACTIVITY_PASS", gate_on)
        team = await _get(api, "/api/v2/analytics/activity", w["admin"])
        row = next(r for r in team["sdrs"] if r["id"] == str(w["sdr_id"]))
        card = await _get(api, f"/api/v2/plan/people/{w['sdr_id']}", w["admin"], period="month")
        measures = {m["key"]: m["value"] for m in card["sdr"]["activity"]}
        assert (measures["emails"], measures["linkedin"], measures["responded"]) == (row["emails"], row["linkedin"], row["responded"])
        assert row["email_replies"] == 1  # the world's one reply, not the calendar answer
        if gate_on:
            assert measures["dials"] == row["calls"] and measures["touches"] == row["calls"] + row["emails"] + row["linkedin"]
        else:
            assert measures["dials"] == row["calls"] + 1  # the call on the past-demo deal still counts for the gate, as before
        for kind, count in (("dials", measures["dials"]), ("emails", row["emails"]), ("linkedin", row["linkedin"]), ("touches", measures["touches"]), ("responded", row["responded"]), ("linkedin_replies", row["linkedin_replies"])):
            listed = await _get(api, f"/api/v2/plan/people/{w['sdr_id']}/activity-rows", w["admin"], kind=kind, period="month")
            assert listed["all_total"] == listed["total"] == len(listed["items"]) == count, (kind, gate_on)
        return measures

    await check(False)
    await check(True)
    texts = await _get(api, f"/api/v2/plan/people/{w['sdr_id']}/activity-rows", w["admin"], kind="linkedin", period="month")
    assert "Hello there" in {item["text"] for item in texts["items"]}


async def test_the_pay_gate_follows_the_new_counts_a_rep_just_over_the_line_falls_under_it(db_session, monkeypatch):
    """Dyuthith's shape, scaled down: 11 dials against a target of 10, two of them at an account where a deal is being worked. Old rule 11 (met), new rule 9 (under)."""
    from gtm.modules.plan import activity as plan_activity
    from gtm.modules.plan.sdr import gate, measure

    w = await _world(db_session)
    now = utc_now_naive()
    sdr = w["sdr_id"]
    before = await plan_activity.load(db_session, now - timedelta(days=3), now + timedelta(hours=1))
    calls_before = before.calls[sdr]
    account = await make_account(db_session, name="Open Gate Co", sdr_id=sdr)
    worked = await make_account(db_session, name="Worked Gate Co", sdr_id=sdr)
    await make_deal(db_session, worked, name="Worked", stage="demo_scheduled", assigned_to_id=w["ae_id"])
    open_person = await make_prospect(db_session, account, sdr_id=sdr, email=f"g1.{uuid.uuid4().hex[:6]}@gate.example")
    worked_person = await make_prospect(db_session, worked, sdr_id=sdr, email=f"g2.{uuid.uuid4().hex[:6]}@gate.example")
    target = calls_before + 9
    for person, n in ((open_person, 9), (worked_person, 2)):
        for i in range(n):
            await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=sdr, created_at=now - timedelta(minutes=10 + i), contact_id=person, call_outcome="attempted")
    await db_session.commit()
    window = (now - timedelta(days=3), now + timedelta(hours=1))
    assert plan_activity.PAY_GATE_USES_ACTIVITY_PASS is True  # the default
    new = await plan_activity.load(db_session, *window)
    assert new.calls[sdr] == target  # the two at the worked-deal account are out
    assert gate([measure("dials", "Call dials", new.calls[sdr], target)], 100, "each") is True
    assert gate([measure("dials", "Call dials", new.calls[sdr], target + 1)], 100, "each") is False
    # The documented off-switch brings the old numbers back (all eleven).
    monkeypatch.setattr(plan_activity, "PAY_GATE_USES_ACTIVITY_PASS", False)
    old = await plan_activity.load(db_session, *window)
    assert old.calls[sdr] == target + 2
    assert gate([measure("dials", "Call dials", old.calls[sdr], target + 1)], 100, "each") is True


async def test_mail_logged_on_a_deal_being_worked_is_deal_correspondence_even_when_the_person_has_no_company(api, db_session):
    """Deputy's shape: a contract thread ('Re: Comments on MSA') logged on a worked deal, from a person with no company on file or at a duplicate company with no deal."""
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})

    async def numbers():
        row = next(r for r in (await _get(api, "/api/v2/analytics/activity", w["admin"]))["sdrs"] if r["id"] == str(w["sdr_id"]))
        return row["emails"], row["email_replies"], row["responded"]

    before = await numbers()
    worked = await make_account(db_session, name="Deputy", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
    deal = await make_deal(db_session, worked, name="Deputy deal", stage="commercial_negotiation", assigned_to_id=w["ae_id"])
    duplicate = await make_account(db_session, name="Deputy Inc duplicate", sdr_id=w["sdr_id"])
    for i, company in enumerate((None, duplicate)):
        address = f"d{i}.{uuid.uuid4().hex[:6]}@deputy.example"
        person = await make_prospect(db_session, company, sdr_id=w["sdr_id"], email=address)
        await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=person, deal_id=deal, email_from=address, email_to=sam, email_subject="Re: Comments on MSA between Deputy and Beacon", email_message_id=f"msa-{i}-{uuid.uuid4().hex[:6]}", created_by_id=w["sdr_id"], created_at=now - RECENT)
        await add_activity(db_session, type="email", medium="email", source="instantly", external_source="instantly", email_from=sam, email_to=address, email_message_id=f"msa-out-{i}-{uuid.uuid4().hex[:6]}", metadata={"event_type": "email_sent"}, created_by_id=w["sdr_id"], contact_id=person, deal_id=deal, created_at=now - RECENT)
    await db_session.commit()
    assert await numbers() == before
    # The same mail with no deal on it, from people at a company with no deal being worked, is outreach and counts (the control).
    address = f"d9.{uuid.uuid4().hex[:6]}@deputy.example"
    loose = await make_prospect(db_session, duplicate, sdr_id=w["sdr_id"], email=address)
    await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=loose, email_from=address, email_to=sam, email_message_id=f"loose-{uuid.uuid4().hex[:6]}", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await db_session.commit()
    assert (await numbers())[1] == before[1] + 1


async def test_a_contract_thread_stays_deal_correspondence_after_the_deal_moves_to_nurture(api, db_session):
    """Deputy for real: the reply was written while the deal was at MSA review; the deal went to Nurture three days later. The old thread must not turn into outreach."""
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})

    async def replies():
        return next(r for r in (await _get(api, "/api/v2/analytics/activity", w["admin"], window_days=30))["sdrs"] if r["id"] == str(w["sdr_id"]))["email_replies"]

    before = await replies()
    account = await make_account(db_session, name="Deputy Nurture", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
    deal = await make_deal(db_session, account, name="Deputy nurture deal", stage="nurture", assigned_to_id=w["ae_id"])
    for stage, at in (("msa_review", now - timedelta(days=10)), ("nurture", now - timedelta(days=3))):
        await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage=None, to_stage=stage, changed_at=at)
    address = f"msa.{uuid.uuid4().hex[:6]}@deputynurture.example"
    person = await make_prospect(db_session, None, sdr_id=w["sdr_id"], email=address)

    async def reply(days_ago):
        await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=person, deal_id=deal, email_from=address, email_to=sam, email_subject="Re: Comments on MSA", email_message_id=f"m-{uuid.uuid4().hex[:8]}", created_by_id=w["sdr_id"], created_at=now - timedelta(days=days_ago))
        await db_session.commit()

    await reply(7)  # while the deal was at MSA review
    assert await replies() == before
    await reply(1)  # after it went to Nurture: nothing says it is deal correspondence any more
    assert await replies() == before + 1


async def test_in_a_deal_is_judged_as_of_the_touch_for_every_touch_with_or_without_a_deal(api, db_session):
    """Deputy, Corcentric, a deal that became worked after the touch, and a customer since a date, all through the one shared condition."""
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})

    async def sdr_row():
        body = await _get(api, "/api/v2/analytics/activity", w["admin"], window_days=60)
        return next(r for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))

    async def company(name, deals):
        """A company with deals given as (stage now, [(stage, days ago it moved there)])."""
        account = await make_account(db_session, name=name, sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
        ids = []
        for stage, history in deals:
            deal = await make_deal(db_session, account, name=f"{name} {stage}", stage=stage, assigned_to_id=w["ae_id"])
            for to_stage, days in history:
                await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage=None, to_stage=to_stage, changed_at=now - timedelta(days=days))
            ids.append(deal)
        return account, ids

    async def reply(account, days_ago, deal=None):
        address = f"r.{uuid.uuid4().hex[:8]}@asof.example"
        person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=address)
        await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=person, deal_id=deal, email_from=address, email_to=sam, email_message_id=f"a-{uuid.uuid4().hex[:8]}", created_by_id=w["sdr_id"], created_at=now - timedelta(days=days_ago))
        await db_session.commit()

    before = (await sdr_row())["email_replies"]
    # Deputy: at msa_review when the reply came, nurture today. Excluded, with the deal on the row or without it (the account was worked then).
    deputy, [deputy_deal] = await company("Deputy", [("nurture", [("msa_review", 20), ("nurture", 5)])])
    await reply(deputy, 10, deputy_deal)
    await reply(deputy, 10)
    assert (await sdr_row())["email_replies"] == before
    # After it went to nurture the same company is outreach again.
    await reply(deputy, 2)
    assert (await sdr_row())["email_replies"] == before + 1
    # Corcentric: no deal being worked at any time. Counted.
    corcentric, _ = await company("Corcentric", [("backlog", [("backlog", 30)]), ("reprospect", [("reprospect", 25)])])
    await reply(corcentric, 10)
    assert (await sdr_row())["email_replies"] == before + 2
    # A deal that reached a worked stage only AFTER the touch does not take the touch away (and no longer moves a past month's figure).
    later, _ = await company("Later", [("demo_scheduled", [("new_stage_18", 30), ("demo_scheduled", 3)])])
    await reply(later, 10)
    assert (await sdr_row())["email_replies"] == before + 3
    await reply(later, 1)  # but a reply while it is worked is out
    assert (await sdr_row())["email_replies"] == before + 3
    # A customer since a date: a reply before it won is outreach, one after is not.
    won, _ = await company("Won", [("closed_won", [("new_stage_18", 40), ("closed_won", 12)])])
    await reply(won, 20)
    assert (await sdr_row())["email_replies"] == before + 4
    await reply(won, 5)
    assert (await sdr_row())["email_replies"] == before + 4
    # A deal with no history at all is judged by its stage now.
    plain, _ = await company("Plain", [("commercial_negotiation", [])])
    await reply(plain, 10)
    assert (await sdr_row())["email_replies"] == before + 4


async def test_the_team_lists_work_with_the_shared_reach_pass_on(api, db_session, monkeypatch):
    """The team read keeps every rep's lines (keep=ANYONE). With the shared pass ON it must still answer (the pass is not a plain key, so it is built for its caller and kept by nobody) and must never sit in the cache (20 Nov)."""
    from gtm.modules.analytics import reach

    w = await _world(db_session)
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    reach._cache.clear()
    try:
        body = await _get(api, "/api/v2/analytics/activity", w["admin"])
        line = body["team"]
        listed = await _get(api, "/api/v2/analytics/activity/team-rows", w["admin"], kind="calls")
        assert listed["all_total"] == len(listed["items"]) == line["calls"] > 0
        mine = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls")  # a person's own kept pass is not the team's
        assert mine["all_total"] == len(mine["items"])
        again = await _get(api, "/api/v2/analytics/activity/team-rows", w["admin"], kind="calls")
        assert again["all_total"] == listed["all_total"]
        for key in reach._cache:
            hash(key)  # every key that is kept is hashable
            assert not any(isinstance(part, reach._Anyone) for part in key)  # the equals-everything marker never sits in a key
    finally:
        reach._cache.clear()


async def test_a_read_reply_tone_beats_the_persons_old_label_and_a_reps_own_tag_is_kept(api, db_session):
    """S-1.2: for replies after 1 Nov the stored person label (history_outcome) never overrides the read tone; a tone stored by a rep is the reply's tone."""
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Label Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    people = [await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"lb{i}.{uuid.uuid4().hex[:6]}@label.example") for i in range(3)]
    base = dict(type="linkedin", medium="linkedin", source="watchtower", created_at=now - RECENT)
    metas = [{"event": "reply_received", "reply_tone": "positive", "reply_tone_confidence": "high", "reply_tone_by": "model"},
             {"event": "reply_received", "reply_tone": "negative", "reply_tone_confidence": "high", "reply_tone_by": "rep"},
             {"event": "reply_received"}]
    for person, meta in zip(people, metas):
        await add_activity(db_session, **base, contact_id=person, content="words", metadata=meta)
    # Old 1 Nov labels say the opposite of every read.
    for person, label in zip(people, ("replied_negative", "replied_positive", "replied_positive")):
        await db_session.execute(text("UPDATE contacts SET history_outcome = :l WHERE id = :p"), {"l": label, "p": person})
    await db_session.commit()
    line = (await _get(api, "/api/v2/analytics/activity", w["admin"]))["team"]
    assert (line["linkedin_replies"], line["linkedin_positive"], line["linkedin_negative"]) == (3, 1, 1)  # the unread one is other, not its old positive label


async def test_the_linkedin_list_line_carries_the_latest_replys_tone_like_the_count(api, db_session):
    """Someone who wrote twice (first unread, then read positive) is counted positive and is in the positive list."""
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Twice Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"tw.{uuid.uuid4().hex[:6]}@twice.example")
    base = dict(type="linkedin", medium="linkedin", source="watchtower", contact_id=person, content="words")
    await add_activity(db_session, **base, created_at=now - timedelta(days=2), metadata={"event": "reply_received"})
    await add_activity(db_session, **base, created_at=now - timedelta(days=1), metadata={"event": "reply_received", "reply_tone": "positive", "reply_tone_confidence": "high", "reply_tone_by": "model"})
    await db_session.commit()
    line = (await _get(api, "/api/v2/analytics/activity", w["admin"]))["team"]
    assert (line["linkedin_replies"], line["linkedin_positive"]) == (1, 1)
    listed = await _get(api, "/api/v2/analytics/activity/team-rows", w["admin"], kind="linkedin_replies", tone="positive")
    assert listed["total"] == len(listed["items"]) == line["linkedin_positive"]


async def test_a_person_with_two_connected_calls_is_one_in_the_call_tone_count_and_one_line_in_its_list(api, db_session):
    """S-1.4/1.5: +ve Response counts people by their latest connected call, and its list has that many lines."""
    w = await _world(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Calls Co", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=f"cc.{uuid.uuid4().hex[:6]}@calls.example")
    for hours, disposition in ((30, "call_back_later_rescheduled"), (20, "demo_scheduled_booked")):
        await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=w["sdr_id"], created_at=now - timedelta(hours=hours), contact_id=person, call_outcome="connected", metadata={"call_disposition": disposition})
    await db_session.commit()
    row = next(r for r in (await _get(api, "/api/v2/analytics/activity", w["admin"]))["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert (row["call_positive"], row["call_negative"]) == (1, 0)
    listed = await _get(api, "/api/v2/analytics/activity/team-rows", w["admin"], kind="calls", connected=True, tone="positive")
    mine = [item for item in listed["items"] if item["account"] == "Calls Co"]
    assert len(mine) == 1 and mine[0]["outcome"] == "demo_scheduled_booked"


async def test_accounts_touched_counts_each_account_once_by_outbound_touches_only_and_opens_its_accounts(api, db_session):
    """S-1.1: two touches at one account are one; a reply is not an outbound touch; the team counts each account once; the click opens the same accounts."""
    w = await _world(db_session)
    now = utc_now_naive()
    one = await make_account(db_session, name="Touched One", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    two = await make_account(db_session, name="Touched Two", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    only_reply = await make_account(db_session, name="Only Replied", sdr_id=w["sdr_id"], sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    a1 = await make_prospect(db_session, one, sdr_id=w["sdr_id"], email=f"t1.{uuid.uuid4().hex[:6]}@one.example")
    a2 = await make_prospect(db_session, one, sdr_id=w["sdr_id"], email=f"t2.{uuid.uuid4().hex[:6]}@one.example")
    b = await make_prospect(db_session, two, sdr_id=w["sdr_id"], email=f"t.{uuid.uuid4().hex[:6]}@two.example")
    c = await make_prospect(db_session, only_reply, sdr_id=w["sdr_id"], email=f"t.{uuid.uuid4().hex[:6]}@reply.example")
    base = dict(created_by_id=w["sdr_id"], created_at=now - RECENT)
    await add_activity(db_session, type="call", medium="call", source="manual", contact_id=a1, call_outcome="attempted", **base)
    await add_activity(db_session, type="call", medium="call", source="manual", contact_id=a2, call_outcome="attempted", **base)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="manual", contact_id=b, content="Hi", metadata={"event": "linkedin_connect"}, **base)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", contact_id=c, content="Sounds good", metadata={"event": "reply_received"}, created_at=now - RECENT)
    await db_session.commit()
    body = await _get(api, "/api/v2/analytics/activity", w["admin"])
    row = next(r for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert row["accounts_touched"] >= 2 and body["team"]["accounts_touched"] >= row["accounts_touched"]
    mine = await _listed(api, "accounts", w["sdr"], "touched")
    assert len(mine) == row["accounts_touched"]
    names = {item["name"] for item in (await _get(api, PAGES["accounts"], w["sdr"], drill="touched", drill_days=7, limit=100))["items"]}
    assert {"Touched One", "Touched Two"} <= names and "Only Replied" not in names
    assert len(await _listed(api, "accounts", w["admin"], "team_touched")) == body["team"]["accounts_touched"]


async def _meeting_world(db_session):
    """An SDR (Sam) who emailed three companies; AE Ada owns them. Alpha: no deal, email 10 days before booking -> counts. Beta: an open deal existed at booking -> a deal meeting, not counted. Gamma: no outbound touch -> not counted."""
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    made = {}
    for name in ("Alpha", "Beta", "Gamma"):
        account = await make_account(db_session, name=f"{name} Meet", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"], sdr_assigned_at=now - OLD, prospected_at=now - OLD)
        address = f"m.{uuid.uuid4().hex[:6]}@{name.lower()}.example"
        person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"], email=address)
        made[name] = (account, person, address)
    booked = now - timedelta(days=3)
    for name in ("Alpha", "Beta"):
        account, person, address = made[name]
        await add_activity(db_session, type="email", medium="email", source="instantly", external_source="instantly", contact_id=person, email_from=sam, email_to=address, email_message_id=f"o-{uuid.uuid4().hex[:8]}", created_at=booked - timedelta(days=10), created_by_id=w["sdr_id"])
    await make_deal(db_session, made["Beta"][0], name="Beta open deal", stage="discovery_scheduled", assigned_to_id=w["ae_id"])
    await db_session.execute(text("UPDATE deals SET created_at = :c WHERE name = 'Beta open deal'"), {"c": booked - timedelta(days=20)})
    for name in ("Alpha", "Beta", "Gamma"):
        account, person, address = made[name]
        await insert_row(db_session, "meetings", title=f"{name} intro", company_id=account, owner_user_id=w["ae_id"], scheduled_at=now + timedelta(days=2), created_at=booked, updated_at=booked, attendees=[{"email": made[name][2]}], is_internal=False, status="scheduled", meeting_type="discovery", manually_linked=False, external_source="google_calendar")
    await db_session.commit()
    return w


async def test_meetings_booked_counts_only_first_meetings_from_outreach_credited_to_the_ae_and_the_sdr(api, db_session):
    """S-1.9: no deal at booking + an outbound step in the 60 days before; deal meetings and meetings with no outreach are not counted; AE and SDR rows agree; the list is the number."""
    w = await _meeting_world(db_session)
    body = await _get(api, "/api/v2/analytics/activity", w["admin"], window_days=7)
    ae = next(r for r in body["aes"] if r["id"] == str(w["ae_id"]))
    sdr = next(r for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))
    for row in (ae, sdr):
        out = row["outreach"]
        assert (out["booked"], out["booked_future"], out["booked_in_period"], out["in_period"]) == (1, 1, 0, 0), row["name"]
    listed = await _get(api, "/api/v2/analytics/mine/outreach-meetings", w["admin"], kind="booked", user_id=str(w["ae_id"]), window_days=7)
    assert listed["total"] == len(listed["meetings"]) == 1 and listed["meetings"][0]["account"] == "Alpha Meet"
    assert "Email" in listed["meetings"][0]["touch"] and listed["meetings"][0]["status"] == "scheduled"
    # The AE and the SDR both hold this one meeting: the team line counts it once and its list holds it once.
    team = await _get(api, "/api/v2/analytics/mine/outreach-meetings", w["admin"], kind="booked", team="true", window_days=7)
    assert body["team"]["meetings"] == team["total"] == len(team["meetings"]) == 1
    assert ae["outreach"]["booked"] + sdr["outreach"]["booked"] == 2
    own_only = await api.get("/api/v2/analytics/mine/outreach-meetings", params={"kind": "booked", "team": "true", "window_days": 7}, headers=bearer(w["sdr"]))
    assert own_only.status_code == 403


async def test_the_meeting_lists_of_others_are_not_open_to_an_own_only_role(api, db_session):
    w = await _meeting_world(db_session)
    other = await api.get("/api/v2/analytics/mine/outreach-meetings", params={"kind": "booked", "user_id": str(w["ae_id"]), "window_days": 7}, headers=bearer(w["sdr"]))
    assert other.status_code == 403
    own = await api.get("/api/v2/analytics/mine/outreach-meetings", params={"kind": "booked", "window_days": 7}, headers=bearer(w["sdr"]))
    assert own.status_code == 200 and own.json()["total"] == 1


async def test_a_deal_made_after_the_booking_or_closed_before_it_does_not_make_it_a_deal_meeting(api, db_session):
    """OneTrust edge: a deal created on or after the booking (by the meeting itself) does not disqualify it; one that had already ended does not either."""
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    booked = now - timedelta(days=3)
    for name, deal_created, ended in (("Later", booked + timedelta(hours=1), None), ("Closed", booked - timedelta(days=30), booked - timedelta(days=10))):
        account = await make_account(db_session, name=f"{name} Edge", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"], sdr_assigned_at=now - OLD, prospected_at=now - OLD)
        address = f"e.{uuid.uuid4().hex[:6]}@{name.lower()}.example"
        person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"], email=address)
        await add_activity(db_session, type="email", medium="email", source="instantly", external_source="instantly", contact_id=person, email_from=sam, email_to=address, email_message_id=f"x-{uuid.uuid4().hex[:8]}", created_at=booked - timedelta(days=5), created_by_id=w["sdr_id"])
        await make_deal(db_session, account, name=f"{name} deal", stage="discovery_scheduled" if ended is None else "closed_lost", assigned_to_id=w["ae_id"])
        await db_session.execute(text("UPDATE deals SET created_at = :c WHERE name = :n"), {"c": deal_created, "n": f"{name} deal"})
        deal_id = await db_session.scalar(text("SELECT id FROM deals WHERE name = :n"), {"n": f"{name} deal"})
        await insert_row(db_session, "deal_stage_history", deal_id=deal_id, from_stage=None, to_stage="discovery_scheduled", changed_at=deal_created)  # as in production, a deal has its history
        if ended is not None:
            await insert_row(db_session, "deal_stage_history", deal_id=deal_id, from_stage="discovery_scheduled", to_stage="closed_lost", changed_at=ended)
        await insert_row(db_session, "meetings", title=f"{name} intro", company_id=account, owner_user_id=w["ae_id"], scheduled_at=now + timedelta(days=2), created_at=booked, updated_at=booked, attendees=[{"email": address}], is_internal=False, status="scheduled", meeting_type="discovery", manually_linked=False, external_source="google_calendar")
    await db_session.commit()
    listed = await _get(api, "/api/v2/analytics/mine/outreach-meetings", w["admin"], kind="booked", user_id=str(w["ae_id"]), window_days=7)
    assert {m["account"] for m in listed["meetings"]} >= {"Later Edge", "Closed Edge"}


async def test_a_meeting_made_long_before_it_was_held_needs_no_second_pass_over_everyones_work(api, db_session, monkeypatch):
    """Build, 21 Nov: the outbound trail is read for the meeting's own account only (no reach pass), however long ago it was booked."""
    from gtm.modules.analytics import reach as reach_module

    real = reach_module.load
    seen = []

    async def spy(session, start, end, *args, **kwargs):
        seen.append((end - start).days)
        return await real(session, start, end, *args, **kwargs)

    monkeypatch.setattr(reach_module, "load", spy)
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    account = await make_account(db_session, name="Old Booking", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"], sdr_assigned_at=now - OLD, prospected_at=now - OLD)
    address = f"o.{uuid.uuid4().hex[:6]}@oldbooking.example"
    person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"], email=address)
    booked = now - timedelta(days=240)
    await add_activity(db_session, type="email", medium="email", source="instantly", external_source="instantly", contact_id=person, email_from=sam, email_to=address, email_message_id=f"l-{uuid.uuid4().hex[:8]}", created_at=booked - timedelta(days=9), created_by_id=w["sdr_id"])
    await insert_row(db_session, "meetings", title="Long ago", company_id=account, owner_user_id=w["ae_id"], scheduled_at=now - timedelta(days=2), created_at=booked, updated_at=booked, attendees=[{"email": address}], is_internal=False, status="completed", meeting_type="discovery", manually_linked=False, external_source="google_calendar")
    await db_session.commit()
    seen.clear()
    listed = await _get(api, "/api/v2/analytics/mine/outreach-meetings", w["admin"], kind="in_period_earlier", user_id=str(w["ae_id"]), window_days=7)
    assert [m["account"] for m in listed["meetings"]] == ["Old Booking"]
    assert max(seen, default=0) <= 8  # only the window's own pass (a 7-day period), never one stretched back to the booking


async def test_a_reply_a_deal_opened_just_after_leaves_the_response_tiles_only(api, db_session):
    """Basware: reply 13:36, deal made 13:38. The reply is not a response; the emails sent to that account still count (display-only, pay gate untouched)."""
    from gtm.modules.analytics.reply_grace import REPLY_GRACE

    assert timedelta(minutes=2) < REPLY_GRACE < timedelta(days=1)
    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})

    async def row_for(name, deal_after_minutes):
        account = await make_account(db_session, name=name, sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
        replied_at = now - timedelta(days=2)
        deal = await make_deal(db_session, account, name=f"{name} deal", stage="demo_scheduled", assigned_to_id=w["ae_id"])
        await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage=None, to_stage="demo_scheduled", changed_at=replied_at + timedelta(minutes=deal_after_minutes))
        address = f"b.{uuid.uuid4().hex[:8]}@{name.lower()}.example"
        person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=address)
        await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=person, email_from=address, email_to=sam, email_message_id=f"g-{uuid.uuid4().hex[:8]}", created_by_id=w["sdr_id"], created_at=replied_at)
        await add_activity(db_session, type="email", medium="email", source="instantly", external_source="instantly", contact_id=person, email_from=sam, email_to=address, email_message_id=f"s-{uuid.uuid4().hex[:8]}", created_by_id=w["sdr_id"], created_at=replied_at - timedelta(days=1))
        await db_session.commit()
        body = await _get(api, "/api/v2/analytics/activity", w["admin"], window_days=30)
        return next(r for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))

    start = await row_for("Warm", 60 * 24 * 3)  # a deal three days later: the reply counts
    basware = await row_for("Basware", 2)  # two minutes later: not a response
    assert basware["email_replies"] == start["email_replies"]
    assert basware["emails"] == start["emails"] + 1  # but the email sent to Basware still counts as a sent email
