"""CRM record tiles about one event (part b): checklist, accounts, meetings and spend; read-only, no Partnerships events, no value when it cannot be worked out."""
from __future__ import annotations

import uuid
from datetime import timedelta

from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventChecklistItemRecord, EventRecord
from gtm.modules.events.spend_lines_models import EventSpendLineRecord
from gtm.modules.marketing_plan import crm_event_readers as ev, crm_readers
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_crm_tiles import _meeting
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


def _tile(reader, event):
    return TileRecord(motion_id=uuid.uuid4(), label=reader, source_kind="crm_record", source_ref=f"{reader}:{event.id}")


async def _london(session):
    today = utc_now_naive().date()
    london = EventRecord(name="London CCO", date_start=today - timedelta(days=2), date_end=today, workspace="sales", expected_cost_cents=4_000_000, currency="USD")
    partner = EventRecord(name="Partner day", date_start=today, date_end=today, workspace="partner")
    session.add_all([london, partner])
    await session.flush()
    return london, partner


async def test_checklist_accounts_and_meetings_for_one_event(db_session):
    london, partner = await _london(db_session)
    on_list, off_list = await make_account(db_session, name="On list"), await make_account(db_session, name="Off list")
    db_session.add_all([EventChecklistItemRecord(event_id=london.id, stage="Approved", label=f"Item {i}", status=s, workspace="sales") for i, s in enumerate(("done", "pending", "not_needed", "pending"))]
                       + [EventChecklistItemRecord(event_id=partner.id, stage="Approved", label="Hidden", status="done", workspace="partner")]
                       + [EventAccountRecord(event_id=london.id, account_id=on_list, workspace="sales", attending=True), EventAccountRecord(event_id=london.id, account_id=off_list, workspace="sales", attending=False)])
    await db_session.commit()
    row = await ev.event_of(db_session, london.id)
    assert (await ev.event_checklist(db_session, _tile("event_checklist", london), row))[0] == 2
    assert "2 of 4 done" in (await ev.event_checklist(db_session, _tile("event_checklist", london), row))[1]
    assert (await ev.event_accounts(db_session, _tile("event_accounts", london), row))[0] == 1  # not attending is not counted
    await _meeting(db_session, on_list, days=0)  # at the event
    await _meeting(db_session, on_list, days=-90)  # long before it
    await _meeting(db_session, off_list, days=0)  # an account that is not on the list
    await db_session.commit()
    value, source, _ = await ev.event_meetings(db_session, _tile("event_meetings", london), row)
    assert value == 1 and "not linked to an event" in source
    assert await ev.event_of(db_session, partner.id) is None  # a Partnerships event is never read
    empty = EventRecord(name="Empty", date_start=utc_now_naive().date(), workspace="sales")
    db_session.add(empty)
    await db_session.commit()
    assert await ev.event_checklist(db_session, _tile("event_checklist", empty), await ev.event_of(db_session, empty.id)) is None  # no checklist is no value, not zero


async def test_event_spend_is_one_currency_and_shows_the_budget(db_session):
    london, _ = await _london(db_session)
    row = await ev.event_of(db_session, london.id)
    assert await ev.event_spend(db_session, _tile("event_spend", london), row) is None
    db_session.add_all([EventSpendLineRecord(event_id=london.id, workspace="sales", description="Booth", amount=12000, currency="USD"), EventSpendLineRecord(event_id=london.id, workspace="sales", description="Travel", amount=3500, currency="USD")])
    await db_session.commit()
    value, source, _ = await ev.event_spend(db_session, _tile("event_spend", london), row)
    assert value == 15500 and "USD" in source and "budget 40,000 USD" in source
    db_session.add(EventSpendLineRecord(event_id=london.id, workspace="sales", description="Dinner", amount=900, currency="GBP"))
    await db_session.commit()
    assert await ev.event_spend(db_session, _tile("event_spend", london), row) is None  # never summed across currencies


async def test_an_event_tile_needs_an_event_and_shows_its_value_in_the_editor_and_the_page(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    london, partner = await _london(db_session)
    db_session.add(EventAccountRecord(event_id=london.id, account_id=await make_account(db_session, name="On list"), workspace="sales", attending=True))
    await db_session.commit()
    url = f"{BASE}/motions/be-found/tiles"
    listing = (await api.get(url, headers=ceo)).json()
    names = [e["name"] for e in listing["events"]]
    assert "event_accounts" in listing["event_readers"] and "London CCO" in names and "Partner day" not in names  # the partner event is not offered
    assert (await api.post(url, json={"label": "x", "source_kind": "crm_record", "source_ref": "event_accounts"}, headers=ceo)).status_code == 422  # needs its event
    assert (await api.post(url, json={"label": "x", "source_kind": "crm_record", "source_ref": "tier1_approved:abc"}, headers=ceo)).status_code == 422
    assert (await api.post(url, json={"label": "Accounts on the list", "source_kind": "crm_record", "source_ref": f"event_accounts:{london.id}"}, headers=ceo)).status_code in (200, 201)
    await api.post(url, json={"label": "Partner", "source_kind": "crm_record", "source_ref": f"event_accounts:{partner.id}"}, headers=ceo)
    tiles = {t["label"]: t for t in (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()["tiles"]}
    assert tiles["Accounts on the list"]["value"] == 1 and tiles["Partner"]["value"] is None
    assert crm_readers.valid(f"event_spend:{london.id}") and not crm_readers.valid("event_spend")
