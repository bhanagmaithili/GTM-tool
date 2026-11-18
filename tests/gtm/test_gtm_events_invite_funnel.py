"""Lane 2 row 31, Event invites: the funnel read beside an event's invites (invited, replied, registered, attended) and the personal-invite tasks. Read only; a stage nothing reads says so. Marketing only."""
from __future__ import annotations

import pytest
from sqlalchemy import update

from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import insert_row
from tests.gtm.test_gtm_events_accounts import NOW, make_event, who
from tests.gtm.test_gtm_events_invite_tasks import stage


def stages(body):
    return {s["key"]: s for s in body["stages"]}


async def test_an_event_with_nothing_started_reads_zero_invited_and_not_read_for_the_rest(api, db_session):
    _, token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    got = await api.get(f"/api/v2/events/{event}/invites", headers=token)
    assert got.status_code == 200, got.text
    s = stages(got.json())
    assert [s[k]["count"] for k in ("invited", "responded")] == [0, 0]
    assert s["registered"]["count"] is None and "Not read here yet" in s["registered"]["note"]
    assert s["attended"]["count"] is None and "Not read here yet" in s["attended"]["note"]
    assert got.json()["personal_invites"] == []


async def test_started_sequences_replies_guests_and_personal_invite_tasks_are_counted(api, db_session):
    token, owner, deal, dana, pia, event, sequence = await stage(api, db_session, switch=True)
    base = f"/api/v2/events/{event}/sequences"
    assert (await api.post(base, json={"sequence_id": sequence, "group": "active_deal"}, headers=token)).status_code == 201
    assert (await api.post(base, json={"sequence_id": sequence, "group": "already_prospected"}, headers=token)).status_code == 201
    before = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert stages(before)["invited"]["count"] == 1 and stages(before)["responded"]["count"] == 0
    assert [(t["account_name"], t["owner"]["name"], t["status"]) for t in before["personal_invites"]] == [("Deal Co", "Dee", "open")]
    await db_session.execute(update(EnrollmentRecord).where(EnrollmentRecord.contact_id == pia).values(replied_at=NOW))
    await insert_row(db_session, "event_guests", event_id=event, person="Pia", attended=True, gift_given=False, created_at=NOW, workspace="sales")
    await insert_row(db_session, "event_guests", event_id=event, person="Other", attended=None, gift_given=False, created_at=NOW, workspace="sales")
    await db_session.commit()
    after = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert [stages(after)[k]["count"] for k in ("invited", "responded", "registered", "attended")] == [1, 1, None, 1]


async def test_reading_the_funnel_changes_nothing(api, db_session):
    token, *_rest, event, sequence = await stage(api, db_session, switch=True)
    before = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    again = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert before == again and before["personal_invites"] == []


@pytest.mark.parametrize("role", ["ae", "sdr", "partnerships", "viewer"])
async def test_other_roles_are_refused(api, db_session, role):
    _, token = await who(db_session, role, "Rae")
    event = await make_event(db_session)
    assert (await api.get(f"/api/v2/events/{event}/invites", headers=token)).status_code == 403


async def test_an_unknown_event_is_a_404_and_no_token_is_a_401(api, db_session):
    import uuid

    _, token = await who(db_session, "marketing", "Mia")
    assert (await api.get(f"/api/v2/events/{uuid.uuid4()}/invites", headers=token)).status_code == 404
    assert (await api.get(f"/api/v2/events/{uuid.uuid4()}/invites")).status_code in (401, 403)
