"""Engagement on every screen: the board's brief, counts and filters, My day and Deals at risk, the deal, account and
prospect pictures, the thresholds, and the board's cache."""
from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.engagement import store
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for


async def _get(api, token: str, path: str, **params) -> dict:
    response = await api.get(path, params=params, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


async def _pipeline(db_session):
    """Six deals, one per way a deal can be going, each with its own buyer."""
    now = utc_now_naive()
    rep = await make_user(db_session, name="Rae Rep", email="rae@beacon.li")
    account = await make_account(db_session, name="Engage Co")
    step = {"assigned_to_id": rep, "next_step": "Follow up", "next_step_due_at": now + timedelta(days=3)}
    ids = {name: await make_deal(db_session, account, name=name, **step) for name in ("Waiting", "Engaged", "Chasing", "Booked", "Untouched")}
    ids["Won"] = await make_deal(db_session, account, name="Won", stage="closed_won", **step)
    buyers = {}
    for name, deal_id in ids.items():
        first, last = ("Ana", "Ruiz") if name == "Waiting" else (name, "Buyer")
        buyers[name] = await make_prospect(db_session, account, first_name=first, last_name=last, email=f"{first.lower()}@engage.example")
        await link_stakeholder(db_session, deal_id, buyers[name])
    ago = lambda days: now - timedelta(days=days)  # noqa: E731

    async def email(name: str, days: float, sender: str, **values):
        await add_activity(db_session, deal_id=ids[name], contact_id=buyers[name], type="email", source="gmail", created_by_id=rep,
                           email_from=sender, created_at=ago(days), **values)  # fmt: skip

    # They answered our email two days ago and nobody has since.
    await email("Waiting", 5, "rae@beacon.li", email_to="ana@engage.example", email_subject="Pricing")
    await email("Waiting", 2, "ana@engage.example", email_to="rae@beacon.li", email_subject="Re: pricing")
    # They wrote, we answered; a teammate thread and a newsletter today change nothing.
    await email("Engaged", 3, "engaged@engage.example", email_subject="Questions")
    await email("Engaged", 1, "rae@beacon.li", email_to="engaged@engage.example", email_subject="Answers")
    await email("Engaged", 0.1, "rae@beacon.li", email_to="ae@beacon.li", email_subject="Internal")
    await email("Engaged", 0.1, "news@email.vendor.example", email_subject="Newsletter")
    # Two calls nobody picked up, and a note: still chasing.
    for days in (9, 2):
        await add_activity(db_session, deal_id=ids["Chasing"], type="call", source="aircall", call_outcome="no_answer", created_by_id=rep, created_at=ago(days))
    await add_activity(db_session, deal_id=ids["Chasing"], type="note", content="Left a note", created_by_id=rep, created_at=ago(0.5))
    await insert_row(db_session, "meetings", title="Kickoff", deal_id=ids["Booked"], company_id=account, scheduled_at=now + timedelta(days=3), manually_linked=False)
    await email("Won", 1, "won@engage.example", email_subject="Invoice")
    return rep, account, buyers["Waiting"], ids


async def test_cards_carry_the_engagement_and_the_summary_counts_open_deals_by_state(api, db_session):
    rep, _, _, ids = await _pipeline(db_session)
    token = token_for(rep)

    board = await _get(api, token, "/api/v2/deals")

    cards = {card["name"]: card["engagement"] for card in board["items"]}
    assert {name: card["state"] for name, card in cards.items()} == {
        "Waiting": "waiting_on_us", "Engaged": "engaged", "Chasing": "chasing", "Booked": "engaged", "Untouched": "not_started", "Won": "waiting_on_us",
    }  # fmt: skip
    waiting = cards["Waiting"]
    assert waiting["reason"] == "They reached out 2 days ago; nobody on our side has since" and waiting["since_reply"] == 0
    assert (waiting["last_client"]["label"], waiting["last_client"]["who"], waiting["last_client"]["detail"]) == ("Email from them", "Ana Ruiz", "Re: pricing")
    assert (waiting["last_rep"]["label"], waiting["last_rep"]["who"]) == ("Email sent", "Rae Rep")
    assert waiting["last_touch_at"] == waiting["last_client"]["at"]
    assert cards["Engaged"]["last_rep"]["detail"] == "Answers"  # not the teammate thread or the newsletter after it
    assert cards["Chasing"]["reason"] == "No response yet · 2 touches from us" and cards["Chasing"]["last_client"] is None
    assert cards["Chasing"]["last_rep"]["label"] == "Call"  # the note after it isn't a touch
    assert cards["Booked"]["next_meeting"]["title"] == "Kickoff" and cards["Booked"]["reason"] == "A meeting is booked"
    counts = {row["state"]: row["count"] for row in board["summary"]["engagement"]}
    assert counts == {"engaged": 2, "waiting_on_us": 1, "cooling": 0, "chasing": 1, "gone_quiet": 0, "not_started": 1}  # not Won: it's closed


async def test_the_board_filters_by_state_and_a_waiting_client_needs_attention(api, db_session):
    rep, _, _, _ = await _pipeline(db_session)
    token = token_for(rep)

    async def names(**params) -> set[str]:
        return {card["name"] for card in (await _get(api, token, "/api/v2/deals", **params))["items"]}

    assert await names(engagement="waiting_on_us") == {"Waiting"}  # not Won: a closed deal is in no state
    assert await names(engagement=["engaged", "chasing"]) == {"Engaged", "Booked", "Chasing"}
    assert await names(needs_attention="true") == {"Waiting"}
    assert await names(activity="7d") == set() and await names(activity="none") == {"Booked", "Untouched"}
    # Activity also offers the cards' tags, and any one chosen matches (a tag or a window).
    assert await names(activity="engaged") == {"Engaged", "Booked"}
    assert await names(activity=["chasing", "none"]) == {"Chasing", "Booked", "Untouched"}
    bad = await api.get("/api/v2/deals", params={"engagement": "lukewarm"}, headers=bearer(token))
    assert bad.status_code == 422


async def test_my_day_puts_a_waiting_client_first_and_deals_at_risk_flag_it(api, db_session):
    rep, _, _, ids = await _pipeline(db_session)

    deals = (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token_for(rep, "ae")))).json()["deals"]
    assert deals[0]["name"] == "Waiting" and deals[0]["reasons"] == ["waiting_on_us"]

    admin = await make_user(db_session, role="admin")
    risks = await _get(api, token_for(admin, "admin"), "/api/v2/analytics/risks")
    flagged = {deal["name"]: {r["code"] for r in deal["reasons"]} for deal in risks["deals"]}
    assert "unanswered" in flagged["Waiting"] and "unanswered" not in flagged.get("Engaged", set())
    counts = {count["code"]: count["deals"] for count in risks["counts"]}
    assert counts["unanswered"] == 1


