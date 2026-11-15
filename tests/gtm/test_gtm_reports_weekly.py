"""Rebuilt Monday reports (owner decision, 2026-10-27: keep both, each improved): emails counted by
the sending mailbox as before, the team activity report with Aircall calls and targets, and the
digest's net stage moves, flagged accounts, DND prospects and imports."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text

from gtm.modules.reports import mail
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

WEEK = {"start": "2026-10-19", "end": "2026-10-25"}


def ist(day: int, hour: int = 12) -> datetime:
    """Noon IST on a day of October 2026, as naive UTC."""
    return datetime(2026, 10, day, hour) - timedelta(hours=5, minutes=30)


async def test_emails_count_once_for_the_mailbox_that_sent_them(db_session):
    sipra = await make_user(db_session, role="sdr", name="Sipra", email="sipra.r@beacon.li")
    bhavya = await make_user(db_session, role="ae", name="Bhavya", email="bhavya.r@beacon.li")
    await insert_row(db_session, "user_aliases", user_id=bhavya, google_id="g-bhavya-alias", email="bm@beaconli.com")
    when = ist(20)
    # Every send is to a prospect, as real ones are: that maps it to the account (gtm.modules.mailboxes.privacy).
    buyer = await make_prospect(db_session, await make_account(db_session, domain="acme.example", sdr_id=sipra, assigned_to_id=bhavya), email="buyer@acme.example")
    to = {"email_to": "buyer@acme.example", "contact_id": buyer}
    # An Instantly send from Sipra's cold-outreach domain: hers, though the row has no creator.
    await add_activity(db_session, type="email", source="instantly", email_from="sipra.r@beaconli.co", email_message_id="m1", created_at=when, **to)
    # One email synced from her mailbox and from the shared inbox counts once; mail she received doesn't count.
    await add_activity(db_session, type="email", source="personal_email_sync", created_by_id=sipra, email_from="sipra.r@beacon.li", email_message_id="m2", created_at=when, **to)
    await add_activity(db_session, type="email", source="gmail_sync", email_from="sipra.r@beacon.li", email_message_id="m2", created_at=when, **to)
    await add_activity(db_session, type="email", source="personal_email_sync", created_by_id=sipra, email_from="buyer@acme.example", email_message_id="m3", created_at=when, contact_id=buyer)
    # A teammate's email she was copied on is the teammate's send, not hers.
    await add_activity(db_session, type="email", source="personal_email_sync", created_by_id=sipra, email_from="bhavya.r@beacon.li", email_message_id="m4", created_at=when, **to)
    # Bhavya's alias mailbox, a logged email that records an outcome (not a send), and one that records a send.
    await add_activity(db_session, type="email", source="instantly", email_from="bm@beaconli.com", email_message_id="m5", created_at=when, **to)
    await add_activity(db_session, type="email", source="manual", created_by_id=bhavya, contact_id=buyer, metadata={"event_type": "manual_email_logged", "email_status": "replied"}, created_at=when)
    await add_activity(db_session, type="email", source="manual", created_by_id=bhavya, contact_id=buyer, metadata={"event_type": "manual_email_logged", "email_status": "sent"}, created_at=when)
    # A reply to Sipra, and a send from one of our domains that nobody is linked to.
    await add_activity(db_session, type="email", source="email_reply", email_from="buyer@acme.example", email_to="sipra.r@beacon.li", created_at=when, contact_id=buyer)
    await add_activity(db_session, type="email", source="instantly", email_from="ghost@beaconli.com", email_message_id="m6", created_at=when, **to)

    counts = await mail.counts(db_session, ist(19, 0), ist(26, 0))
    assert (counts[sipra].manual, counts[sipra].instantly, counts[sipra].replied) == (1, 1, 1)
    assert (counts[bhavya].manual, counts[bhavya].instantly, counts[bhavya].replied) == (1, 1, 0)  # m4 reached him only through Sipra's mailbox
    assert counts[None].sent == 1


async def test_the_team_activity_report_counts_aircall_calls_touches_and_targets(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    dyuthith = await make_user(db_session, role="sdr", name="Dyuthith Din", email="dyuthith.r@beacon.li")
    anika = await make_user(db_session, role="ae", name="Anika", email="anika.r@beacon.li")
    await make_user(db_session, role="admin", name="Lead On Pod", email="lead.r@beacon.li")
    await make_user(db_session, role="marketing", name="Not A Rep")
    await api.put("/api/v2/reports/settings/pods/india", json={"label": "India Pod", "emails": ["lead.r@beacon.li"]}, headers=bearer(admin))
    settings = {"weekly_targets": {"sdr": {"calls_connected": 4, "emails_sent": 2, "demos_booked": 1}}, "rag_bands": {"green_min": 1, "amber_min": 0.7}}
    await db_session.execute(text("INSERT INTO workspace_settings (id, analytics_settings) VALUES (1, CAST(:s AS json)) "
                                  "ON CONFLICT (id) DO UPDATE SET analytics_settings = CAST(:s AS json)"), {"s": json.dumps(settings)})  # fmt: skip
    prospect = await make_prospect(db_session, await make_account(db_session, sdr_id=dyuthith), email="lead@reportco.example")
    # Aircall calls carry no creator: the classic report never counted them.
    for n in range(3):
        await add_activity(db_session, type="call", source="aircall", call_id=f"ac-{n}", aircall_user_name="Dyuthith Din", call_outcome="answered", contact_id=prospect, created_at=ist(20 + n))
    await add_activity(db_session, type="call", source="manual", created_by_id=dyuthith, contact_id=prospect, metadata={"call_disposition": "demo_scheduled_booked"},
                       created_at=ist(21))  # fmt: skip
    await add_activity(db_session, type="email", source="instantly", email_from="dyuthith.r@beaconli.com", email_to="lead@reportco.example", contact_id=prospect, email_message_id="d1", created_at=ist(21))
    await add_activity(db_session, type="linkedin", medium="linkedin", source="manual", created_by_id=dyuthith, contact_id=prospect, created_at=ist(22))
    await add_activity(db_session, type="whatsapp", medium="whatsapp", source="manual", created_by_id=dyuthith, contact_id=prospect, created_at=ist(22))
    await add_activity(db_session, type="call", source="manual", created_by_id=dyuthith, call_outcome="connected", created_at=ist(27))  # the next week

    response = await api.get("/api/v2/reports/activity/preview", params=WEEK, headers=bearer(admin))
    assert response.status_code == 200, response.text
    report, email = response.json()["report"], response.json()["email"]
    names = [r["name"] for r in report["rows"]]
    assert [n for n in names if n in ("Dyuthith Din", "Anika", "Lead On Pod")] == ["Dyuthith Din", "Anika", "Lead On Pod"]  # SDRs, AEs, the pod roster
    assert "Not A Rep" not in names
    rows = {r["name"]: r for r in report["rows"]}
    d = rows["Dyuthith Din"]
    assert (d["calls"], d["connected"], d["booked"], d["emails_sent"], d["instantly_emails"], d["linkedin"], d["whatsapp"]) == (4, 4, 1, 1, 1, 1, 1)
    assert d["connected_goal"] == {"target": 4.0, "rag": "green"} and d["emails_goal"] == {"target": 2.0, "rag": "red"}
    assert rows["Anika"]["connected_goal"] is None and rows["Anika"]["flags"] == ["No calls, emails or touches logged."]
    assert report["totals"]["calls"] >= 4 and report["period"]["type"] == "weekly"
    assert email["subject"] == "Team Activity Report — Oct 19–Oct 25, 2026"
    assert "What changed in this report" in email["html"] and "4 (on track)" in email["text"]

    ae = token_for(anika, "ae")
    assert (await api.get("/api/v2/reports/activity/preview", headers=bearer(ae))).status_code == 403


async def test_the_digest_shows_net_moves_flags_dnd_prospects_and_imports(api, db_session):
    admin_id = await make_user(db_session, role="admin", name="Annie")
    admin = token_for(admin_id, "admin")
    account = await make_account(db_session, name="Acme")

    async def deal(name: str, moves: list[tuple[str | None, str]], **columns) -> str:
        deal_id = await make_deal(db_session, account, name=name, **columns)
        for n, (start, end) in enumerate(moves):
            await insert_row(db_session, "deal_stage_history", deal_id=deal_id, from_stage=start, to_stage=end, changed_by_id=admin_id, changed_at=ist(20, 9 + n),
                             source="stage_move")  # fmt: skip
        return str(deal_id)

    forward = await deal("Forward", [(None, "demo_scheduled"), ("demo_scheduled", "demo_done"), ("demo_done", "qualified_lead")])
    won = await deal("Won", [("commercial_negotiation", "closed_won")], value=48000)
    await deal("Bounced", [("demo_done", "qualified_lead"), ("qualified_lead", "demo_done")])
    await deal("Created only", [(None, "demo_scheduled")])
    await deal("Prospect pipeline", [("demo_done", "qualified_lead")], pipeline_type="prospect")
    await deal("Deleted", [("demo_done", "qualified_lead")], deleted_at=datetime(2026, 10, 21))

    flagged = await make_account(db_session, name="Flagged Co")
    unflagged = await make_account(db_session, name="Unflagged Co")
    merged = await make_account(db_session, name="Merged Co", merged_into_id=account)
    for company, statuses in ((flagged, ["dnd", "reach_out_later"]), (unflagged, ["dnd", "cold"]), (merged, ["dnd"])):
        for n, status in enumerate(statuses):
            await insert_row(db_session, "account_status_history", company_id=company, from_status=None, to_status=status, changed_by_id=admin_id,
                             changed_at=ist(21, 9 + n), reason="Asked to wait until Q1" if status == "reach_out_later" else None)  # fmt: skip

    await insert_row(db_session, "sourcing_batches", filename="leads.csv", status="completed", created_companies=4, created_at=ist(22), updated_at=ist(22),
                     created_by_name="Raghav", meta=json.dumps({"origin": "marketing"}))  # fmt: skip
    await insert_row(db_session, "sourcing_batches", filename="Prospect import: list.csv", status="completed", created_companies=2, created_at=ist(23),
                     updated_at=ist(23), meta=json.dumps({"created_from": "prospect_csv_upload"}))  # fmt: skip
    await insert_row(db_session, "sourcing_batches", filename="empty.csv", status="completed", created_companies=0, created_at=ist(23), updated_at=ist(23))

    response = await api.get("/api/v2/reports/digest/preview", params=WEEK, headers=bearer(admin))
    assert response.status_code == 200, response.text
    report, email = response.json()["report"], response.json()["email"]
    moves = {m["deal"]["id"]: m for m in report["moves"]}
    assert set(moves) == {forward, won}
    assert (moves[forward]["outcome"], moves[forward]["by"]) == ("forward", "Annie")
    assert moves[won]["outcome"] == "won" and moves[won]["amount"] == 48000
    assert [(a["account"]["name"], a["reason"]) for a in report["accounts"]] == [("Flagged Co", "Asked to wait until Q1")]
    assert [(i["name"], i["kind"], i["accounts"]) for i in report["imports"]] == [("leads.csv", "marketing", 4), ("Prospect import: list.csv", "prospects", 2)]
    assert email["subject"] == "Weekly CRM Digest — Oct 19–Oct 25, 2026"
    assert f"/deals/{won}" in email["html"] and "$48,000" in email["text"]


async def test_a_prospect_marked_dnd_is_in_the_digest(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session, name="Globex")
    gone = await make_prospect(db_session, account, first_name="Dana", last_name="Ross")
    back = await make_prospect(db_session, account, first_name="Lee", last_name="Park")
    # The audit trigger records prospect status changes, whoever makes them.
    await db_session.execute(text("UPDATE contacts SET account_status = 'dnd' WHERE id IN (:a, :b)"), {"a": gone, "b": back})
    await db_session.execute(text("UPDATE contacts SET account_status = 'in_progress' WHERE id = :b"), {"b": back})
    today = datetime.now(UTC).date()
    params = {"start": (today - timedelta(days=1)).isoformat(), "end": (today + timedelta(days=1)).isoformat()}
    report = (await api.get("/api/v2/reports/digest/preview", params=params, headers=bearer(admin))).json()["report"]
    assert [(p["prospect"]["name"], p["account"]["name"]) for p in report["prospects"]] == [("Dana Ross", "Globex")]
    assert date.fromisoformat(report["period"]["start"]) == today - timedelta(days=1)
