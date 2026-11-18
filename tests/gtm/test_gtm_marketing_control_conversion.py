"""The Control panel's Conversion section (CP1c): lead sources, counts by attribution key, the funnel, and who may touch it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.marketing_plan import seed_sources
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_marketing_control import MARKETING, _person

BASE = "/api/v2/marketing/control"


async def _motion(session, key="be-found", name="Be found", order=1):
    motion = MotionRecord(key=key, letter="A", name=name, sort_order=order, program_value=key)
    session.add(motion)
    await session.commit()
    return motion


def _lead(**kw):
    return InboundLeadRecord(source="api", status="accepted", received_at=datetime.now(timezone.utc), **kw)


async def test_sources_are_added_mapped_and_counted_for_the_period(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    await _motion(db_session)
    url = f"{BASE}/motions/be-found/sources"
    assert (await api.post(url, json={"source": "  "}, headers=ceo)).status_code == 422
    linkedin = (await api.post(url, json={"source": "LinkedIn forms", "capture_method": "Imported by list", "reaches_crm": "partly"}, headers=ceo)).json()
    assert (await api.post(url, json={"source": "LinkedIn forms"}, headers=ceo)).status_code == 422  # same name twice
    forms = (await api.post(url, json={"source": "Site forms", "attribution_key": "channel=website"}, headers=ceo)).json()
    assert (await api.patch(f"{BASE}/sources/{linkedin['id']}", json={"attribution_key": "nonsense"}, headers=ceo)).status_code == 422
    assert (await api.patch(f"{BASE}/sources/{linkedin['id']}", json={"attribution_key": "utm_source = LinkedIn"}, headers=ceo)).json()["attribution_key"] == "utm_source=linkedin"
    account = await make_account(db_session)
    db_session.add_all([
        _lead(attribution={"utm_source": "linkedin"}, account_id=account), _lead(attribution={"utm_source": "linkedin"}), _lead(attribution={"utm_source": "google"}),
        _lead(channel="website", attribution={}), _lead(attribution={"utm_source": "linkedin"}, side="partnership"),
    ])
    old = _lead(attribution={"utm_source": "linkedin"})
    old.received_at = datetime.now(timezone.utc) - timedelta(days=200)
    db_session.add(old)
    await db_session.commit()
    page = (await api.get(f"{BASE}/motions/be-found/conversion?period=quarter", headers=ceo)).json()
    by_name = {s["source"]: s for s in page["sources"]}
    assert by_name["LinkedIn forms"]["leads"] == 2 and by_name["Site forms"]["leads"] == 1  # partnership and out-of-period leads are not counted
    assert forms["leads"] is None and page["unmapped"] == 0
    stages = {s["label"]: s["count"] for s in page["funnel"]}
    assert stages["Leads"] == 3 and stages["With a known source"] == 3 and stages["In the CRM"] == 1
    trail = (await api.get(f"{BASE}/trail", params={"record_id": linkedin["id"]}, headers=ceo)).json()
    assert {t["field"] for t in trail} >= {"name", "attribution_key"}
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert any("counted by utm_source=linkedin" in e["text"] for e in log)
    assert (await api.delete(f"{BASE}/sources/{forms['id']}", headers=ceo)).status_code == 204
    assert len((await api.get(f"{BASE}/motions/be-found/conversion", headers=ceo)).json()["sources"]) == 1


async def test_a_source_with_no_mapping_says_not_counted_and_motions_without_data_say_so(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    await _motion(db_session)
    await _motion(db_session, key="abm", name="ABM hunt list", order=3)
    await api.post(f"{BASE}/motions/be-found/sources", json={"source": "Forms"}, headers=ceo)
    page = (await api.get(f"{BASE}/motions/be-found/conversion", headers=ceo)).json()
    assert page["sources"][0]["leads"] is None and page["unmapped"] == 1 and all(s["count"] is None for s in page["funnel"])
    abm = (await api.get(f"{BASE}/motions/abm/conversion", headers=ceo)).json()
    assert [s["label"] for s in abm["funnel"]][0] == "Accounts touched" and all(s["count"] is None and s["note"] for s in abm["funnel"])
    assert (await api.get(f"{BASE}/motions/nope/conversion", headers=ceo)).status_code == 404
    assert (await api.get(f"{BASE}/motions/be-found/conversion?period=year", headers=ceo)).status_code == 422


async def test_the_nineteen_sources_load_once_unmapped(db_session):
    for key, order in (("be-found", 1), ("be-there", 2), ("abm", 3), ("advocacy", 4), ("events", 5)):
        await _motion(db_session, key=key, name=key, order=order)
    assert (await seed_sources.apply(db_session, dry_run=True))["sources to create"] == 19
    assert (await db_session.scalar(select(func.count()).select_from(SourceRecord))) == 0
    await seed_sources.apply(db_session, dry_run=False)
    again = await seed_sources.apply(db_session, dry_run=False)
    assert again == {"sources already there": 19}
    assert (await db_session.scalar(select(func.count()).select_from(SourceRecord).where(SourceRecord.attribution_key.is_not(None)))) == 0


async def test_only_marketing_admins_reach_the_conversion_endpoints(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    motion = await _motion(db_session)
    row = (await api.post(f"{BASE}/motions/be-found/sources", json={"source": "Forms"}, headers=ceo)).json()
    others = [(await _person(db_session, role))[1] for role in ("marketing_head", "marketing", "admin", "superadmin", "sales_head", "ae")]
    others.append({k: v for k, v in ceo.items() if k != next(iter(MARKETING))})  # the chief executive outside the Marketing workspace
    calls = [("get", f"{BASE}/motions/be-found/conversion", None), ("post", f"{BASE}/motions/be-found/sources", {"source": "X"}),
            ("patch", f"{BASE}/sources/{row['id']}", {"note": "x"}), ("delete", f"{BASE}/sources/{row['id']}", None)]
    for headers in others:
        for method, url, body in calls:
            assert (await getattr(api, method)(url, headers=headers, **({"json": body} if body else {}))).status_code == 403, (method, url)
    assert motion.key == "be-found" and (await db_session.scalar(select(func.count()).select_from(SourceRecord))) == 1


async def test_a_source_counted_from_crm_records_says_so_and_is_not_called_unmapped(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    await _motion(db_session)
    for name in ("Forms", "Meetings at events", "Scanned badges"):
        await api.post(f"{BASE}/motions/be-found/sources", json={"source": name}, headers=ceo)
    page = (await api.get(f"{BASE}/motions/be-found/conversion", headers=ceo)).json()
    by_name = {s["source"]: s for s in page["sources"]}
    assert by_name["Forms"]["counted_from"] is None and "meetings tied to an event" in by_name["Meetings at events"]["counted_from"] and not by_name["Scanned badges"]["counted_from"].startswith("record:")
    assert page["unmapped"] == 1  # only the one an admin can still map
    assert all(s["leads"] is None for s in page["sources"])
    mapped = await api.patch(f"{BASE}/sources/{by_name['Meetings at events']['id']}", json={"attribution_key": "channel=events:*"}, headers=ceo)
    assert mapped.status_code == 200 and mapped.json()["counted_from"] is None  # a rule wins: it is counted as a lead field now