async def test_the_deal_picture_shows_the_trend_the_people_and_the_latest_touches(api, db_session):
    rep, _, ana, ids = await _pipeline(db_session)
    token = token_for(rep)

    body = await _get(api, token, f"/api/v2/deals/{ids['Waiting']}/engagement")

    assert (body["state"], body["rep_90d"], body["client_90d"], body["response_rate_90d"]) == ("waiting_on_us", 1, 1, 1.0)
    assert len(body["weeks"]) == 12 and sum(week["client"] for week in body["weeks"]) == 1
    assert body["channels"] == [{"channel": "email", "rep": 1, "client": 1}]
    assert [(t["side"], t["detail"]) for t in body["recent"]] == [("client", "Re: pricing"), ("rep", "Pricing")]
    assert [(p["id"], p["name"], p["rep_touches"], p["responses"]) for p in body["people"]] == [(str(ana), "Ana Ruiz", 1, 1)]
    assert body["topic"] == "Pricing" and body["thresholds"]["engaged_days"] == 14
    missing = await api.get(f"/api/v2/deals/{uuid.uuid4()}/engagement", headers=bearer(token))
    assert missing.status_code == 404


async def test_a_prospect_picture_includes_the_meetings_they_attended(api, db_session):
    rep = await make_user(db_session, name="Rae Rep")
    account = await make_account(db_session, name="Meet Co")
    bo = await make_prospect(db_session, account, first_name="Bo", last_name="Chen", email="Bo.Chen@meet.example")
    now = utc_now_naive()
    await add_activity(db_session, contact_id=bo, type="linkedin", created_by_id=rep, created_at=now - timedelta(days=20))
    # On the invite by email only (the calendar didn't match them), and by the calendar's match.
    await insert_row(db_session, "meetings", title="Discovery", scheduled_at=now - timedelta(days=6), status="completed", manually_linked=False,
                     attendees=[{"email": "bo.chen@meet.example"}], owner_user_id=rep)  # fmt: skip
    await insert_row(db_session, "meetings", title="Demo", scheduled_at=now + timedelta(days=2), manually_linked=False,
                     attendees=[{"email": "x@meet.example", "contact_id": str(bo)}])  # fmt: skip

    body = await _get(api, token_for(rep), f"/api/v2/prospects/{bo}/engagement")

    assert body["state"] == "engaged" and body["next_meeting"]["title"] == "Demo" and body["meetings_90d"] == 1
    assert body["last_client"]["label"] == "Meeting held" and body["last_client"]["detail"] == "Discovery"
    assert body["last_rep"]["who"] == "Rae Rep" and body["people_engaged_90d"] == 1
    assert (await api.get(f"/api/v2/prospects/{uuid.uuid4()}/engagement", headers=bearer(token_for(rep)))).status_code == 404


