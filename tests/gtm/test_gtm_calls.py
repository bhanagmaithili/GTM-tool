"""Calls: the call screen's options, call history with recordings, and the pre-call brief."""
from __future__ import annotations

from datetime import timedelta

from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for
from gtm.platform.types import utc_now_naive


async def test_options_carry_the_behaviour_flags_the_call_screen_reads(api, db_session):
    rep = await make_user(db_session, role="sdr")
    body = (await api.get("/api/v2/calls/options", headers=bearer(token_for(rep, "sdr")))).json()

    flags = {option["value"]: option["flags"] for option in body["dispositions"]}
    assert flags["call_back_later_rescheduled"]["follow_up"] and flags["call_back_later_rescheduled"]["callback"]
    assert flags["demo_scheduled_booked"]["books_meeting"] and flags["demo_scheduled_booked"]["status_meeting_booked"]
    assert flags["do_not_contact_dnc"]["negative"] and flags["hang_up"] == {"no_contact": True}
    assert [o["value"] for o in body["outcomes"] if o["flags"].get("default")] == ["attempted"]
    assert {s["value"] for s in body["next_steps"]} <= set(flags)
    assert len(body["note_chips"]) == 5 and len(body["email_outcomes"]) == 4 and len(body["whatsapp_outcomes"]) == 4


async def test_a_prospects_calls_come_with_their_recordings(api, db_session):
    me = await make_user(db_session, role="sdr")
    other = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Call Co")
    prospect = await make_prospect(db_session, account, first_name="Ana", last_name="Ruiz")
    someone_else = await make_prospect(db_session, account)
    now = utc_now_naive()
    recorded = await insert_row(
        db_session, "call_recordings", contact_id=prospect, created_by_id=other, status="ready", transcript="Hi Ana",
        ai_disposition="interested_follow_up_required", ai_confidence=0.8, audio_duration_seconds=95, created_at=now, updated_at=now,
    )  # fmt: skip
    loose = await insert_row(db_session, "call_recordings", contact_id=prospect, created_by_id=me, status="failed", failure_reason="No speech", created_at=now, updated_at=now)
    await insert_row(db_session, "call_recordings", contact_id=prospect, status="ready", deleted_at=now, created_at=now, updated_at=now)
    await insert_row(db_session, "call_recordings", contact_id=someone_else, status="ready", created_at=now, updated_at=now)
    connected = await add_activity(
        db_session, contact_id=prospect, type="call", source="manual", call_outcome="connected", created_by_id=me, content="Wants pricing",
        metadata={"call_disposition": "interested_follow_up_required", "followup_at": "2026-11-02T10:00:00.000Z", "recording_id": str(recorded)},
    )  # fmt: skip
    attempt = await add_activity(db_session, contact_id=prospect, type="call", source="aircall", call_outcome="attempted", aircall_user_name="Dee", created_at=now - timedelta(days=2))
    await add_activity(db_session, contact_id=prospect, type="email", content="not a call")

    body = (await api.get(f"/api/v2/calls?prospect_id={prospect}", headers=bearer(token_for(me, "sdr")))).json()

    assert [item["id"] for item in body["items"]] == [str(connected), str(attempt)]
    first, second = body["items"]
    assert first["disposition"] == "interested_follow_up_required" and first["outcome"] == "connected"
    assert first["follow_up_at"].startswith("2026-11-02T10:00") and first["prospect"]["name"] == "Ana Ruiz"
    assert first["recording"]["id"] == str(recorded) and first["recording"]["duration_seconds"] == 95
    assert first["recording"]["mine"] is False  # someone else recorded it
    assert second["actor"] is None and second["actor_name"] == "Dee" and second["recording"] is None
    assert [r["id"] for r in body["unlinked_recordings"]] == [str(loose)] and body["unlinked_recordings"][0]["mine"] is True
    assert body["stats"]["total"] == 2 and body["stats"]["connected"] == 1


async def test_a_callback_counts_as_connected_as_the_call_reports_count_it(api, db_session):
    rep = await make_user(db_session, role="sdr")
    prospect = await make_prospect(db_session, await make_account(db_session))
    # The call screen logs a "call back later" disposition with the callback outcome: they picked up and asked.
    await add_activity(db_session, contact_id=prospect, type="call", source="manual", call_outcome="callback", metadata={"call_disposition": "call_back_later_rescheduled"})
    await add_activity(db_session, contact_id=prospect, type="call", source="manual", call_outcome="voicemail")
    await add_activity(db_session, contact_id=prospect, type="call", source="manual", call_outcome="attempted")

    body = (await api.get(f"/api/v2/calls?prospect_id={prospect}", headers=bearer(token_for(rep, "sdr")))).json()

    assert body["stats"]["total"] == 3 and body["stats"]["connected"] == 1


