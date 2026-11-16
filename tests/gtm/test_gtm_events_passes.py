"""Event passes (P2c): nominate within the package, approve in the configured order, then Marketing's task; suggestions are only stored."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text

from gtm.modules.events import passes_suggest as suggest
from gtm.modules.events.passes_models import EventPassHistoryRecord, EventPassSuggestionRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_events_accounts import make_event, who


async def test_passes_follow_the_package_the_configured_chain_and_make_a_marketing_task_only_at_the_end(api, db_session):
    admin, token = await who(db_session)
    rep, rep_token = await who(db_session, "ae", "Ada")
    head, head_token = await who(db_session, "sales_head", "Hana")
    boss, boss_token = await who(db_session, "ceo", "Cleo")
    marketer = await make_user(db_session, role="marketing_head", name="Mara")
    marketer_token = bearer(token_for(marketer, "marketing_head"))
    acme = await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=rep)
    person = await make_prospect(db_session, acme, first_name="Pia", last_name="Park")
    event = await make_event(db_session)
    base = f"/api/v2/events/{event}/passes"
    # No package passes set: nothing can be nominated, except a sponsored ticket (which Rakesh approves and which has no limit).
    assert (await api.post(base, json={"prospect_id": str(person)}, headers=rep_token)).status_code == 422
    assert (await api.put(f"{base}/included", json={"passes_included": 1}, headers=token)).status_code == 200
    made = (await api.post(base, json={"prospect_id": str(person)}, headers=rep_token)).json()
    assert made["used"] == 1 and made["left"] == 0 and made["items"][0]["person"] == "Pia Park" and made["items"][0]["company_name"] == "Acme"
    assert (await api.post(base, json={"person": "Extra Person"}, headers=rep_token)).status_code == 422  # all taken
    assert (await api.post(base, json={"person": "Vip Guest", "sponsored": True}, headers=rep_token)).status_code == 201
    pid = made["items"][0]["id"]
    # Out of order or the wrong person: refused, and no task yet.
    assert (await api.post(f"{base}/{pid}/approve", json={}, headers=rep_token)).status_code == 403
    assert (await api.post(f"{base}/{pid}/approve", json={}, headers=boss_token)).status_code == 403  # the first step is the head of sales'
    assert (await api.post(f"{base}/{pid}/approve", json={"note": "ok"}, headers=head_token)).status_code == 200
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE source = 'events'")) == 0
    assert (await api.post(f"{base}/{pid}/arranged", json={}, headers=marketer_token)).status_code == 409  # not approved by the last approver yet
    # The chain is data: name Hana's boss-by-choice as the final approver and the CEO role no longer counts.
    cfg = {"unowned_alert_weeks": 4, "unconfirmed_meetings_days": 2, "task_escalation": {"marketing": ["marketing_head", "someone_else"], "sales": []}, "pass_approvers": {"head_of_sales": [str(head)], "final": [str(admin)]}}
    assert (await api.put("/api/v2/events/settings/accounts", json=cfg, headers=token)).status_code == 200
    assert (await api.post(f"{base}/{pid}/approve", json={}, headers=boss_token)).status_code == 403
    done = (await api.post(f"{base}/{pid}/approve", json={"note": "approved"}, headers=token)).json()
    item = done["items"][0]
    assert item["state"] == "approved_by_rakesh" and [h["state"] for h in item["history"]] == ["nominated", "approved_by_head_of_sales", "approved_by_rakesh"]
    assert all(h["actor"] and h["at"] for h in item["history"]) and item["history"][1]["note"] == "ok"
    task = (await db_session.execute(text("SELECT title, description, assigned_to_id, status, system_key FROM tasks WHERE source = 'events'"))).one()
    assert task.assigned_to_id == marketer and task.status == "open" and task.system_key == f"event_pass:{pid}" and "someone_else" in task.description  # escalation comes from the settings
    assert (await api.post(f"{base}/{pid}/arranged", json={}, headers=rep_token)).status_code == 403  # Marketing's step, not the rep's
    assert (await api.post(f"{base}/{pid}/arranged", json={}, headers=marketer_token)).status_code == 200
    assert (await db_session.scalar(text("SELECT status FROM tasks WHERE source = 'events'"))) == "completed"
    last = (await api.post(f"{base}/{pid}/confirmed", json={"note": "Pia said yes"}, headers=marketer_token)).json()["items"][0]
    assert last["state"] == "confirmed_attending" and (await api.post(f"{base}/{pid}/decline", json={}, headers=rep_token)).status_code == 409
    count = await db_session.scalar(select(EventPassHistoryRecord.id).where(EventPassHistoryRecord.state == "confirmed_attending"))
    assert count and bearer(token_for(admin)) and head_token


async def test_suggestions_are_stored_by_the_slot_and_never_nominate_anyone(api, db_session):
    _, token = await who(db_session)
    event = await make_event(db_session)
    slot = await db_session.get(StudioJobSlotRecord, suggest.SLOT)
    assert slot.enabled is False and slot.kind == "agent" and slot.studio_id is None
    off = await api.post(f"/api/v2/events/{event}/passes/suggest", headers=token)
    assert off.status_code == 409  # the slot is off: nothing starts
    company = uuid.uuid4()
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=suggest.SLOT, status="running", is_test=False, queued_at=utc_now_naive(), counts={}, skipped=[], request={"event_id": str(event)})
    db_session.add(run)
    await db_session.flush()
    await suggest.finish(db_session, run, status="succeeded", output={"suggestions": [{"company_id": str(company), "person": "Dana", "rank": 1, "reason": "champion"}]}, error=None, now=utc_now_naive())
    assert (await db_session.scalar(select(EventPassSuggestionRecord))).suggestions[0]["person"] == "Dana"
    listed = (await api.get(f"/api/v2/events/{event}/passes", headers=token)).json()
    assert listed["suggestions"][0]["person"] == "Dana" and listed["items"] == []


async def test_a_rep_nominates_and_can_decline_only_their_own_nomination(api, db_session):
    rep, rep_token = await who(db_session, "ae", "Ada")
    other, other_token = await who(db_session, "sdr", "Sam")
    _, mkt_token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    base = f"/api/v2/events/{event}/passes"
    made = (await api.post(base, json={"person": "Vip Guest", "sponsored": True}, headers=rep_token))
    assert made.status_code == 201 and rep and other
    pid = made.json()["items"][0]["id"]
    assert (await api.post(f"{base}/{pid}/decline", json={}, headers=other_token)).status_code == 403
    assert (await api.post(f"{base}/{pid}/decline", json={}, headers=rep_token)).status_code == 200
    again = (await api.post(base, json={"person": "Second Guest", "sponsored": True}, headers=rep_token)).json()["items"][-1]["id"]
    assert (await api.post(f"{base}/{again}/decline", json={}, headers=mkt_token)).status_code == 200


async def test_the_list_says_who_may_decline_each_pass(api, db_session):
    _, rep_token = await who(db_session, "ae", "Ada")
    _, other_token = await who(db_session, "sdr", "Sam")
    _, mkt_token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    base = f"/api/v2/events/{event}/passes"
    pid = (await api.post(base, json={"person": "Vip Guest", "sponsored": True}, headers=rep_token)).json()["items"][0]["id"]

    def flag(listing):
        return next(i for i in listing.json()["items"] if i["id"] == pid)["can_decline"]

    assert flag(await api.get(base, headers=rep_token)) is True
    assert flag(await api.get(base, headers=mkt_token)) is True
    assert flag(await api.get(base, headers=other_token)) is False
    await api.post(f"{base}/{pid}/decline", json={}, headers=rep_token)
    assert flag(await api.get(base, headers=rep_token)) is False
