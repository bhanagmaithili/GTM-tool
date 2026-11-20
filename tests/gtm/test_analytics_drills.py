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
    deal = await make_deal(db, first, name="First Co deal", stage="demo_done", assigned_to_id=ae, sdr_id=sdr)
    later = await make_deal(db, second, name="Second Co deal", stage="qualified_lead", assigned_to_id=ae, sdr_id=sdr)
    for moved, stage in ((deal, "demo_scheduled"), (deal, "demo_done"), (later, "demo_scheduled"), (later, "qualified_lead")):
        await insert_row(db, "deal_stage_history", deal_id=moved, from_stage=None, to_stage=stage, changed_at=now - (OLD if moved == later and stage == "demo_scheduled" else RECENT))
    await db.commit()
    return {"admin": token_for(admin, role="admin"), "sdr": token_for(sdr, role="sdr"), "ae": token_for(ae, role="ae"), "sdr_id": sdr, "ae_id": ae}


async def _outreach(db, w):
    """An email sent to, and one from, people at an account with no deal being worked: outreach, so they count."""
    now = utc_now_naive()
    account = await make_account(db, name="Mail Co", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
    tag = uuid.uuid4().hex[:6]
    sam = await db.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    sent_to = await make_prospect(db, account, sdr_id=w["sdr_id"], email=f"m1.{tag}@mailco.example")
    replied = await make_prospect(db, account, sdr_id=w["sdr_id"], email=f"m2.{tag}@mailco.example")
    await add_activity(db, type="email", medium="email", source="instantly", external_source="instantly", email_from=sam, email_to=f"m1.{tag}@mailco.example", email_message_id=f"out-{tag}", metadata={"event_type": "email_sent"}, created_by_id=w["sdr_id"], contact_id=sent_to, created_at=now - RECENT)
    await add_activity(db, type="email", medium="email", source="personal_email_sync", contact_id=replied, email_from=f"m2.{tag}@mailco.example", email_to=sam, email_message_id=f"in-{tag}", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await db.commit()
    return replied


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
    # The send and the reply in this world are with people at accounts whose deal is being worked: deal correspondence, in no number (20 Nov).
    assert seen[("sdr", "reached")] == 2 and seen[("sdr", "responded")] == 1 and seen[("sdr", "assigned")] == 1 and seen[("sdr", "prospected")] == 1
    assert seen[("sdr", "meeting")] == 1 and seen[("sdr", "demo_done")] == 1 and seen[("ae", "new_meetings")] == 1
    assert seen[("sdr", "people_reached")] == 3 and seen[("sdr", "people_responded")] == 1  # the deleted account's person is not listed or counted


async def test_the_calls_and_emails_tiles_are_the_length_of_their_lists(api, db_session):
    w = await _world(db_session)
    await _outreach(db_session, w)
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
    await _outreach(db_session, w)
    await db_session.execute(text("UPDATE contacts SET history_outcome = 'replied_positive' WHERE email LIKE 'p0.%'"))
    await db_session.execute(text("UPDATE contacts SET history_outcome = 'opted_out' WHERE email LIKE 'm2.%'"))
    await db_session.commit()
    body = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    activity = body["activity"]
    assert activity["connected"] == 2 and (activity["positive"], activity["negative"]) == (1, 1)
    connected = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind="calls", connected=True)
    assert connected["all_total"] == connected["total"] == len(connected["items"]) == activity["connected"]
    assert {item["outcome"] for item in connected["items"]} == {"connected"}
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


async def test_mail_with_people_at_an_account_with_a_deal_being_worked_counts_as_neither_sent_nor_a_reply(api, db_session):
    w = await _world(db_session)
    first = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    # The world's send (to p0 at First Co, deal at Demo done) and reply (from q at Second Co, deal Qualified) are deal correspondence.
    assert first["activity"]["emails"] == 0
    await _outreach(db_session, w)
    after = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    assert after["activity"]["emails"] == 1
    row = next(r for r in (await _get(api, "/api/v2/analytics/activity", w["admin"]))["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert (row["emails"], row["email_replies"]) == (1, 1)
    for kind, count in (("emails", 1), ("email_replies", 1)):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind=kind)
        assert listed["total"] == len(listed["items"]) == count, kind
    # The Marketing Lead stage is a lead waiting for a rep, not a deal being worked: mail there still counts.
    await db_session.execute(text("UPDATE deals SET stage = 'reprospect' WHERE name IN ('First Co deal', 'Second Co deal')"))
    await db_session.commit()
    assert (await _get(api, "/api/v2/analytics/mine", w["sdr"]))["activity"]["emails"] == 2
    await db_session.execute(text("UPDATE deals SET stage = 'new_stage_18' WHERE name = 'First Co deal'"))
    await db_session.commit()
    assert (await _get(api, "/api/v2/analytics/mine", w["sdr"]))["activity"]["emails"] == 2
