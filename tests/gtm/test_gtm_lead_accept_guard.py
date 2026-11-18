"""Auto-accept never takes a lead whose matched account is do-not-contact, on hold, has a live deal, an owner or an SDR, or whose person is already in outreach: it waits in the inbox with the reason."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime


from gtm.modules.intake import account_state, activity, automation
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.outreach.pause_models import AccountHoldRecord
from tests.gtm.factories import bearer, token_for, make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_lead_automation import NOW, _team

pytestmark = __import__("pytest").mark.asyncio


async def _fit_lead(db_session, email: str, domain: str) -> Lead:
    lead = Lead(source="api", email=email, first_name="Cy", last_name="Foe", company_name="Co", domain=domain, title="CFO", country="United States", status="pending", raw={}, received_at=datetime(2026, 12, 1, 15, 0, tzinfo=UTC))
    db_session.add(lead)
    await db_session.flush()
    activity.add(db_session, lead.id, "arrived", "Arrived")
    activity.add(db_session, lead.id, "fit", "Fit")
    await db_session.commit()
    return lead


async def _settle(db_session, lead: Lead) -> tuple[str, Lead, list]:
    cfg = await automation.load(db_session)
    out = await automation.settle(db_session, lead, await automation._events(db_session, lead.id), cfg, NOW)
    await db_session.commit()
    await db_session.refresh(lead)
    return out, lead, [e for e in await activity.history(db_session, lead.id) if e.kind == "assigned"]


async def test_a_clean_account_and_a_new_company_are_still_accepted_by_the_rotation(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    await make_account(db_session, name="Clean Co", domain="clean.example")
    for email, domain in (("a@clean.example", "clean.example"), ("b@brandnew.example", "brandnew.example")):
        out, lead, _ = await _settle(db_session, await _fit_lead(db_session, email, domain))
        assert out == "assigned" and lead.status == "marketing_lead" and lead.assigned_to_id in (sdr["us1"], sdr["us2"])


async def test_each_blocker_keeps_the_lead_pending_with_its_reason(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    dnd = await make_account(db_session, name="Dnd Co", domain="dnd.example", account_status="dnd")
    held = await make_account(db_session, name="Held Co", domain="held.example")
    db_session.add(AccountHoldRecord(id=uuid.uuid4(), company_id=held, rep_user_id=owner, reason="other", comment="waiting", created_at=datetime(2026, 11, 10)))
    live = await make_account(db_session, name="Live Co", domain="live.example")
    await make_deal(db_session, live, stage="demo_done", assigned_to_id=owner)
    owned = await make_account(db_session, name="Owned Co", domain="owned.example", assigned_to_id=owner)
    await db_session.commit()
    expected = {"dnd.example": ("dnd", "do-not-contact"), "held.example": ("hold", "on hold (placed by Olive Owner)"), "live.example": ("live_deal", "live deal: demo done, owner Olive Owner"), "owned.example": ("owned", "worked by Olive Owner")}
    for domain, (code, words) in expected.items():
        out, lead, events = await _settle(db_session, await _fit_lead(db_session, f"x@{domain}", domain))
        assert out == "held" and lead.status == "pending" and lead.assigned_to_id is None, domain
        assert events[-1].detail["held"] == code and words in events[-1].summary, (domain, events[-1].summary)


async def test_a_person_who_is_do_not_contact_or_already_in_outreach_is_not_accepted_by_itself(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    acct = await make_account(db_session, name="Person Co", domain="person.example")
    await make_prospect(db_session, acct, first_name="Dee", last_name="Nied", email="dee@person.example", do_not_contact=True)
    out, lead, events = await _settle(db_session, await _fit_lead(db_session, "dee@person.example", "person.example"))
    assert out == "held" and lead.status == "pending" and events[-1].detail["held"] == "dnd"


async def test_the_state_reads_the_account_deals_and_people_for_the_inbox_and_review(api, db_session):
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=owner, account_status="in_outreach")
    deal = await make_deal(db_session, acct, stage="negotiation", assigned_to_id=owner)
    await db_session.commit()
    lead = await _fit_lead(db_session, "who@shown.example", "shown.example")
    state = await account_state.of_lead(db_session, lead)
    assert (state.account_name, state.status, state.owner, state.sdr) == ("Shown Co", "in_outreach", "Olive Owner", None)
    assert [(d.id, d.stage, d.owner) for d in state.deals] == [(deal, "negotiation", "Olive Owner")]
    assert (await account_state.of_lead(db_session, await _fit_lead(db_session, "z@nowhere.example", "nowhere.example"))).blocker() is None


async def test_the_inbox_row_and_review_show_the_account_status_deal_people_and_what_the_lead_says(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=owner, account_status="in_outreach")
    deal = await make_deal(db_session, acct, stage="negotiation", assigned_to_id=owner, value=50000)
    await make_prospect(db_session, acct, first_name="Wes", last_name="Known", email="wes@shown.example")
    await db_session.commit()
    lead = await _fit_lead(db_session, "wes@shown.example", "shown.example")
    clean = await _fit_lead(db_session, "new@fresh.example", "fresh.example")
    lead.message = "Interested again"
    await db_session.commit()

    items = {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(token))).json()["items"]}
    state = items["wes@shown.example"]["state"]
    assert (state["account_status"], state["account_status_label"], state["owner"], state["sdr"]) == ("in_outreach", "In outreach", "Olive Owner", None)
    assert [(d["id"], d["stage_label"], d["owner"]) for d in state["deals"]] == [(str(deal), "Negotiation", "Olive Owner")] and state["blocker"]["code"] == "live_deal"
    assert items["new@fresh.example"]["state"] is None

    review = (await api.get(f"/api/v2/intake/leads/{lead.id}/review", headers=bearer(token))).json()
    assert review["prospect"]["name"] == "Wes Known" and (review["ae_assigned"], review["sdr_assigned"]) == (True, False) and review["lead"]["message"] == "Interested again"
    assert review["state"]["deals"][0]["value"] == 50000
    plain = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.get(f"/api/v2/intake/leads/{lead.id}/review", headers=bearer(plain))).status_code == 403
    assert (await api.get(f"/api/v2/intake/leads/{clean.id}/review", headers=bearer(token))).json()["state"]["account_id"] is None


async def _tasks(db_session):
    from sqlalchemy import text

    return (await db_session.execute(text("SELECT assigned_to_id, priority, status, title, description, source FROM tasks WHERE source = 'marketing_lead_nudge' ORDER BY created_at, title"))).all()


async def test_mark_duplicate_and_nudge_team_tells_the_ae_and_sdr_notes_the_timeline_and_clears_itself_when_they_act(api, db_session):
    from sqlalchemy import text

    from gtm.modules.intake import nudge

    admin_id, token, _ = await _team(api, db_session)
    ae = await make_user(db_session, role="ae", name="Olive AE")
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=ae, sdr_id=sdr, account_status="in_outreach")
    person = await make_prospect(db_session, acct, first_name="Wes", last_name="Known", email="wes@shown.example")
    await db_session.commit()
    first = await _fit_lead(db_session, "wes@shown.example", "shown.example")
    second = await _fit_lead(db_session, "wes@shown.example", "shown.example")
    body = {"status": "duplicate", "reason": "existing prospect", "nudge": True}
    for lead in (first, second):  # no once-a-day limit: each new lead raises its own nudge
        assert (await api.post(f"/api/v2/intake/leads/{lead.id}/decision", json=body, headers=bearer(token))).status_code == 204
    rows = await _tasks(db_session)
    assert len(rows) == 4 and {r.assigned_to_id for r in rows} == {ae, sdr} and {r.priority for r in rows} == {"high"} and {r.status for r in rows} == {"open"}
    assert "also came in as a marketing lead" in rows[0].title and "Wes Known" in rows[0].title
    notes = (await db_session.execute(text("SELECT content FROM activities WHERE contact_id = :c AND source = 'marketing_lead'"), {"c": person})).all()
    assert len(notes) == 2 and notes[0].content.startswith("Came again as a marketing lead from")
    history = [e.summary for e in await activity.history(db_session, first.id)]
    assert any("2 nudges raised in My Day" in line for line in history)

    # The AE logs a call on the prospect: their nudges close; the SDR's stay open until the SDR acts.
    await db_session.execute(text("INSERT INTO activities (id, contact_id, type, created_by_id, created_at) VALUES (gen_random_uuid(), :c, 'call', :u, now() + interval '1 minute')"), {"c": person, "u": ae})
    await db_session.commit()
    assert await nudge.sweep(db_session, datetime.now(UTC).replace(tzinfo=None)) == 2
    assert {(r.assigned_to_id, r.status) for r in await _tasks(db_session)} == {(ae, "completed"), (sdr, "open")}
    again = await nudge.sweep(db_session, datetime.now(UTC).replace(tzinfo=None))
    assert again == 0


async def test_on_a_do_not_contact_account_the_nudge_goes_to_the_owner_and_whoever_held_it_and_a_test_lead_nudges_nobody(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    holder = await make_user(db_session, role="sdr", name="Hal Holder")
    acct = await make_account(db_session, name="Held Co", domain="held.example", assigned_to_id=owner, account_status="dnd")
    await make_prospect(db_session, acct, first_name="Hana", last_name="Held", email="hana@held.example")
    db_session.add(AccountHoldRecord(id=uuid.uuid4(), company_id=acct, rep_user_id=holder, reason="other", comment="waiting", created_at=datetime(2026, 11, 10)))
    await db_session.commit()
    lead = await _fit_lead(db_session, "hana@held.example", "held.example")
    test_lead = await _fit_lead(db_session, "hana@held.example", "held.example")
    test_lead.is_test = True
    await db_session.commit()
    for one in (lead, test_lead):
        await api.post(f"/api/v2/intake/leads/{one.id}/decision", json={"status": "duplicate", "reason": "existing prospect", "nudge": True}, headers=bearer(token))
    rows = await _tasks(db_session)
    assert {r.assigned_to_id for r in rows} == {owner, holder} and len(rows) == 2 and "do-not-contact or on hold" in rows[0].description


async def test_the_chat_post_says_existing_account_with_its_status_and_tags_the_ae_too(api, db_session, monkeypatch):
    from gtm.integrations import google_chat
    from gtm.modules.intake import follow_up
    from gtm.modules.notifications import settings as notification_settings
    from gtm.modules.notifications.models import ChatSpaceRecord
    from gtm.platform.secrets import seal
    from sqlalchemy import select

    posted: list[str] = []

    async def fake_post(url: str, text_: str) -> None:
        posted.append(text_)

    monkeypatch.setattr(google_chat, "post", fake_post)
    monkeypatch.setattr(google_chat, "allowed_here", lambda url: True)
    admin_id, _, sdr = await _team(api, db_session)
    ae = await make_user(db_session, role="ae", name="Olive AE")
    await make_account(db_session, name="Seen Co", domain="seen.example", assigned_to_id=ae, account_status="cold")
    lead = await _fit_lead(db_session, "p@seen.example", "seen.example")
    new = await _fit_lead(db_session, "p@brandnew2.example", "brandnew2.example")
    person = await db_session.get(follow_up.UserRecord, sdr["us1"])
    ae_row = await db_session.get(follow_up.UserRecord, ae)
    cfg = await automation.load(db_session)
    cfg.chat_post_on = True
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "marketing_leads"))
    space.enabled, space.webhook_sealed = True, seal("https://chat.googleapis.com/v1/spaces/AAA/messages?key=k&token=t")
    (await notification_settings.load(db_session)).chat_user_ids = {person.email.lower(): "users/111", ae_row.email.lower(): "users/222"}
    await db_session.commit()
    assert await follow_up.chat_post(db_session, lead, person, cfg, NOW) == "posted"
    assert "assigned to <users/111>." in posted[-1] and "Existing account (cold), AE <users/222>." in posted[-1]
    assert await follow_up.chat_post(db_session, new, person, cfg, NOW) == "posted" and "Existing account" not in posted[-1]


async def test_the_batched_state_agrees_with_the_single_one_and_does_not_scale_with_the_page(api, db_session):
    from sqlalchemy import event

    owner = await make_user(db_session, role="ae", name="Olive Owner")
    leads = []
    for i in range(50):
        acct = await make_account(db_session, name=f"Co {i}", domain=f"co{i}.example", assigned_to_id=owner if i % 2 else None, account_status="dnd" if i % 5 == 0 else "cold")
        if i % 3 == 0:
            await make_deal(db_session, acct, stage="demo_done", assigned_to_id=owner)
        if i % 4 == 0:
            await make_prospect(db_session, acct, first_name="P", last_name=str(i), email=f"p{i}@co{i}.example")
        leads.append(await _fit_lead(db_session, f"p{i}@co{i}.example", f"co{i}.example"))
    leads.append(await _fit_lead(db_session, "nobody@nowhere.example", "nowhere.example"))
    batched = await account_state.states_for(db_session, leads)
    for lead in leads:
        assert batched[lead.id] == await account_state.of_lead(db_session, lead)  # one code path: the same answer, blocker included
        assert batched[lead.id].blocker() == (await account_state.of_lead(db_session, lead)).blocker()

    counts = []
    for size in (5, 50):
        seen: list[str] = []
        engine = db_session.sync_session.get_bind()
        def listener(conn, cursor, statement, *a, seen=seen):
            seen.append(statement)

        event.listen(engine, "before_cursor_execute", listener)
        try:
            await account_state.states_for(db_session, leads[:size])
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        counts.append(len(seen))
    assert counts[1] <= counts[0] + 2 and counts[1] <= 12  # a handful of set-based queries, however long the page


async def test_only_a_lead_approver_gets_the_account_state_on_the_inbox_rows(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=owner, account_status="in_outreach")
    await make_deal(db_session, acct, stage="negotiation", assigned_to_id=owner, value=50000)
    await _fit_lead(db_session, "wes@shown.example", "shown.example")
    plain = token_for(await make_user(db_session, role="ae"), "ae")
    as_admin = (await api.get("/api/v2/intake/leads", headers=bearer(token))).json()["items"][0]
    as_plain = (await api.get("/api/v2/intake/leads", headers=bearer(plain))).json()
    assert as_admin["state"]["deals"][0]["value"] == 50000
    assert as_plain["can_approve"] is False and as_plain["items"][0].get("state") is None
    assert "50000" not in str(as_plain) and "Olive Owner" in str(as_plain)  # today's plain chip still names the account's owner; no deal, value, hold or campaign


async def test_the_could_not_be_checked_line_is_written_once_per_lead_not_on_every_pass(api, db_session, monkeypatch):
    admin_id, _, _ = await _team(api, db_session)
    lead = await _fit_lead(db_session, "x@broken.example", "broken.example")

    async def broken(session, one):
        raise RuntimeError("lookup down")

    monkeypatch.setattr(account_state, "of_lead", broken)
    for _ in range(3):
        out, _, events = await _settle(db_session, lead)
        assert out == "held"
    assert len([e for e in events if e.detail.get("held") == "unchecked"]) == 1


async def test_my_nudges_lists_only_my_open_ones_for_the_review_and_send_alert(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    ae = await make_user(db_session, role="ae", name="Olive AE")
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=ae, sdr_id=sdr)
    person = await make_prospect(db_session, acct, first_name="Wes", last_name="Known", email="wes@shown.example")
    await db_session.commit()
    lead = await _fit_lead(db_session, "wes@shown.example", "shown.example")
    await api.post(f"/api/v2/intake/leads/{lead.id}/decision", json={"status": "duplicate", "reason": "existing prospect", "nudge": True}, headers=bearer(token))
    mine = (await api.get("/api/v2/intake/nudges", headers=bearer(token_for(ae, "ae")))).json()["nudges"]
    assert len(mine) == 1 and mine[0]["prospect_id"] == str(person) and mine[0]["account_id"] == str(acct) and mine[0]["lead_email"] == "wes@shown.example"
    assert "also came in as a marketing lead" in mine[0]["title"]
    assert (await api.get("/api/v2/intake/nudges", headers=bearer(token))).json()["nudges"] == []  # someone it was not raised for sees none


async def test_an_alias_domain_or_a_subdomain_finds_the_account_and_the_review_shows_the_last_touch(api, db_session):
    from sqlalchemy import text

    from gtm.modules.intake import domain_match

    admin_id, token, _ = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    acct = await make_account(db_session, name="Dayforce", domain="dayforce.example", additional_domains=__import__("json").dumps(["ceridian.example"]), assigned_to_id=owner)
    person = await make_prospect(db_session, acct, first_name="Wes", last_name="Known", email="wes@dayforce.example")
    await db_session.execute(text("INSERT INTO activities (id, contact_id, type, created_by_id, created_at) VALUES (gen_random_uuid(), :c, 'call', :u, now() - interval '3 days')"), {"c": person, "u": owner})
    await db_session.commit()
    assert domain_match.parents("mail.eu.acme.com") == ["eu.acme.com", "acme.com"] and domain_match.parents("acme.co.uk") == [] and domain_match.parents("acme.com") == []
    found = await domain_match.find(db_session, {"ceridian.example", "mail.dayforce.example", "dayforce.example", "other.example"})
    assert {d: a.id for d, a in found.items()} == {"ceridian.example": acct, "mail.dayforce.example": acct, "dayforce.example": acct}
    alias_lead = await _fit_lead(db_session, "new@ceridian.example", "ceridian.example")
    sub_lead = await _fit_lead(db_session, "wes@dayforce.example", "mail.dayforce.example")
    items = {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(token))).json()["items"]}
    assert items["new@ceridian.example"]["account"]["name"] == "Dayforce" and items["new@ceridian.example"]["account"]["owner"] == "Olive Owner"
    assert items["new@ceridian.example"]["state"]["blocker"]["code"] == "owned" and items["wes@dayforce.example"]["account"]["name"] == "Dayforce"
    out, lead, events = await _settle(db_session, alias_lead)
    assert out == "held" and lead.status == "pending"  # the auto-accept guard sees the real account behind an alias
    review = (await api.get(f"/api/v2/intake/leads/{sub_lead.id}/review", headers=bearer(token))).json()
    assert (review["last_touch_kind"], review["last_touch_by"]) == ("call", "Olive Owner") and review["last_touch_at"]