async def test_admins_set_the_thresholds_and_every_screen_reads_them(api, db_session):
    rep, _, _, ids = await _pipeline(db_session)
    admin = await make_user(db_session, role="admin")
    rep_token, admin_token = token_for(rep), token_for(admin, "admin")
    defaults = await _get(api, rep_token, "/api/v2/settings/engagement")
    assert defaults == {"engaged_days": 14, "cooling_days": 45, "rep_days": 14, "reply_hours": 24}

    forbidden = await api.put("/api/v2/settings/engagement", json={**defaults, "reply_hours": 72}, headers=bearer(rep_token))
    assert forbidden.status_code == 403
    backwards = await api.put("/api/v2/settings/engagement", json={**defaults, "cooling_days": 10}, headers=bearer(admin_token))
    assert backwards.status_code == 422
    saved = await api.put("/api/v2/settings/engagement", json={**defaults, "reply_hours": 72}, headers=bearer(admin_token))
    assert saved.status_code == 200 and saved.json()["reply_hours"] == 72

    # Two days without an answer is inside the 72 hours we now allow.
    cards = {card["name"]: card["engagement"]["state"] for card in (await _get(api, rep_token, "/api/v2/deals"))["items"]}
    assert cards["Waiting"] == "engaged"
    detail = await _get(api, rep_token, f"/api/v2/deals/{ids['Waiting']}/engagement")
    assert detail["thresholds"]["reply_hours"] == 72
    # The pipeline's own save keeps them.
    pipeline = await _get(api, admin_token, "/api/v2/settings/pipeline")
    body = {"stages": [{key: stage[key] for key in ("id", "label", "group", "color", "funnel", "stall_days", "probability", "rules")} for stage in pipeline["stages"]]}
    assert (await api.put("/api/v2/settings/pipeline", json=body, headers=bearer(admin_token))).status_code == 200
    assert (await _get(api, rep_token, "/api/v2/settings/engagement"))["reply_hours"] == 72


