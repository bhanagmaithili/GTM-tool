"""Outreach reads: sequences, a prospect's enrollment and AI sequence, engagement and the stop rule; record tasks; deal emails and documents."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from gtm.platform.types import utc_now_naive


async def _sequence(session, owner, name, *, shared, steps):
    now = utc_now_naive()
    sequence = await insert_row(session, "sequences", name=name, shared=shared, owner_id=owner, created_at=now, updated_at=now)
    ids = [await insert_row(session, "sequence_steps", sequence_id=sequence, order=index, **step) for index, step in enumerate(steps)]
    return sequence, ids


async def test_reps_see_their_own_and_the_teams_sequences_but_not_other_private_ones(api, db_session):
    me = await make_user(db_session, role="sdr")
    other = await make_user(db_session, role="sdr")
    mine, _ = await _sequence(db_session, me, "Mine", shared=False, steps=[{"type": "email", "delay_minutes": 0, "send_via": "personal"}])
    team, _ = await _sequence(db_session, other, "Team cadence", shared=True, steps=[{"type": "call", "delay_minutes": 1440}, {"type": "linkedin", "delay_minutes": 60, "linkedin_category": "dm"}])
    hidden, _ = await _sequence(db_session, other, "Their private", shared=False, steps=[])

    rows = {row["id"]: row for row in (await api.get("/api/v2/sequences", headers=bearer(token_for(me, "sdr")))).json()}

    assert set(rows) >= {str(mine), str(team)} and str(hidden) not in rows
    assert rows[str(mine)]["can_edit"] is True and rows[str(team)]["can_edit"] is False
    assert rows[str(team)]["channels"] == ["call", "linkedin"] and rows[str(team)]["step_count"] == 2
    detail = (await api.get(f"/api/v2/sequences/{team}", headers=bearer(token_for(me, "sdr")))).json()
    assert [step["linkedin_category"] for step in detail["steps"]] == [None, "dm"]
    assert (await api.get(f"/api/v2/sequences/{hidden}", headers=bearer(token_for(me, "sdr")))).status_code == 404


async def test_a_prospects_outreach_shows_step_states_engagement_and_the_ai_sequence(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Outreach Co")
    await db_session.execute(text("UPDATE companies SET email_cc_alias = 'outreach-co' WHERE id = :id"), {"id": account})
    prospect = await make_prospect(db_session, account, sdr_id=sdr, email_open_count=3, enrichment_data={"manual_email": {"status": "sent", "last_at": "2026-10-20T10:00:00Z", "count": 2}})
    sequence, steps = await _sequence(db_session, sdr, "Cadence", shared=True, steps=[{"type": "email", "delay_minutes": 0}, {"type": "call", "delay_minutes": 1440}, {"type": "linkedin", "delay_minutes": 1440}])
    now = utc_now_naive()
    enrollment = await insert_row(db_session, "enrollments", contact_id=prospect, sequence_id=sequence, enrolled_by=sdr, enrolled_at=now - timedelta(days=3), current_step=2, status="active")
    await insert_row(db_session, "tasks", entity_type="contact", entity_id=prospect, title="Step 1", status="completed", completed_at=now - timedelta(days=2), enrollment_id=enrollment, step_id=steps[0], assigned_to_id=sdr, created_at=now - timedelta(days=3), updated_at=now)
    await insert_row(db_session, "tasks", entity_type="contact", entity_id=prospect, title="Step 2", status="open", due_at=now - timedelta(hours=5), enrollment_id=enrollment, step_id=steps[1], created_at=now - timedelta(days=2), updated_at=now)
    ai = await insert_row(db_session, "outreach_sequences", contact_id=prospect, company_id=account, status="draft", subject_1="Hi", email_1="First", email_2="Second", linkedin_message="Hello")
    await add_activity(db_session, contact_id=prospect, type="call", call_outcome="connected")
    await add_activity(db_session, contact_id=prospect, type="linkedin")
    await add_activity(db_session, contact_id=prospect, type="email", metadata={"event_type": "reply_received"})
    await add_activity(db_session, contact_id=prospect, type="email", metadata={"event_type": "manual_email_logged"})

    body = (await api.get(f"/api/v2/outreach/prospects/{prospect}", headers=bearer(token_for(sdr, "sdr")))).json()

    assert body["enrollment"]["id"] == str(enrollment) and body["enrollment"]["total_steps"] == 3
    assert [step["state"] for step in body["enrollment"]["steps"]] == ["done", "overdue", "upcoming"]
    assert [step["number"] for step in body["enrollment"]["steps"]] == [1, 2, 3]
    assert body["ai_sequence"]["id"] == str(ai) and [s["delay_value"] for s in body["ai_sequence"]["steps"]] == [0, 3]
    e = body["engagement"]
    assert (e["calls"], e["connected_calls"], e["linkedin_touches"], e["replies"], e["emails_sent"], e["email_opens"]) == (1, 1, 1, 1, 1, 3)
    assert body["manual_email"]["count"] == 2 and body["stop_reason"] is None and body["can_edit"] is True
    assert body["account_cc_address"] == "zippy+outreach-co@beacon.li"


async def test_the_stop_rule_names_why_outreach_is_closed(api, db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Stop Co")
    token = token_for(rep, "sdr")
    cases = {
        "do not contact": {"account_status": "dnd"},
        "email bounced": {"instantly_status": "bounced"},
        "meeting booked": {"linkedin_status": "meeting_booked"},
        "not interested": {"call_disposition": "contact_poor_fit"},
    }
    for reason, columns in cases.items():
        prospect = await make_prospect(db_session, account, **columns)
        body = (await api.get(f"/api/v2/outreach/prospects/{prospect}", headers=bearer(token))).json()
        assert body["stop_reason"] == reason
        assert body["can_edit"] is False  # not their SDR or AE


async def test_record_tasks_list_open_ones_by_due_date_then_closed_ones(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Task Co")
    deal = await make_deal(db_session, account)
    now = utc_now_naive()

    async def task(title, **columns):
        return await insert_row(db_session, "tasks", entity_type="deal", entity_id=deal, title=title, created_at=now, updated_at=now, **columns)

    later = await task("Later", due_at=now + timedelta(days=3), assigned_to_id=rep)
    sooner = await task("Sooner", due_at=now + timedelta(days=1), task_type="system")
    undated = await task("Undated")
    done = await task("Done", status="completed", completed_at=now)

    rows = (await api.get(f"/api/v2/tasks?entity_type=deal&entity_id={deal}", headers=bearer(token_for(rep, "ae")))).json()

    assert [row["id"] for row in rows] == [str(sooner), str(later), str(undated), str(done)]
    assert rows[0]["kind"] == "system" and rows[1]["kind"] == "manual" and rows[1]["assignee"]["id"] == str(rep)


async def test_a_deals_email_threads_and_documents(api, db_session):
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Mail Co")
    deal = await make_deal(db_session, account)
    now = utc_now_naive()
    for minutes, subject in ((30, "Pricing"), (20, "Re: Pricing")):
        await add_activity(db_session, deal_id=deal, type="email", source="personal_email_sync", email_subject=subject, email_from="buyer@mail.example",
                           created_at=now - timedelta(minutes=minutes), metadata={"gmail_thread_id": "t-1", "synced_by_email": "ae@beacon.li"})  # fmt: skip
    await add_activity(db_session, deal_id=deal, type="email", source="instantly", email_subject="Not synced")
    await insert_row(db_session, "deal_documents", deal_id=deal, filename="MSA.pdf", content_type="application/pdf", size_bytes=2048, created_at=now)
    await insert_row(db_session, "deal_documents", deal_id=deal, filename="Deck", source="drive", drive_file_id="abc123", drive_web_view_link="https://drive.google.com/file/d/abc123/view", created_at=now - timedelta(days=1))
    token = token_for(ae, "ae")

    threads = (await api.get(f"/api/v2/deals/{deal}/emails", headers=bearer(token))).json()
    assert len(threads) == 1 and threads[0]["thread_id"] == "t-1" and threads[0]["synced_by"] == "ae@beacon.li"
    assert [m["subject"] for m in threads[0]["messages"]] == ["Re: Pricing", "Pricing"]

    documents = (await api.get(f"/api/v2/deals/{deal}/documents", headers=bearer(token))).json()
    assert [d["filename"] for d in documents] == ["MSA.pdf", "Deck"]
    assert documents[0]["drive_link"] is None and documents[1]["drive_link"].endswith("/view")
