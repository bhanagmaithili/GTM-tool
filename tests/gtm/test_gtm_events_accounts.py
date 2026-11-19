"""An event's account list (Events P2): the import with its dry run, matching with no duplicates, groups, owners, the unowned alert, sequences, booth meetings."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import func, select, text, update

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.alerts.engine import due_alerts
from gtm.modules.deals.models import DealRecord
from gtm.modules.dealcycle import meetings as deal_meetings
from gtm.modules.events.accounts_models import EventAccountRecord, EventBoothSlotRecord, EventImportRecord, EventSequenceRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.meetings import vocabulary as meeting_vocabulary
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_sequences import CALL, live

NOW = utc_now_naive().replace(microsecond=0)


async def make_event(session, *, days: int = 10, name: str = "CCO Summit London") -> uuid.UUID:
    start = (NOW + timedelta(days=days)).date()
    return await insert_row(session, "events", name=name, date_start=start, date_end=start + timedelta(days=2), edition_year=start.year, beacon_attending=True, beacon_people=[], pre_alerts_sent=[], created_at=NOW, updated_at=NOW)


async def who(session, role: str = "admin", name: str = "Pat"):
    user = await make_user(session, role=role, name=name)
    return user, bearer(token_for(user, role))


async def approve_all(session) -> None:
    """An import now waits for review; these older tests are about the list itself, so they approve what they imported (the review rules have their own tests)."""
    await session.execute(update(EventAccountRecord).values(review_state="approved"))
    await session.commit()


async def accounts_count(session) -> int:
    return await session.scalar(select(func.count()).select_from(AccountRecord))


async def deals_count(session) -> int:
    return await session.scalar(select(func.count()).select_from(DealRecord))


SHEET = "Company,Website\nAcme Corp,https://www.acme.com\nGlobex,globex.io\nClari,\nNew Co,newco.dev\nAcme Corp,acme.com\n,\n"


async def scene(session):
    ae, sdr = await make_user(session, role="ae", name="Ada"), await make_user(session, role="sdr", name="Sam")
    acme = await make_account(session, name="Acme Corp", domain="acme.com", assigned_to_id=ae, sdr_id=sdr)
    globex = await make_account(session, name="Globex", domain="globex.io")
    clarivate = await make_account(session, name="Clarivate", domain="clarivate.com", assigned_to_id=ae)
    return ae, sdr, acme, globex, clarivate


async def test_the_dry_run_reads_and_writes_nothing_and_never_makes_an_account(api, db_session):
    _, token = await who(db_session)
    ae, sdr, acme, globex, clarivate = await scene(db_session)
    event = await make_event(db_session)
    before = await accounts_count(db_session)
    res = await api.post(f"/api/v2/events/{event}/accounts/import/preview", json={"csv": SHEET}, headers=token)
    assert res.status_code == 200, res.text
    body = res.json()
    lines = {line["row"]: line for line in body["lines"]}
    assert lines[1]["match_kind"] == "domain" and lines[1]["account_id"] == str(acme)  # www. and the scheme are ignored
    assert lines[2]["match_kind"] == "domain" and lines[2]["account_id"] == str(globex)
    assert lines[3]["outcome"] == "suggest" and lines[3]["account_id"] is None and lines[3]["suggested_id"] == str(clarivate)  # Clari is only a suggestion
    assert lines[4]["outcome"] == "none" and lines[4]["match_kind"] == "none"
    assert lines[5]["outcome"] == "repeat_in_file"
    assert body["will_add"] == 4 and body["matched"] == 2 and body["suggested"] == 1 and body["unmatched"] == 2 and body["accounts_created"] == 0
    assert lines[1]["ae"]["id"] == str(ae) and lines[1]["sdr"]["id"] == str(sdr) and body["unowned"] == 3
    assert await accounts_count(db_session) == before
    assert await db_session.scalar(select(func.count()).select_from(EventAccountRecord)) == 0
    assert await db_session.scalar(select(func.count()).select_from(EventImportRecord)) == 0


async def test_commit_adds_the_rows_once_and_owners_default_from_the_account(api, db_session):
    _, token = await who(db_session)
    ae, sdr, acme, globex, clarivate = await scene(db_session)
    event = await make_event(db_session)
    before = await accounts_count(db_session)
    done = await api.post(f"/api/v2/events/{event}/accounts/import", json={"csv": SHEET, "filename": "past.csv"}, headers=token)
    await approve_all(db_session)
    assert done.status_code == 201 and done.json()["added"] == 4 and done.json()["accounts_created"] == 0
    assert await accounts_count(db_session) == before  # no duplicates, no new accounts
    rows = (await db_session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event))).all()
    by_account = {r.account_id: r for r in rows if r.account_id}
    assert by_account[acme].owner_ae_id == ae and by_account[acme].owner_sdr_id == sdr and by_account[acme].workspace == "sales"
    raw = [r for r in rows if not r.account_id]
    assert {r.raw_name for r in raw} == {"Clari", "New Co"} and {r.match_kind for r in raw} == {"near", "none"}
    again = (await api.post(f"/api/v2/events/{event}/accounts/import/preview", json={"csv": SHEET}, headers=token)).json()
    assert again["will_add"] == 0 and again["already_on_event"] == 5  # the same list twice adds nothing
    listed = (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()
    assert listed["total"] == 4 and listed["unowned"] == 3
    assert next(i for i in listed["items"] if i["name"] == "Clari")["suggested_name"] == "Clarivate"


async def test_a_person_can_link_a_raw_row_and_it_takes_that_accounts_owners(api, db_session):
    _, token = await who(db_session)
    ae, _, _, _, clarivate = await scene(db_session)
    event = await make_event(db_session)
    await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "Clari", "domain": ""}]}, headers=token)
    row = (await db_session.scalars(select(EventAccountRecord))).one()
    assert (await api.put(f"/api/v2/events/{event}/accounts/{row.id}/match", json={"account_id": str(clarivate)}, headers=token)).status_code == 204
    await db_session.refresh(row)
    assert row.account_id == clarivate and row.match_kind == "manual" and row.owner_ae_id == ae


async def test_a_chosen_link_in_the_import_is_the_only_way_a_near_match_is_linked(api, db_session):
    _, token = await who(db_session)
    _, _, _, _, clarivate = await scene(db_session)
    event = await make_event(db_session)
    body = {"rows": [{"company": "Clari", "domain": ""}], "links": {"1": str(clarivate)}}
    preview = (await api.post(f"/api/v2/events/{event}/accounts/import/preview", json=body, headers=token)).json()
    assert preview["lines"][0]["match_kind"] == "manual" and preview["lines"][0]["account_id"] == str(clarivate)


async def test_groups_come_from_the_crm_and_an_open_deal_never_gets_a_second_deal(api, db_session):
    _, token = await who(db_session)
    ae = await make_user(db_session, role="ae", name="Ada")
    new = await make_account(db_session, name="Fresh Co", domain="fresh.co")
    worked = await make_account(db_session, name="Worked Co", domain="worked.co", assigned_to_id=ae)
    await make_prospect(db_session, worked, first_name="Wes")
    active = await make_account(db_session, name="Active Co", domain="active.co", assigned_to_id=ae)
    await make_deal(db_session, active, name="Active Co - Beacon", stage="demo_done", assigned_to_id=ae)
    customer = await make_account(db_session, name="Client Co", domain="client.co")
    await make_deal(db_session, customer, name="Client Co - Beacon", stage="closed_won")
    event = await make_event(db_session)
    deals_before = await deals_count(db_session)
    rows = [{"company": n, "domain": d} for n, d in (("Fresh Co", "fresh.co"), ("Worked Co", "worked.co"), ("Active Co", "active.co"), ("Client Co", "client.co"), ("Unknown", "unknown.dev"))]
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": rows}, headers=token)).status_code == 201
    await approve_all(db_session)
    listed = (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()
    group = {i["name"]: i for i in listed["items"]}
    assert [group[n]["group"] for n in ("Fresh Co", "Worked Co", "Active Co", "Client Co", "Unknown")] == ["new_to_beacon", "already_prospected", "active_deal", "existing_customer", "new_to_beacon"]
    assert group["Active Co"]["deal_stage"] == "demo_done" and group["Active Co"]["deal_owner"]["id"] == str(ae) and group["Active Co"]["deal_id"]
    assert listed["by_group"]["existing_customer"] == 1 and (await api.get(f"/api/v2/events/{event}/accounts?group=active_deal", headers=token)).json()["items"][0]["name"] == "Active Co"
    assert await deals_count(db_session) == deals_before and new  # listing and importing never make a deal
    # The group follows the CRM: close the deal and it is only prospected.
    await db_session.execute(text("UPDATE deals SET stage = 'closed_lost' WHERE company_id = :c"), {"c": active})
    group = {i["name"]: i for i in (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()["items"]}
    assert group["Active Co"]["group"] == "already_prospected"


async def test_a_list_of_companies_that_should_be_there_goes_in_its_own_group_and_owners_change_for_the_event_only(api, db_session):
    _, token = await who(db_session)
    ae, sdr, acme, *_ = await scene(db_session)
    event = await make_event(db_session)
    await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "Acme Corp", "domain": "acme.com"}], "not_attending": True}, headers=token)
    await approve_all(db_session)
    item = (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()["items"][0]
    assert item["group"] == "not_attending_but_should" and item["crm_group"] == "new_to_beacon" and item["attending"] is False
    other = await make_user(db_session, role="ae", name="Olga")
    assert (await api.put(f"/api/v2/events/{event}/accounts/{item['id']}/owners", json={"set_ae": True, "ae_id": str(other)}, headers=token)).status_code == 204
    item = (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()["items"][0]
    assert item["ae"]["id"] == str(other) and item["owner_set_here"] is True
    assert (await db_session.get(AccountRecord, acme)).assigned_to_id == ae  # the account's own AE is untouched


async def test_the_unowned_alert_fires_within_the_weeks_setting_and_stops_when_owned(api, db_session):
    admin, token = await who(db_session)
    going = await make_user(db_session, role="ae", name="Going")
    soon, later = await make_event(db_session, days=20, name="Soon"), await make_event(db_session, days=60, name="Later")
    await db_session.execute(text("UPDATE events SET beacon_people = ARRAY[CAST(:u AS uuid)]"), {"u": str(going)})
    for event in (soon, later):
        await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "Nobody Inc", "domain": "nobody.dev"}]}, headers=token)
    await approve_all(db_session)
    assert (await api.put("/api/v2/alerts/rules/event_accounts_unowned", json={"enabled": True, "settings": {"notify": []}}, headers=token)).status_code == 200

    def mine(alerts):
        return [a for a in alerts if a.kind == "event_accounts_unowned"]

    # Four weeks is the default, set in event settings: 20 days is inside, 60 is not.
    first = mine(await due_alerts(db_session, now=NOW))
    assert {a.user_id for a in first} == {going} and len(first) == 1 and first[0].title.startswith("Soon") and "Later" not in first[0].title
    assert first[0].payload["url"] == f"/events/{soon}?tab=accounts"  # the real event page route (App.tsx: events/:id), on its Accounts tab
    assert (await api.put("/api/v2/events/settings/accounts", json={"unowned_alert_weeks": 12, "unconfirmed_meetings_days": 2}, headers=token)).status_code == 200
    assert len(mine(await due_alerts(db_session, now=NOW))) == 2
    # Give the company an owner: nothing left to say.
    await db_session.execute(text("UPDATE event_accounts SET owner_ae_id = :u"), {"u": going})
    assert mine(await due_alerts(db_session, now=NOW)) == [] and admin


async def test_a_sequence_from_the_event_page_needs_a_reviewed_one_and_tags_the_enrollment(api, db_session):
    rep, token = await who(db_session, "admin", "Rep")
    acme = await make_account(db_session, name="Acme Corp", domain="acme.com", assigned_to_id=rep)
    person = await make_prospect(db_session, acme, first_name="Pia", email="pia@acme.com", phone="+14155550101")
    event = await make_event(db_session)
    await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "Acme Corp", "domain": "acme.com"}]}, headers=token)
    await approve_all(db_session)
    sequence = await live(api, token, [CALL])
    body = {"sequence_id": sequence, "group": "already_prospected"}
    refused = await api.post(f"/api/v2/events/{event}/sequences", json={**body, "group": "existing_customer"}, headers=token)
    assert refused.status_code == 422  # nobody in that group
    started = await api.post(f"/api/v2/events/{event}/sequences", json=body, headers=token)
    assert started.status_code == 201, started.text
    assert started.json()["people"] == 1 and started.json()["enrolled"] + started.json()["queued"] + len(started.json()["left_out"]) == 1
    enrollment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))).first()
    assert enrollment is not None and enrollment.event_id == event and started.json()["enrolled"] + started.json()["queued"] == 1
    record = (await db_session.scalars(select(EventSequenceRecord))).one()
    assert record.group_key == "already_prospected" and record.event_id == event
    listed = (await api.get(f"/api/v2/events/{event}/sequences", headers=token)).json()
    assert listed[0]["sequence_name"] == "Outbound"
    # A sequence that sends on its own is not offered.
    await db_session.execute(text("UPDATE sequences SET reviewed = false WHERE id = :s"), {"s": sequence})
    assert (await api.post(f"/api/v2/events/{event}/sequences", json=body, headers=token)).status_code == 422


async def test_event_meeting_is_a_meeting_type_and_a_booth_meeting_never_makes_a_deal_but_a_demo_does(db_session):
    assert "event_meeting" in {o.value for o in meeting_vocabulary.TYPES}
    ae = await make_user(db_session, role="ae", name="Ada")
    account = await make_account(db_session, name="Booth Co", domain="boothco.com", assigned_to_id=ae)
    await db_session.commit()

    def row(kind):
        return SimpleNamespace(id=uuid.uuid4(), deal_id=None, company_id=account, title="Booth visit", meeting_type=kind)

    before = await deals_count(db_session)
    assert await deal_meetings._deal_for(db_session, row("event_meeting"), [], NOW) is None
    assert await deal_meetings._deal_for(db_session, row("Event_Meeting "), [], NOW) is None
    assert await deals_count(db_session) == before  # a booth meeting made no deal
    made = await deal_meetings._deal_for(db_session, row("demo"), [], NOW)
    assert made is not None and made.stage == "demo_scheduled" and await deals_count(db_session) == before + 1  # a demo does, as before
    # With a deal already open, a booth meeting links to it and still makes nothing.
    assert (await deal_meetings._deal_for(db_session, row("event_meeting"), [], NOW)).id == made.id and await deals_count(db_session) == before + 1


async def test_the_booth_schedule_books_event_meetings_and_lists_unconfirmed_ones_two_days_out(api, db_session):
    host, token = await who(db_session, "admin", "Host")
    acme = await make_account(db_session, name="Acme Corp", domain="acme.com")
    far, near = await make_event(db_session, days=10, name="Far"), await make_event(db_session, days=1, name="Near")
    deals_before = await deals_count(db_session)
    for event in (far, near):
        start = datetime(2026, 12, 1, 10, 0)
        res = await api.post(f"/api/v2/events/{event}/booth", json={"starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat(), "host_user_id": str(host)}, headers=token)
        assert res.status_code == 201, res.text
        slot = res.json()["items"][0]
        assert slot["open"] is True and slot["host"]["id"] == str(host)
        booked = await api.post(f"/api/v2/events/{event}/booth/{slot['id']}/book", json={"account_id": str(acme)}, headers=token)
        assert booked.status_code == 200 and booked.json()["items"][0]["meeting_title"] == "Booth meeting: Acme Corp"
    meeting = (await db_session.execute(text("SELECT meeting_type, event_id, company_id, deal_id FROM meetings"))).all()
    assert {m.meeting_type for m in meeting} == {"event_meeting"} and {m.event_id for m in meeting} == {far, near} and {m.deal_id for m in meeting} == {None}
    assert await deals_count(db_session) == deals_before
    assert (await api.get(f"/api/v2/events/{far}/booth/unconfirmed", headers=token)).json() == []  # ten days out: too early
    pending = (await api.get(f"/api/v2/events/{near}/booth/unconfirmed", headers=token)).json()
    assert len(pending) == 1
    assert (await api.post(f"/api/v2/events/{near}/booth/{pending[0]['id']}/confirm", headers=token)).status_code == 204
    assert (await api.get(f"/api/v2/events/{near}/booth/unconfirmed", headers=token)).json() == []
    # A booked time can't be deleted from under its meeting; an open one can.
    assert (await api.delete(f"/api/v2/events/{near}/booth/{pending[0]['id']}", headers=token)).status_code == 409
    start = datetime(2026, 12, 1, 11, 0)
    open_slot = (await api.post(f"/api/v2/events/{near}/booth", json={"starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat()}, headers=token)).json()["items"][-1]
    assert (await api.delete(f"/api/v2/events/{near}/booth/{open_slot['id']}", headers=token)).status_code == 204
    assert await db_session.scalar(select(func.count()).select_from(EventBoothSlotRecord)) == 2


async def test_booking_an_existing_demo_keeps_its_type(api, db_session):
    host, token = await who(db_session)
    event = await make_event(db_session, days=1)
    start = datetime(2026, 12, 1, 10, 0)
    slot = (await api.post(f"/api/v2/events/{event}/booth", json={"starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat()}, headers=token)).json()["items"][0]
    demo = await insert_row(db_session, "meetings", title="Demo", scheduled_at=start, status="scheduled", meeting_type="demo", is_internal=False, manually_linked=False, created_at=NOW, updated_at=NOW)
    assert (await api.post(f"/api/v2/events/{event}/booth/{slot['id']}/book", json={"meeting_id": str(demo)}, headers=token)).status_code == 200
    kind = (await db_session.execute(text("SELECT meeting_type, event_id FROM meetings WHERE id = :i"), {"i": demo})).one()
    assert kind.meeting_type == "demo" and kind.event_id == event and host


async def test_changing_the_list_needs_the_event_accounts_permission_but_reading_does_not(api, db_session):
    reader = await make_user(db_session, role="sdr", name="Outside")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'manage_event_accounts', false)"), {"u": reader})
    token = bearer(token_for(reader, "sdr"))
    event = await make_event(db_session)
    assert (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).status_code == 200
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "X", "domain": "x.dev"}]}, headers=token)).status_code == 403
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "X", "domain": "x.dev"}]}, headers=rep)).status_code == 403  # reps do not import lists
    marketing = bearer(token_for(await make_user(db_session, role="marketing", name="Mia"), "marketing"))
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "X", "domain": "x.dev"}]}, headers=marketing)).status_code == 201
    assert date.today() and EventRecord


async def test_the_do_not_contact_list_is_applied_first_and_reported_in_the_preview(api, db_session):
    _, token = await who(db_session)
    ae, sdr, acme, globex, clarivate = await scene(db_session)
    event = await make_event(db_session)
    sheet = "Company,Website\nAcme Corp,https://www.acme.com\nAcme Again,\nGlobex,globex.io\nSomebody,blocked.org\nNew Co,newco.dev\n"
    body = {"csv": sheet, "do_not_contact_text": "domain\nacme.com, blocked.org\nsomeone@globex.io", "do_not_contact": ["Other.dev"]}
    preview = (await api.post(f"/api/v2/events/{event}/accounts/import/preview", json=body, headers=token)).json()
    outcomes = {line["row"]: line["outcome"] for line in preview["lines"]}
    assert outcomes[1] == "do_not_contact" and outcomes[4] == "do_not_contact"  # by the row's own domain
    assert outcomes[2] == "do_not_contact"  # no domain on the row, but its name matches an account whose domain is on the list
    assert outcomes[3] == "match" and outcomes[5] == "none"  # an email names a person, so it leaves no company out
    assert preview["excluded_do_not_contact"] == 3 and preview["do_not_contact_emails_not_applied"] == 1 and preview["will_add"] == 2
    done = await api.post(f"/api/v2/events/{event}/accounts/import", json=body, headers=token)
    await approve_all(db_session)
    assert done.json()["added"] == 2
    names = {i["name"] for i in (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()["items"]}
    assert names == {"Globex", "New Co"}


async def test_reps_view_nominate_and_enrol_their_own_accounts_but_marketing_runs_the_list(api, db_session):
    ada, ada_token = await who(db_session, "ae", "Ada")
    sam, sam_token = await who(db_session, "sdr", "Sam")
    _, mkt = await who(db_session, "marketing", "Mia")
    mine = await make_account(db_session, name="Acme Corp", domain="acme.com", assigned_to_id=ada)
    theirs = await make_account(db_session, name="Globex", domain="globex.io", assigned_to_id=sam)
    await make_prospect(db_session, mine, first_name="Pia", email="pia@acme.com", phone="+14155550101")
    await make_prospect(db_session, theirs, first_name="Gus", email="gus@globex.io", phone="+14155550102")
    event = await make_event(db_session)
    rows = [{"company": "Acme Corp", "domain": "acme.com"}, {"company": "Globex", "domain": "globex.io"}]
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": rows}, headers=mkt)).status_code == 201
    await approve_all(db_session)
    base = f"/api/v2/events/{event}"
    listed = (await api.get(f"{base}/accounts", headers=ada_token)).json()
    assert listed["can_edit"] is False and listed["total"] == 2
    by_name = {i["name"]: i["id"] for i in listed["items"]}
    # Marketing-only: owner assign, booth edit, group-bulk start, match, from-sweep.
    assert (await api.put(f"{base}/accounts/{by_name['Acme Corp']}/owners", json={"set_ae": True, "ae_id": str(sam)}, headers=ada_token)).status_code == 403
    assert (await api.post(f"{base}/booth", json={"starts_at": NOW.isoformat(), "ends_at": (NOW + timedelta(hours=1)).isoformat()}, headers=ada_token)).status_code == 403
    _, admin_token = await who(db_session, "admin", "Sequencer")
    sequence = await live(api, admin_token, [CALL])  # a sales sequence is made by Sales; marketing only starts it for an event's accounts
    group = {"sequence_id": sequence, "group": "already_prospected"}
    assert (await api.post(f"{base}/sequences", json=group, headers=ada_token)).status_code == 403
    assert (await api.put(f"{base}/accounts/{by_name['Acme Corp']}/owners", json={"set_ae": True, "ae_id": str(ada)}, headers=mkt)).status_code == 204
    # Own accounts, through the normal reviewed enrol path.
    own = {**group, "account_ids": [by_name["Acme Corp"]]}
    assert (await api.post(f"{base}/sequences/mine", json=own, headers=ada_token)).status_code == 201
    other = {**group, "account_ids": [by_name["Globex"]]}
    assert (await api.post(f"{base}/sequences/mine", json=other, headers=ada_token)).status_code == 403  # another rep's account
    assert (await api.post(f"{base}/sequences/mine", json={**group, "account_ids": []}, headers=ada_token)).status_code == 403  # naming none is bulk
    assert (await api.post(f"{base}/sequences/mine", json={**group, "account_ids": [by_name["Globex"]]}, headers=sam_token)).status_code == 201
    # Marketing may use the group-bulk start and the own path alike.
    assert (await api.post(f"{base}/sequences/mine", json=other, headers=mkt)).status_code in (201, 422)
