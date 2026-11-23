"""The brief pack says nothing about a logistics section marked Not Applicable, or an item set to Not Applicable. Needs the Not Applicable work (migration 916) in the tree."""
from __future__ import annotations

import pytest

from gtm.modules.events.models import EventRecord
from tests.gtm.test_gtm_events_brief_pack_live import sent_to_agent
from tests.gtm.test_gtm_events_logistics import actors, an_event, url

pytestmark = pytest.mark.skipif(not hasattr(EventRecord, "logistics_not_applicable"), reason="the Not Applicable work is not in this tree")


async def test_the_brief_pack_says_nothing_about_a_not_applicable_section(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"])}, headers=head["marketing"])
    await api.post(url(event, "/shipments"), json={"carrier": "DHL"}, headers=head["marketing"])
    assert (await sent_to_agent(db_session, event))["logistics"]["travel"]
    marked = await api.put(url(event, "/sections/travel"), json={"not_applicable": True}, headers=head["marketing"])
    assert marked.status_code == 200, marked.text
    await db_session.refresh(event)
    sent = await sent_to_agent(db_session, event)
    assert sent["logistics"]["travel"] == [] and sent["logistics"]["not_applicable_sections"] == ["travel"] and len(sent["logistics"]["shipments"]) == 1


async def test_an_item_set_to_not_applicable_is_left_out_of_the_brief_pack(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    booth = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner"}, headers=head["marketing"])).json()["booth"][0]
    ship = (await api.post(url(event, "/shipments"), json={"carrier": "DHL"}, headers=head["marketing"])).json()["shipments"][0]
    assert len((await sent_to_agent(db_session, event))["booth"]["items"]) == 1
    for path, row in (("booth", booth), ("shipments", ship)):
        assert (await api.patch(url(event, f"/{path}/{row['id']}"), json={"status": "not_needed"}, headers=head["marketing"])).status_code == 200
    sent = await sent_to_agent(db_session, event)
    assert sent["booth"]["items"] == [] and sent["logistics"]["shipments"] == []
