"""The CRM for the people who lead the team (owner, 2026-10-29): the Head of Sales, the Head of Marketing and the CEO as
roles, the quarter against quota, Zippy's profile and brief per role, and meeting notes brought in from notetakers."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text

from gtm.modules.assistant import profiles
from gtm.modules.meetings import notetaker
from gtm.platform.identity import ADMIN_ROLES, OWNER_ROLES, resolve_role
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_assistant import _stream, _thread, claude  # noqa: F401 - the fixture is used by name


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def test_the_leaders_roles_carry_the_right_powers():
    assert {"ceo", "superadmin"} == OWNER_ROLES and {"sales_head", "ceo"} <= ADMIN_ROLES
    assert "marketing_head" not in ADMIN_ROLES
    head = resolve_role("marketing_head", {})
    assert {"approve_leads", "manage_knowledge", "view_team_scorecards", "export_data"} <= head and "manage_users" not in head
    assert profiles.for_role("ceo").key == "super" and profiles.for_role("superadmin").key == "super"
    assert profiles.for_role("sales_head").key == "sales_head" and profiles.role_label("sales_head") == "Head of Sales"


async def test_the_head_of_sales_reads_the_quarter_against_quota_and_a_rep_reads_only_their_own(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = await make_user(db_session, role="ae", name="Bhavya")
    other = await make_user(db_session, role="ae", name="Sandeep")
    head = token_for(await make_user(db_session, role="sales_head", name="John"), "sales_head")
    body = [{"user_id": str(u), "plan_role": "ae", "starts_on": None} for u in (ae, other)]
    assert (await api.put("/api/v2/plan/people", json=body, headers=bearer(admin))).status_code == 200
    account = await make_account(db_session, name="Civic", domain="civic.example", assigned_to_id=ae)
    await make_deal(db_session, account, name="Civic - won", stage="closed_won", assigned_to_id=ae, value=500000, currency_code="USD", close_date=date.today())
    await make_deal(db_session, account, name="Civic - expansion", stage="poc_wip", assigned_to_id=ae, value=630000, currency_code="USD", close_date=date.today())
    await make_deal(db_session, account, name="Civic - undated", stage="poc_wip", assigned_to_id=ae, value=111000, currency_code="USD")  # no close date: in no quarter
    await make_deal(db_session, account, name="Civic - early", stage="demo_done", assigned_to_id=ae, value=999000, currency_code="USD")

    report = (await api.get("/api/v2/plan/attainment", headers=bearer(head))).json()
    row = next(r for r in report["rows"] if r["person"]["name"] == "Bhavya")
    quota = row["quota"]
    assert row["closed"] == 500000 and row["attainment"] == round(100 * 500000 / quota, 1)
    # Qualified pipeline only (Demo Done isn't a qualified stage) that closes this quarter (no close date: in none), against three times the quota.
    assert row["pipeline"] == 630000 and row["pipeline_goal"] == quota * 3 and row["coverage"] == round(100 * 630000 / (quota * 3), 1)
    assert [d["name"] for d in row["open"]] == ["Civic - expansion"] and [d["name"] for d in row["won"]] == ["Civic - won"]
    assert {r["person"]["name"] for r in report["rows"]} >= {"Bhavya", "Sandeep"}

    last = (await api.get("/api/v2/plan/attainment?offset=-1", headers=bearer(head))).json()
    assert last["past"] is True and last["pipeline"] is None and all(r["coverage"] is None for r in last["rows"])
    own = (await api.get("/api/v2/plan/attainment", headers=bearer(token_for(other, "ae")))).json()
    assert [r["person"]["name"] for r in own["rows"]] == ["Sandeep"]


async def test_zippy_works_as_the_persons_role_and_knows_where_they_stand_on_the_first_turn(api, db_session, claude):  # noqa: F811
    ae_id = await make_user(db_session, role="ae", name="Pravalika")
    account = await make_account(db_session, name="Zellis", domain="zellis.example", assigned_to_id=ae_id)
    await make_deal(db_session, account, name="Zellis - Beacon", stage="poc_wip", assigned_to_id=ae_id, value=200000, currency_code="USD")
    ae = token_for(ae_id, "ae")
    thread = await _thread(api, ae)
    claude.script = [_stream({"type": "text", "text": "Zellis first."}), _stream({"type": "text", "text": "Then the follow-ups."})]
    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "What first?"}, headers=bearer(ae))
    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "And then?"}, headers=bearer(ae))

    first, second = (r["body"] for r in claude.requests)
    system = "\n".join(block["text"] for block in first["system"])
    assert "Implementation Studio" in system and "You're working with an AE" in system and "Head of Sales. His job" not in system
    assert sum("cache_control" in block for block in first["system"]) <= 3 and first["system"] == second["system"]
    first_note = first["messages"][1]["content"]
    assert "(AE)" in first_note and "Where they stand right now" in first_note and "Their day:" in first_note
    assert "Where they stand" not in second["messages"][-1]["content"]

    head = token_for(await make_user(db_session, role="sales_head", name="John"), "sales_head")
    thread = await _thread(api, head)
    claude.script = [_stream({"type": "text", "text": "The team is at 40%."})]
    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "How are we doing?"}, headers=bearer(head))
    body = claude.requests[-1]["body"]
    assert "Head of Sales. His job" in "\n".join(block["text"] for block in body["system"])
    assert "(Head of Sales)" in body["messages"][1]["content"] and "Team, Q" in body["messages"][1]["content"]
    starters = (await api.get("/api/v2/assistant/status", headers=bearer(head))).json()["starters"]
    assert {"attainment", "forecast", "pipeline_week"} <= {s["key"] for s in starters}


def test_notetaker_emails_are_recognised_and_their_meeting_title_read():
    assert notetaker.provider_of("gemini-notes@google.com", 'Notes: "Acme <> Beacon" Oct 29, 2026').key == "gemini"
    assert notetaker.provider_of("notes@e.read.ai", "Meeting recap: Acme <> Beacon").key == "read"
    assert notetaker.provider_of("hello@granola.so", "Your notes from Acme <> Beacon | Discovery").key == "granola"
    assert notetaker.provider_of("hello@otter.ai", "Join our webinar on the new Otter") is None
    assert notetaker.provider_of("no-reply@fathom.video", "Your Fathom trial ends soon") is None
    assert notetaker.provider_of("jane@acme.example", "Notes: our call") is None
    assert notetaker.title_of('Notes: "Acme <> Beacon | Discovery" Oct 29, 2026') == "Acme <> Beacon | Discovery"
    assert notetaker.title_of("Meeting recap: Zellis weekly sync") == "Zellis weekly sync"


async def test_a_notetakers_notes_land_on_their_meeting_once(api, db_session):
    rep_id = await make_user(db_session, role="ae", name="Yash", email="yash@beacon.test")
    other_id = await make_user(db_session, role="sdr", name="Will", email="will@beacon.test")
    account = await make_account(db_session, name="Acme", domain="acme.example", assigned_to_id=rep_id)
    started = _now() - timedelta(hours=1)
    meeting = await insert_row(db_session, "meetings", title="Acme <> Beacon | Discovery", company_id=account, owner_user_id=rep_id, scheduled_at=started,
                               status="scheduled", manually_linked=False, meeting_url="https://meet.google.com/abc-defg-hij")  # fmt: skip
    await insert_row(db_session, "meetings", title="Zellis weekly sync", owner_user_id=rep_id, scheduled_at=started - timedelta(hours=2), status="scheduled",
                     manually_linked=False)  # fmt: skip
    notes = "Summary\nAcme wants the 7-day POC on their HCM demo tenant.\nNext steps: send the POC plan by Friday."
    subject = 'Notes: "Acme <> Beacon | Discovery" Oct 29, 2026'
    kept = await notetaker.capture(db_session, user_id=rep_id, mailbox="yash@beacon.test", message_id="<gemini-1@google.com>", sender="gemini-notes@google.com",
                                   subject=subject, text=notes + "\nhttps://docs.google.com/document/d/abc123/edit")  # fmt: skip
    # Every attendee gets a copy, even one without the meeting on their calendar; the meeting shows the notes once.
    await notetaker.capture(db_session, user_id=other_id, mailbox="will@beacon.test", message_id="<gemini-2@google.com>", sender="gemini-notes@google.com",
                            subject=subject, text=notes)  # fmt: skip
    again = await notetaker.capture(db_session, user_id=rep_id, mailbox="yash@beacon.test", message_id="<gemini-1@google.com>", sender="gemini-notes@google.com",
                                    subject=subject, text=notes)  # fmt: skip
    not_notes = await notetaker.capture(db_session, user_id=rep_id, mailbox="yash@beacon.test", message_id="<x@acme.example>", sender="jane@acme.example",
                                        subject="Re: pricing", text="Thanks!")  # fmt: skip
    assert kept is True and again is True and not_notes is False

    detail = (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(rep_id, "ae")))).json()
    assert [n["provider_label"] for n in detail["notetaker_notes"]] == ["Gemini"]
    note = detail["notetaker_notes"][0]
    assert "7-day POC" in note["text"] and note["doc_url"] == "https://docs.google.com/document/d/abc123" and note["mailbox"]["name"] in ("Yash", "Will")
    matched = (await db_session.execute(text("SELECT matched_by FROM meeting_notes WHERE message_id = '<gemini-1@google.com>'"))).scalar_one()
    assert matched == "title"


async def test_a_notetakers_notes_with_the_join_link_match_even_when_the_title_differs(db_session):
    rep_id = await make_user(db_session, role="ae", email="ana@beacon.test")
    started = _now() - timedelta(minutes=50)
    meeting = await insert_row(db_session, "meetings", title="Weekly", owner_user_id=rep_id, scheduled_at=started, status="scheduled", manually_linked=False,
                               meeting_url="https://meet.google.com/xyz-abcd-efg")  # fmt: skip
    await insert_row(db_session, "meetings", title="Weekly", owner_user_id=rep_id, scheduled_at=started - timedelta(hours=3), status="scheduled",
                     manually_linked=False, meeting_url="https://meet.google.com/qqq-wwww-eee")  # fmt: skip
    await notetaker.capture(db_session, user_id=rep_id, mailbox="ana@beacon.test", message_id="<granola-1>", sender="notes@granola.so",
                            subject="Your notes: Call", text="Joined from meet.google.com/xyz-abcd-efg\nThey asked about SSO.")  # fmt: skip
    found = (await db_session.execute(text("SELECT meeting_id, matched_by FROM meeting_notes WHERE message_id = '<granola-1>'"))).one()
    assert found.meeting_id == meeting and found.matched_by == "link"