async def test_a_deals_calls_include_its_stakeholders_and_its_own_recordings(api, db_session):
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Deal Calls")
    champion = await make_prospect(db_session, account)
    bystander = await make_prospect(db_session, account)
    deal = await make_deal(db_session, account)
    await link_stakeholder(db_session, deal, champion, "champion")
    on_deal = await add_activity(db_session, deal_id=deal, type="call", call_outcome="connected")
    on_champion = await add_activity(db_session, contact_id=champion, type="call", call_outcome="attempted")
    await add_activity(db_session, contact_id=bystander, type="call")
    now = utc_now_naive()
    deal_recording = await insert_row(db_session, "call_recordings", deal_id=deal, status="uploaded", created_at=now, updated_at=now)

    body = (await api.get(f"/api/v2/calls?deal_id={deal}", headers=bearer(token_for(ae, "ae")))).json()

    assert {item["id"] for item in body["items"]} == {str(on_deal), str(on_champion)}
    assert [r["id"] for r in body["unlinked_recordings"]] == [str(deal_recording)]


async def test_calls_need_exactly_one_record_and_a_deleted_recording_is_gone(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    assert (await api.get("/api/v2/calls", headers=bearer(token))).status_code == 400
    now = utc_now_naive()
    gone = await insert_row(db_session, "call_recordings", status="ready", deleted_at=now, created_at=now, updated_at=now)
    live = await insert_row(db_session, "call_recordings", status="transcribing", created_at=now, updated_at=now)
    assert (await api.get(f"/api/v2/calls/recordings/{gone}", headers=bearer(token))).status_code == 404
    assert (await api.get(f"/api/v2/calls/recordings/{live}", headers=bearer(token))).json()["status"] == "transcribing"


async def test_the_brief_falls_back_to_the_personas_points_and_shows_what_they_got(api, db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Brief Co")
    evaluator = await make_prospect(db_session, account, persona="technical_evaluator", outreach_lane="cold_strategic", email="eve@briefco.example")
    own = await make_prospect(db_session, account, talking_points=["Ask about the Q3 rollout"])
    now = utc_now_naive()
    await add_activity(db_session, contact_id=evaluator, type="email", email_to="eve@briefco.example", email_subject="Implementation timelines", content="Hi there", created_at=now - timedelta(days=2))
    await add_activity(db_session, contact_id=evaluator, type="email", email_to="eve@briefco.example", metadata={"event_type": "email_opened"}, created_at=now - timedelta(days=1))
    await insert_row(db_session, "signals", company_id=account, signal_type="funding", source="news", title="Series C", created_at=now)
    await insert_row(db_session, "outreach_sequences", contact_id=evaluator, company_id=account, linkedin_message="Saw your post", subject_1="Hello", email_1="Body")
    token = token_for(rep, "sdr")

    brief = (await api.get(f"/api/v2/calls/brief/{evaluator}", headers=bearer(token))).json()
    assert brief["talking_points_generic"] is True and any("stack" in point for point in brief["talking_points"])
    handles = [o["objection"] for o in brief["objections"]]
    assert "We built this in-house" in handles and "Send me information" not in handles
    assert brief["last_email"]["subject"] == "Implementation timelines" and brief["last_email"]["opened"] is True
    assert brief["signals"][0]["title"] == "Series C" and brief["linkedin_message"] == "Saw your post"
    assert brief["outreach_lane"] == "cold_strategic" and brief["first_email_subject"] == "Hello"

    own_brief = (await api.get(f"/api/v2/calls/brief/{own}", headers=bearer(token))).json()
    assert own_brief["talking_points"] == ["Ask about the Q3 rollout"] and own_brief["talking_points_generic"] is False


async def test_the_brief_carries_what_the_account_does_and_its_angle_from_the_account_only(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = bearer(token_for(rep, "sdr"))
    full = await make_account(db_session, name="Prep Co", industry="Supply chain software", description="  Software for shippers.  ", beacon_angle="Implementation backlog", account_thesis="ignored when an angle exists")
    fallback = await make_account(db_session, name="Fallback Co", outbound_summary="Makes billing tools.", account_thesis="Slow onboarding")
    bare = await make_account(db_session, name="Bare Co")
    on_full = await make_prospect(db_session, full)
    on_fallback = await make_prospect(db_session, fallback)
    on_bare = await make_prospect(db_session, bare)
    await db_session.commit()

    async def brief(prospect):
        return (await api.get(f"/api/v2/calls/brief/{prospect}", headers=token)).json()

    one = await brief(on_full)
    assert one["industry"] == "Supply chain software" and one["account_summary"] == "Software for shippers." and one["account_angle"] == "Implementation backlog"
    two = await brief(on_fallback)
    assert two["account_summary"] == "Makes billing tools." and two["account_angle"] == "Slow onboarding"  # the outbound summary and the thesis stand in
    three = await brief(on_bare)
    assert three["account_summary"] is None and three["account_angle"] is None
