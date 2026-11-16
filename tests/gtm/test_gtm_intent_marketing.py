"""Marketing engagement as intent signals: off by default, once per event_id, a strong one flags a watched account, nothing alerts."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord, IntentWatchRecord
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/intent/marketing-signals"


async def _sender(api, admin: str) -> dict:
    made = await api.post("/api/v2/intake/keys", json={"name": "Marketing", "channel": "other:Website"}, headers=bearer(admin))
    return {"X-Beacon-Key": made.json()["key"]}


def _event(event_id: str, **fields) -> dict:
    return {"event_id": event_id, "type": "lead_form_filled", "company": {"domain": "acme.com"}, **fields}


async def test_off_by_default_stores_nothing(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sent = await api.post(URL, json={"events": [_event("e1")]}, headers=await _sender(api, admin))
    assert sent.status_code == 202 and sent.json()["disabled"] is True
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0
    assert (await api.post(URL, json={"events": [_event("e1")]})).status_code == 401


async def test_once_per_event_flags_strong_only_and_creates_no_alert(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    send = await _sender(api, admin)
    saved = await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    assert saved.status_code == 200 and saved.json()["settings"]["marketing_signals_enabled"] is True
    db_session.add(IntentWatchRecord(domain="acme.com", company_name="Acme", segment="warm", sweep_state={}))
    await db_session.commit()

    weak = await api.post(URL, json={"events": [_event("ad-1", type="ad_engagement", source="linkedin_ads", campaign="Q4")]}, headers=send)
    assert weak.json()["stored"] == 1 and weak.json()["flagged"] == 0
    strong = await api.post(URL, json={"events": [_event("f-1", asset="Demo form", campaign="Q4"), _event("f-1"), _event("p-1", company={"domain": "nobody.io"}, type="high_intent_page_visit", url="https://beacon.li/pricing")]}, headers=send)
    body = strong.json()
    assert (body["received"], body["stored"], body["duplicates"], body["flagged"], body["unmatched"]) == (3, 2, 1, 1, 1)

    db_session.expire_all()
    watch = await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "acme.com"))
    assert watch.trigger_reason == "marketing_engagement"
    page = await db_session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "p-1"))
    assert (page.strength, page.triage) == ("strong", "unmatched")
    assert await db_session.scalar(select(func.count()).select_from(IntentAlertRecord)) == 0

    listed = await api.get(f"{URL}?workspace=sales&domain=acme.com", headers=bearer(admin))
    assert {row["event_id"] for row in listed.json()} == {"ad-1", "f-1"}
    assert await api.get(f"{URL}?workspace=partner", headers=bearer(admin)) is not None


async def test_flat_utm_names_win_over_nested(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    send = await _sender(api, admin)
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    sent = await api.post(URL, json={"events": [_event("u-1", utm={"source": "old", "medium": "paid"}, utm_source="linkedin", utm_term="cpq", landing_page_url="https://beacon.li/x")]}, headers=send)
    assert sent.json()["stored"] == 1
    row = (await api.get(f"{URL}?domain=acme.com", headers=bearer(admin))).json()[0]
    assert row["utm"] == {"utm_source": "linkedin", "utm_medium": "paid", "utm_term": "cpq"} and row["landing_page_url"] == "https://beacon.li/x"


async def test_a_logged_reply_becomes_one_signal_and_is_off_with_the_switch(api, db_session):
    from gtm.modules.intent.marketing import Person, record_reply
    from gtm.platform.types import utc_now_naive

    now = utc_now_naive()
    ask = dict(reply_id="r1", domain="acme.com", text="Can we see pricing?", channel="linkedin", person=Person(name="A B"), now=now)
    assert (await record_reply(db_session, **ask)).disabled is True  # switch off: nothing stored
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    db_session.add(IntentWatchRecord(domain="acme.com", company_name="Acme", segment="warm", sweep_state={}))
    await db_session.commit()
    assert (await record_reply(db_session, **ask)).stored == 1
    assert (await record_reply(db_session, **ask)).duplicates == 1
    await db_session.commit()
    rows = (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "reply:r1"))).all()
    assert len(rows) == 1 and (rows[0].type, rows[0].source, rows[0].strength) == ("post_reply", "marketing", "medium")


async def test_newsletter_reply_csv_keeps_each_row_once_on_the_account(api, db_session):
    from tests.gtm.factories import make_account, make_prospect

    admin = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session, name="Acme", domain="acme.com")
    await make_prospect(db_session, account, email="pat@acme.com")
    await db_session.commit()
    csv_text = "email,reply,date,newsletter\npat@acme.com,Loved the CPQ piece. Can we talk?,2026-11-14,Nov issue\nnobody@gmail.com,hi,2026-11-14,Nov issue\nbad,hi,,x\n"
    url = f"{URL}/upload"

    def send(**params):
        return api.post(url, files={"file": ("replies.csv", csv_text, "text/csv")}, params=params, headers=bearer(admin))

    assert (await send()).json()["disabled"] is True
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    dry = (await send(dry_run="true")).json()
    assert (dry["stored"], dry["no_account"], dry["bad"], dry["dry_run"]) == (1, 1, 1, True)
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0
    first = (await send()).json()
    assert (first["stored"], first["duplicates"]) == (1, 0)
    again = (await send()).json()
    assert (again["stored"], again["duplicates"]) == (0, 1)
    row = await db_session.scalar(select(IntentSignalRecord))
    assert (row.type, row.company_id, row.triage, row.domain) == ("newsletter_reply", account, None, "acme.com") and row.contact_id is not None
    assert (await api.post(url, files={"file": ("r.csv", csv_text, "text/csv")}, headers=bearer(token_for(await make_user(db_session, role="rep"), "rep")))).status_code == 403


async def test_reply_makes_a_task_acted_on_closes_it_and_counts(api, db_session):
    from gtm.modules.tasks.repo import tasks
    from tests.gtm.factories import make_account, make_prospect

    boss = await make_user(db_session, role="admin")
    admin = token_for(boss, "admin")
    owner = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=owner)
    await make_prospect(db_session, account, email="pat@acme.com")
    await db_session.commit()
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    body = "email,reply,date\npat@acme.com,Interested,2026-11-14\n"
    sent = (await api.post(f"{URL}/upload", files={"file": ("r.csv", body, "text/csv")}, headers=bearer(admin))).json()
    assert (sent["stored"], sent["tasks"]) == (1, 1)
    assert (await api.post(f"{URL}/upload", files={"file": ("r.csv", body, "text/csv")}, headers=bearer(admin))).json()["tasks"] == 0
    task = (await db_session.execute(select(tasks).where(tasks.c.source == "marketing_signal"))).one()
    assert (task.workspace, task.status, task.assigned_to_id, task.entity_id) == ("marketing", "open", owner, account)
    signal = await db_session.scalar(select(IntentSignalRecord))
    acted = await api.post(f"{URL}/{signal.id}/acted", headers=bearer(admin))
    assert acted.status_code == 200 and acted.json()["changed"] is True
    assert (await api.post(f"{URL}/{signal.id}/acted", headers=bearer(admin))).json()["changed"] is False
    db_session.expire_all()
    assert (await db_session.execute(select(tasks.c.status).where(tasks.c.source == "marketing_signal"))).scalar_one() == "completed"
    stats = (await api.get(f"{URL}/stats", headers=bearer(admin))).json()
    assert (stats["signals"], stats["acted_on"], stats["acted_within_2_days"], stats["led_to_meeting"]) == (1, 1, 1, 0)


async def test_a_sales_owners_reply_task_goes_to_marketing_and_a_sales_rep_cannot_see_or_use_it(api, db_session):
    from sqlalchemy import text

    from gtm.platform import workspace
    from tests.gtm.factories import make_account, make_prospect

    marketer = await make_user(db_session, role="marketing")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": marketer})
    rep = await make_user(db_session, role="rep")
    account = await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=rep)
    await make_prospect(db_session, account, email="pat@acme.com")
    await db_session.commit()
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    mine = {**bearer(token_for(marketer, "marketing")), workspace.HEADER: "marketing"}
    body = "email,reply,date\npat@acme.com,Interested,2026-11-14\n"
    assert (await api.post(f"{URL}/upload", files={"file": ("r.csv", body, "text/csv")}, headers=mine)).json()["tasks"] == 1
    queue = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert len(queue) == 1 and queue[0]["reply_signal_id"]  # the owner is a Sales rep, so it is the uploader's
    rep_headers = bearer(token_for(rep, "rep"))
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=rep_headers)).json()["items"] == []
    assert (await api.get(f"{URL}/stats", headers=rep_headers)).status_code == 403
    assert (await api.post(f"{URL}/{queue[0]['reply_signal_id']}/acted", headers=rep_headers)).status_code == 403
    done = await api.post(f"{URL}/{queue[0]['reply_signal_id']}/acted", headers=mine)
    assert done.status_code == 200 and done.json()["changed"] is True
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"] == []
