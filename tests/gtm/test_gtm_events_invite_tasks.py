"""Events E1: an event Start gives an active-deal account's owner a personal-invite task instead of enrolment (only with the event tasks switch on), and
a booth meeting is the event's own: on the booth schedule, no deal, tagged to the event on the account timeline, counted per event. Sends nothing."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select, text

from gtm.modules.events import config
from gtm.modules.deals.models import DealRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import make_account, make_deal, make_prospect
from tests.gtm.test_gtm_events_accounts import NOW, approve_all, deals_count, make_event, who
from tests.gtm.test_gtm_sequences import CALL, live

TITLE = "CCO Summit London: personally invite Deal Co"


async def stage(api, db_session, *, switch: bool):
    rep, token = await who(db_session, "admin", "Rep")
    owner, _ = await who(db_session, "ae", "Dee")
    deal_co = await make_account(db_session, name="Deal Co", domain="dealco.com", assigned_to_id=owner)
    plain = await make_account(db_session, name="Plain Co", domain="plainco.com", assigned_to_id=rep)
    deal = await make_deal(db_session, deal_co, stage="demo_scheduled", assigned_to_id=owner)
    dana = await make_prospect(db_session, deal_co, first_name="Dana", title="VP Sales", email="dana@dealco.com", phone="+14155550131")
    pia = await make_prospect(db_session, plain, first_name="Pia", title="VP Sales", email="pia@plainco.com", phone="+14155550132")
    await config.save(db_session, rep, approval_chain=None, tasks_enabled=switch, now=NOW)
    event = await make_event(db_session)
    rows = [{"company": "Deal Co", "domain": "dealco.com"}, {"company": "Plain Co", "domain": "plainco.com"}]
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": rows}, headers=token)).status_code == 201
    await approve_all(db_session)
    sequence = await live(api, token, [CALL])
    return token, owner, deal, dana, pia, event, sequence


async def invite_tasks(db_session):
    return (await db_session.execute(select(task_table.c.title, task_table.c.assigned_to_id, task_table.c.status, task_table.c.entity_type, task_table.c.system_key).where(task_table.c.system_key.like("event_invite:%")))).all()


async def enrolled(db_session, person):
    return (await db_session.scalars(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == person))).first() is not None


async def test_with_the_switch_on_an_active_deal_account_gets_a_task_for_the_deal_owner_and_no_enrolment(api, db_session):
    token, owner, deal, dana, pia, event, sequence = await stage(api, db_session, switch=True)
    base = f"/api/v2/events/{event}/sequences"
    body = {"sequence_id": sequence, "group": "active_deal"}
    before = await db_session.scalar(select(func.count()).select_from(task_table))
    preview = (await api.post(f"{base}/preview", json=body, headers=token)).json()
    assert preview["counts"]["invites"] == 1 and preview["counts"]["will_start"] == 0 and preview["people"] == []
    assert [(i["account_name"], i["owner"]["name"], i["task_made"]) for i in preview["invites"]] == [("Deal Co", "Dee", True)]
    assert await db_session.scalar(select(func.count()).select_from(task_table)) == before  # a preview writes nothing
    started = await api.post(base, json=body, headers=token)
    assert started.status_code == 201, started.text
    assert [(i["account_name"], i["task_made"]) for i in started.json()["invites"]] == [("Deal Co", True)] and started.json()["enrolled"] == 0
    tasks = await invite_tasks(db_session)
    assert [(t.title, t.assigned_to_id, t.status, t.entity_type) for t in tasks] == [(TITLE, owner, "open", "event")]
    assert not await enrolled(db_session, dana)
    # A second Start makes no second task, and the preview says so.
    again = (await api.post(f"{base}/preview", json=body, headers=token)).json()
    assert [i["task_made"] for i in again["invites"]] == [False]
    second = await api.post(base, json=body, headers=token)
    assert [i["task_made"] for i in second.json()["invites"]] == [False]
    assert len(await invite_tasks(db_session)) == 1
    # Completing it (or having it) closes nothing: the deal is as it was.
    await db_session.execute(task_table.update().where(task_table.c.system_key.like("event_invite:%")).values(status="completed"))
    await db_session.commit()
    third = await api.post(base, json=body, headers=token)
    assert [i["task_made"] for i in third.json()["invites"]] == [False] and len(await invite_tasks(db_session)) == 1
    assert (await db_session.get(DealRecord, deal)).stage == "demo_scheduled"
    # Accounts without a deal are enrolled as before.
    plain = await api.post(base, json={"sequence_id": sequence, "group": "already_prospected"}, headers=token)
    assert plain.status_code == 201 and plain.json()["invites"] == [] and await enrolled(db_session, pia)


async def test_with_the_switch_off_no_task_is_made_and_the_account_is_judged_as_before(api, db_session):
    token, owner, deal, dana, pia, event, sequence = await stage(api, db_session, switch=False)
    base = f"/api/v2/events/{event}/sequences"
    body = {"sequence_id": sequence, "group": "active_deal"}
    preview = (await api.post(f"{base}/preview", json=body, headers=token)).json()
    assert preview["invites"] == [] and preview["counts"]["invites"] == 0
    started = await api.post(base, json=body, headers=token)
    assert started.status_code == 201 and started.json()["invites"] == []
    assert await invite_tasks(db_session) == []


async def test_a_booth_meeting_is_on_the_schedule_makes_no_deal_is_tagged_to_the_event_and_counted(api, db_session):
    host, token = await who(db_session, "admin", "Host")
    acme = await make_account(db_session, name="Acme Corp", domain="acme.com")
    event, other = await make_event(db_session, name="CCO Summit London"), await make_event(db_session, name="Other Show")
    deals_before = await deals_count(db_session)
    start = datetime(2026, 12, 1, 10, 0)
    slot = (await api.post(f"/api/v2/events/{event}/booth", json={"starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat(), "host_user_id": str(host)}, headers=token)).json()["items"][0]
    assert (await api.get(f"/api/v2/events/{event}/booth", headers=token)).json()["meetings"] == 0
    booked = (await api.post(f"/api/v2/events/{event}/booth/{slot['id']}/book", json={"account_id": str(acme)}, headers=token)).json()
    assert [(i["account_name"], i["meeting_title"], i["open"]) for i in booked["items"]] == [("Acme Corp", "Booth meeting: Acme Corp", False)]
    assert booked["meetings"] == 1
    assert (await api.get(f"/api/v2/events/{other}/booth", headers=token)).json()["meetings"] == 0  # counted per event
    assert await deals_count(db_session) == deals_before
    meeting = (await db_session.execute(text("SELECT meeting_type, event_id, deal_id FROM meetings"))).one()
    assert (meeting.meeting_type, meeting.event_id, meeting.deal_id) == ("event_meeting", event, None)
    timeline = (await api.get(f"/api/v2/timeline/accounts/{acme}", headers=token)).json()["items"]
    mine = [i for i in timeline if i["kind"] == "meeting"]
    assert len(mine) == 1 and mine[0]["details"]["meeting_type"] == "event_meeting"
    assert mine[0]["details"]["event_id"] == str(event) and mine[0]["details"]["event_name"] == "CCO Summit London"
