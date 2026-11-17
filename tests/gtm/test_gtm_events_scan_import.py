"""E48-2 and E48-5: the organiser's scan file into an event's leads: dry run first, tagged with the event, counted once."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.events.during_models import EventLeadDetailRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_events_during import V1, an_event

FILE = (
    "First Name,Last Name,Email,Company,Job Title,Notes\n"
    "Ann,Lee,ann@northwind.example,Northwind,CFO,asked about pricing\n"
    "Bo,Kim,bo@elsewhere.example,Elsewhere Ltd,VP,\n"
    "Ann,Lee,ann@northwind.example,Northwind,CFO,again\n"
    ",,,,,\n"
).encode()


async def post(api, event_id, token, dry_run):
    return await api.post(f"{V1}/{event_id}/scan-import?dry_run={'true' if dry_run else 'false'}", files={"file": ("scans.csv", FILE, "text/csv")}, headers=token)


async def test_dry_run_counts_and_writes_nothing_then_the_import_tags_every_lead_with_the_event(api, db_session):
    rep = await make_user(db_session, role="ae")
    await make_account(db_session, name="Northwind", domain="northwind.example")
    event = await an_event(db_session)
    event_id = event.id  # the dry run rolls the shared session back, which expires the row
    token = bearer(token_for(rep, "ae"))
    dry = await post(api, event_id, token, True)
    assert dry.status_code == 200, dry.text
    out = dry.json()
    assert out["dry_run"] and out["new"] == 2 and out["matched"] == 1 and out["not_in_crm"] == 1 and out["in_file_twice"] == 1
    assert out["not_in_crm_rows"][0]["company"] == "Elsewhere Ltd"
    assert await db_session.scalar(select(func.count()).select_from(EventLeadDetailRecord)) == 0
    done = await post(api, event_id, token, False)
    assert done.status_code == 200, done.text
    rows = (await db_session.scalars(select(EventLeadDetailRecord).where(EventLeadDetailRecord.event_id == event.id))).all()
    assert len(rows) == 2 and {r.source for r in rows} == {"scan"} and {r.rating for r in rows} == {"cold"}


async def test_the_same_file_twice_adds_nothing(api, db_session):
    rep = await make_user(db_session, role="ae")
    event = await an_event(db_session)
    event_id = event.id  # the dry run rolls the shared session back, which expires the row
    token = bearer(token_for(rep, "ae"))
    assert (await post(api, event_id, token, False)).status_code == 200
    again = (await post(api, event_id, token, True)).json()
    assert again["new"] == 0 and again["already_here"] == 2


async def test_a_file_without_a_name_or_email_column_is_refused(api, db_session):
    rep = await make_user(db_session, role="ae")
    event = await an_event(db_session)
    event_id = event.id  # the dry run rolls the shared session back, which expires the row
    sent = await api.post(f"{V1}/{event_id}/scan-import", files={"file": ("x.csv", b"Company,Notes\nA,b\n", "text/csv")}, headers=bearer(token_for(rep, "ae")))
    assert sent.status_code == 422