async def test_the_account_picture_reads_both_sides_per_person_and_who_knows_them(api, db_session):
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    ae = await make_user(db_session, role="ae", name="Ari AE")
    account = await make_account(db_session, name="Committee Co")
    cfo = await make_prospect(db_session, account, first_name="Cara", last_name="Fin", title="Chief Financial Officer", persona="economic_buyer")
    champion = await make_prospect(db_session, account, first_name="Chad", last_name="Ops", title="Director of Services", persona="champion")
    await make_prospect(db_session, account, first_name="Una", last_name="Known", title="Analyst")
    deal = await make_deal(db_session, account)
    now = utc_now_naive()
    # The SDR called the champion weeks ago (nobody picked up); the AE emailed the CFO, who answered, and met the champion.
    for days in (60, 50, 40):
        await add_activity(db_session, type="call", call_outcome="no_answer", contact_id=champion, created_by_id=sdr, created_at=now - timedelta(days=days))
    await add_activity(db_session, type="email", contact_id=cfo, created_by_id=ae, email_from="ari@beacon.li", email_to="cara@committee.example",
                       created_at=now - timedelta(days=4))  # fmt: skip
    await add_activity(db_session, type="email", contact_id=cfo, created_by_id=ae, email_from="cara@committee.example", email_subject="Re: budget",
                       created_at=now - timedelta(days=3))  # fmt: skip
    await insert_row(db_session, "meetings", title="Demo", company_id=account, deal_id=deal, scheduled_at=now - timedelta(days=9), status="completed",
                     manually_linked=False, owner_user_id=ae, attendees=[{"email": "chad@committee.example", "contact_id": str(champion)}])  # fmt: skip
    await insert_row(db_session, "meetings", title="Pricing review", company_id=account, scheduled_at=now + timedelta(days=1), manually_linked=False)
    await insert_row(db_session, "meetings", title="No-show", company_id=account, scheduled_at=now - timedelta(days=5), status="no_show", manually_linked=False)
    # Not touches: a stage change, and activity on another account.
    await add_activity(db_session, type="stage_change", deal_id=deal, created_by_id=sdr, created_at=now - timedelta(hours=1))
    other = await make_prospect(db_session, await make_account(db_session, name="Elsewhere"))
    await add_activity(db_session, type="call", contact_id=other, created_by_id=sdr, created_at=now)

    body = await _get(api, token_for(sdr, "sdr"), f"/api/v2/accounts/{account}/engagement")

    roles = {role["persona"]: role for role in body["committee"]}
    cara, chad = roles["economic_buyer"]["people"][0], roles["champion"]["people"][0]
    assert (cara["name"], cara["seniority"], cara["rep_touches"], cara["responses"]) == ("Cara Fin", "exec", 1, 1)
    assert (chad["rep_touches"], chad["responses"]) == (4, 1)  # three unanswered calls, and the meeting they attended
    assert [person["name"] for person in roles["unknown"]["people"]] == ["Una Known"]
    assert body["missing_roles"] == [] and (body["prospects"], body["untouched"]) == (3, 1)
    assert [r["person"]["name"] for r in body["relationships"]] == ["Ari AE", "Sam SDR"]
    engagement = body["engagement"]
    # Cara's reply is unanswered: a booked meeting doesn't answer it.
    assert engagement["state"] == "waiting_on_us" and engagement["next_meeting"]["title"] == "Pricing review"
    assert (engagement["meetings_90d"], engagement["people_engaged_90d"], engagement["topic"]) == (1, 2, "Pricing")
    assert [p["name"] for p in engagement["people"]] == ["Cara Fin", "Chad Ops"]


async def test_an_untouched_account_and_a_missing_one(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Quiet Co")

    body = await _get(api, token, f"/api/v2/accounts/{account}/engagement")

    assert body["engagement"]["state"] == "not_started" and body["relationships"] == [] and body["prospects"] == 0
    assert set(body["missing_roles"]) == {"economic_buyer", "champion"}
    assert (await api.get(f"/api/v2/accounts/{uuid.uuid4()}/engagement", headers=bearer(token))).status_code == 404


async def test_the_board_reads_a_deal_again_only_when_its_touches_change_or_a_booked_meeting_passes(db_session, monkeypatch):
    now = utc_now_naive()
    account = await make_account(db_session, name="Acme", domain="acme.example")
    first, second = await make_deal(db_session, account, name="Acme – first"), await make_deal(db_session, account, name="Acme – second")
    buyer = await make_prospect(db_session, account, email="ana@acme.example")
    await add_activity(db_session, deal_id=first, type="email", email_from="ana@acme.example", email_subject="Re: pricing", created_at=now - timedelta(days=2))
    touch = await add_activity(db_session, contact_id=buyer, type="call", call_outcome="no_answer", created_at=now - timedelta(days=1))
    await link_stakeholder(db_session, second, buyer)  # the buyer's touches reach the second deal through them
    await db_session.commit()

    reads: list[list] = []
    full_read = store._deal_scopes

    async def counted(session, deal_ids, at):
        reads.append(sorted(deal_ids))
        return await full_read(session, deal_ids, at)

    monkeypatch.setattr(store, "_deal_scopes", counted)
    deals = [first, second]

    def kinds(found: dict) -> dict:
        return {deal: sorted((e.side, e.kind) for e in found[deal].events) for deal in deals}

    kept = kinds(await store.deals(db_session, deals, now))
    assert reads == [sorted(deals)] and kinds(await store.deals(db_session, deals, now)) == kept and len(reads) == 1

    await add_activity(db_session, deal_id=first, type="email", email_from="rep@beacon.li", email_to="ana@acme.example", created_at=now)
    await db_session.commit()
    assert ("rep", "email_sent") in kinds(await store.deals(db_session, deals, now))[first] and reads[-1] == [first]

    # An edit to a touch the second deal sees through its stakeholder: only it is read again.
    await db_session.execute(text("UPDATE activities SET call_outcome = 'connected' WHERE id = :id"), {"id": touch})
    await db_session.commit()
    assert ("client", "conversation") in kinds(await store.deals(db_session, deals, now))[second] and reads[-1] == [second]

    # The stakeholder leaves: their touches stop counting there.
    await db_session.execute(text("DELETE FROM deal_contacts WHERE deal_id = :deal"), {"deal": second})
    await db_session.commit()
    assert kinds(await store.deals(db_session, deals, now))[second] == [] and reads[-1] == [second]

    # A meeting booked an hour from now is held once that hour has passed, with no row changing.
    await insert_row(db_session, "meetings", title="Call", deal_id=second, scheduled_at=now + timedelta(hours=1), manually_linked=False)
    await db_session.commit()
    assert [m.title for m in (await store.deals(db_session, deals, now))[second].upcoming] == ["Call"]
    later = now + timedelta(hours=2)
    assert ("client", "meeting") in kinds(await store.deals(db_session, deals, later))[second] and reads[-1] == [second]


async def test_a_deal_sees_a_meeting_with_its_stakeholder_that_the_calendar_left_unlinked(db_session):
    now = utc_now_naive()
    account = await make_account(db_session, name="Two Deals Co", domain="twodeals.example")
    platform, services = await make_deal(db_session, account, name="Platform"), await make_deal(db_session, account, name="Services")
    buyer = await make_prospect(db_session, account, email="lee@twodeals.example")
    await link_stakeholder(db_session, platform, buyer)
    # The account has two open deals, so the calendar linked the demo to neither.
    await insert_row(db_session, "meetings", title="Demo", company_id=account, scheduled_at=now + timedelta(days=5), manually_linked=False,
                     attendees=[{"email": "LEE@twodeals.example"}])  # fmt: skip
    await db_session.commit()

    found = await store.deals(db_session, [platform, services], now)

    assert [m.title for m in found[platform].upcoming] == ["Demo"] and found[services].upcoming == []
    prints = {row.deal_id: (int(row.n), int(row.v)) for row in await db_session.execute(store._FINGERPRINTS, {"ids": [platform, services], "types": list(store.TOUCH_TYPES)})}
    # What's kept is the fingerprint of the rows read, and it matches the database's own count.
    assert store._DEALS[platform][0] == prints[platform] and store._DEALS[services][0] == prints.get(services, (0, 0))


async def test_a_deal_counts_its_accounts_people_not_a_teammate_or_another_accounts_contact(api, db_session):
    now = utc_now_naive()
    ago = lambda days: now - timedelta(days=days)  # noqa: E731
    rep = await make_user(db_session, name="Rae Rep", email="rae@beacon.li")
    hub = await make_account(db_session, name="Hub Co", domain="hub.example")
    await db_session.execute(text("UPDATE companies SET additional_domains = CAST(:d AS jsonb) WHERE id = :id"), {"d": json.dumps(["hubgroup.example"]), "id": hub})
    other = await make_account(db_session, name="Other Co", domain="other.example")
    deal, sibling = await make_deal(db_session, hub, name="Hub - Beacon"), await make_deal(db_session, other, name="Other - Beacon")
    buyer = await make_prospect(db_session, hub, first_name="Ana", last_name="Buyer", email="ana@hub.example")
    teammate = await make_prospect(db_session, None, first_name="Tom", last_name="Mate", email="tom@beacon.li")  # added for collaboration
    outsider = await make_prospect(db_session, other, first_name="Tess", last_name="Other", email="tess@other.example")  # her meeting was filed here
    for person in (buyer, teammate, outsider):
        await link_stakeholder(db_session, deal, person)
    await link_stakeholder(db_session, sibling, outsider)

    async def email(deal_id, contact_id, sender: str, recipient: str, days: float):
        await add_activity(db_session, deal_id=deal_id, contact_id=contact_id, type="email", source="gmail", email_from=sender, email_to=recipient, created_at=ago(days))

    await email(deal, buyer, "ana@hub.example", "rae@beacon.li", 3)  # theirs
    await email(deal, buyer, "rae@beacon.li", "ana@hub.example", 4)  # ours
    await email(deal, None, "rae@beacon.li", "kim@hub.example", 5)  # no contact on it: nothing says it isn't theirs
    await email(deal, teammate, "reminder@tool.example", "tom@beacon.li", 1)  # a tool's notice to a teammate is no reply from the client
    await email(deal, outsider, "tess@other.example", "rae@beacon.li", 2)  # filed here with her
    await email(sibling, outsider, "tess@other.example", "rae@beacon.li", 2)  # filed on her own deal, reaching this one through her
    both = [{"email": "tess@other.example", "contact_id": str(outsider)}, {"email": "tom@beacon.li", "contact_id": str(teammate)}]
    meetings = {
        "Hub demo": [{"email": "ANA@hub.example"}, {"email": "rae@beacon.li"}],  # a stakeholder, by email
        "Hub intro": [{"email": "new@hubgroup.example"}],  # someone new on the account's other domain
        "Other Co session": both,  # the calendar followed a teammate and her to this deal
        "Linked by hand": both,  # but a person said so
    }
    for days, (title, attendees) in enumerate(meetings.items(), start=10):
        await insert_row(db_session, "meetings", title=title, deal_id=deal, company_id=hub, scheduled_at=ago(days), attendees=attendees,
                         manually_linked=title == "Linked by hand", external_source="tldv", external_source_id=f"tl-{days}")  # fmt: skip
    # tl;dv's own record of the call that isn't the account's goes with it, though nothing on the record says whose it was.
    await add_activity(db_session, deal_id=deal, type="meeting", source="tldv", metadata={"meeting_id": "tl-12"}, created_at=ago(30))
    await db_session.commit()

    found = await store.deal(db_session, deal, now)

    tally = Counter((e.side, e.kind) for e in found.events)
    assert tally == {("client", "reply"): 1, ("rep", "email_sent"): 2, ("client", "meeting"): 3, ("rep", "meeting"): 3}
    assert {person for e in found.events for person in e.persons} == {buyer}
    body = await _get(api, token_for(rep), f"/api/v2/deals/{deal}/engagement")
    assert (body["rep_90d"], body["client_90d"], body["meetings_90d"]) == (5, 4, 3)
    assert [person["name"] for person in body["people"]] == ["Ana Buyer"]
    # The cache still sees the rows it read as the database counts them.
    prints = {row.deal_id: (int(row.n), int(row.v)) for row in await db_session.execute(store._FINGERPRINTS, {"ids": [deal], "types": list(store.TOUCH_TYPES)})}
    await store.deals(db_session, [deal], now)
    assert store._DEALS[deal][0] == prints[deal]


async def test_what_cannot_be_judged_still_counts_but_a_teammate_never_does(db_session):
    now = utc_now_naive()
    unresolved = await make_account(db_session, name="Fresh Co", domain="fresh.unknown")
    fresh = await make_deal(db_session, unresolved, name="Fresh")
    await insert_row(db_session, "meetings", title="Intro", deal_id=fresh, company_id=unresolved, scheduled_at=now - timedelta(days=3),
                     attendees=[{"email": "who@elsewhere.example"}], manually_linked=False)  # fmt: skip
    # A deal with no account: another account's contact can't be told from its own, a teammate still can.
    loose = await make_deal(db_session, None, name="Loose")
    stranger = await make_prospect(db_session, await make_account(db_session, name="Elsewhere"), email="sam@elsewhere.example")
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    for person in (stranger, teammate):
        await link_stakeholder(db_session, loose, person)
    await add_activity(db_session, contact_id=stranger, type="email", source="gmail", email_from="sam@elsewhere.example", created_at=now - timedelta(days=2))
    await add_activity(db_session, contact_id=teammate, type="email", source="gmail", email_from="reminder@tool.example", created_at=now - timedelta(days=1))
    await db_session.commit()

    found = await store.deals(db_session, [fresh, loose], now)

    assert Counter((e.side, e.kind) for e in found[fresh].events) == {("client", "meeting"): 1, ("rep", "meeting"): 1}
    assert [(e.side, e.kind, e.contact_id) for e in found[loose].events] == [("client", "reply", stranger)]


async def test_a_contact_filed_under_another_account_still_counts_on_the_accounts_own_domain(db_session):
    now = utc_now_naive()
    alight = await make_account(db_session, name="Alight Co", domain="alight.example")
    strada = await make_account(db_session, name="Strada Co", domain="strada.example")
    deal = await make_deal(db_session, alight, name="Alight - Beacon")
    renamed = await make_prospect(db_session, strada, email="vp@alight.example")  # the payroll arm's VP, still on the parent's address
    stranger = await make_prospect(db_session, strada, email="sam@strada.example")
    for person in (renamed, stranger):
        await link_stakeholder(db_session, deal, person)
    for person, sender in ((renamed, "vp@alight.example"), (stranger, "sam@strada.example")):
        await add_activity(db_session, contact_id=person, type="email", source="gmail", email_from=sender, created_at=now - timedelta(days=2))
    await db_session.commit()

    found = await store.deal(db_session, deal, now)

    assert [(e.side, e.kind, e.contact_id) for e in found.events] == [("client", "reply", renamed)]


async def test_the_people_count_is_everyone_the_people_tab_lists_and_says_who_is_rejected(api, db_session):
    """Verify, 5 Nov: the overview said "See all 0 people" and opened a People tab of 8, all rejected."""
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Fitch Solutions", assigned_to_id=ae)
    await make_prospect(db_session, account, first_name="Rae", prospect_status="rejected")
    await make_prospect(db_session, account, first_name="Sue", prospect_status="suppressed")
    await make_prospect(db_session, account, first_name="Kay", prospect_status="ready")
    await db_session.commit()
    body = await _get(api, token_for(ae, "ae"), f"/api/v2/accounts/{account}/engagement")
    assert (body["prospects"], body["rejected"]) == (3, 2)
    assert [person["name"] for role in body["committee"] for person in role["people"]] == ["Kay Lee"]
