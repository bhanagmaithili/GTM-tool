"""Spec 48.3: Watchtower's LinkedIn history import, to the contract Claude confirmed (/data/handover/48.3-history-import-contract.md)."""
from __future__ import annotations

import uuid
from datetime import datetime

import httpx
import pytest
from sqlalchemy import func, select, text

from gtm.modules.linkedin_history import runs
from gtm.modules.linkedin_send import tokens
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

CLIENT = {"X-Beacon-Client": "watchtower/0.3.7"}


@pytest.fixture
async def watchtower(db_session):
    """The classic app's Watchtower routes on the test's session, called with a rep's Watchtower token."""
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


def _as(rep) -> dict[str, str]:
    token, _ = tokens.issue(rep, datetime.utcnow())
    return {"Authorization": f"Bearer {token}", **CLIENT}


def _conversation(slug: str, *texts: tuple[str, str], name: str = "Someone") -> dict:
    return {
        "thread_url": f"https://www.linkedin.com/messaging/thread/{slug}/", "person_name": name, "person_url": f"https://www.linkedin.com/in/{slug}/",
        "messages": [{"direction": direction, "sent_label": "Mon", "sent_at": "2026-10-27T15:04:00Z", "text": words} for direction, words in texts],
    }  # fmt: skip


async def _scene(session, *, on: bool = True):
    rep = await make_user(session, role="sdr", name="Sam Sdr")
    admin = await make_user(session, role="admin", email=f"boss.{uuid.uuid4().hex[:6]}@beacon.li")
    account = await make_account(session, name="Kyriba", domain=f"k{uuid.uuid4().hex[:6]}.com", sdr_id=rep)
    dana = await make_prospect(session, account, first_name="Dana", linkedin_url="https://www.linkedin.com/in/dana-lee/", sdr_id=rep)
    raj = await make_prospect(session, account, first_name="Raj", linkedin_url="https://linkedin.com/in/Raj-Patel", sdr_id=rep)
    if on:
        await runs.set_switch(session, admin, True, datetime.utcnow())
    return rep, admin, dana, raj


async def _activities(session, contact) -> list:
    return (await session.execute(text("SELECT type, source, content, created_by_id, metadata FROM activities WHERE contact_id = :c ORDER BY created_at, content"), {"c": contact})).all()


async def test_only_people_in_the_crm_are_kept_and_a_second_import_adds_nothing(watchtower, db_session):
    rep, _, dana, raj = await _scene(db_session)
    tasks_before = await db_session.scalar(text("SELECT count(*) FROM tasks"))
    config = (await watchtower.post("/api/v1/linkedin/history/request", headers=_as(rep))).json()
    assert config["enabled"] and config["run_id"] and config["max_conversations"] == 100 and config["batch_size"] == 10
    run_id = config["run_id"]
    batch = {
        "run_id": run_id, "batch": {"n": 1, "of": 2},
        "conversations": [
            _conversation("dana-lee", ("sent", "Hi Dana, saw your post"), ("received", "Thanks! Let's talk next month."), name="Dana Lee"),
            _conversation("stranger-1", ("received", "Hey, want to grab coffee? Personal stuff")),
            _conversation("raj-patel", ("sent", "Hi Raj")),
        ],
    }  # fmt: skip
    first = (await watchtower.post("/api/v1/linkedin/history", json=batch, headers=_as(rep))).json()
    assert (first["matched"], first["imported"], first["skipped_unmatched"], first["skipped_duplicate"], first["done"]) == (2, 3, 1, 0, False)
    kept = await _activities(db_session, dana)
    assert [(row.type, row.source, row.content, row.created_by_id) for row in kept] == [("linkedin", "linkedin_history", "Hi Dana, saw your post", rep), ("linkedin", "linkedin_history", "Thanks! Let's talk next month.", rep)]
    assert kept[1].metadata["direction"] == "received" and kept[1].metadata["event_type"] == "linkedin_message"
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE content LIKE '%coffee%'")) == 0  # The stranger is nowhere.

    # Watchtower resends, with the words spaced differently and a different day estimate: nothing doubles.
    again = {**batch, "batch": {"n": 2, "of": 2}, "conversations": [{**_conversation("dana-lee", ("sent", "Hi  Dana, saw your post")), "messages": [{"direction": "sent", "sent_at": "2026-10-26T09:00:00Z", "text": "Hi  Dana, saw your post"}]}]}
    second = (await watchtower.post("/api/v1/linkedin/history", json=again, headers=_as(rep))).json()
    assert (second["imported"], second["skipped_duplicate"], second["done"]) == (0, 1, True)
    assert len(await _activities(db_session, dana)) == 2 and len(await _activities(db_session, raj)) == 1
    assert await db_session.scalar(text("SELECT count(*) FROM tasks")) == tasks_before
    assert (await watchtower.get("/api/v1/linkedin/history-config", headers=_as(rep))).json()["run_id"] is None


async def test_a_past_not_interested_asks_the_rep_and_never_sets_do_not_contact_alone(watchtower, api, db_session):
    rep, admin, dana, _ = await _scene(db_session)
    run_id = (await watchtower.post("/api/v1/linkedin/history/request", headers=_as(rep))).json()["run_id"]
    body = {"run_id": run_id, "batch": {"n": 1, "of": 1}, "conversations": [_conversation("dana-lee", ("received", "Not interested, please remove me."))]}
    assert (await watchtower.post("/api/v1/linkedin/history", json=body, headers=_as(rep))).json()["flagged_opt_out"] == 1
    person = await db_session.get(ProspectRecord, dana, populate_existing=True)
    assert person.optout_review_at is not None and person.do_not_contact is False
    view = (await api.get("/api/v2/linkedin-history", headers=bearer(token_for(rep, "sdr")))).json()
    assert [row["prospect"]["id"] for row in view["opt_outs"]] == [str(dana)]
    assert (await api.post(f"/api/v2/linkedin-history/opt-outs/{dana}/confirm", headers=bearer(token_for(rep, "sdr")))).status_code == 204
    person = await db_session.get(ProspectRecord, dana, populate_existing=True)
    assert person.do_not_contact is True and person.optout_review_at is None


async def test_watchtower_is_refused_with_a_code_it_can_act_on(watchtower, db_session):
    rep, admin, *_ = await _scene(db_session, on=False)
    body = {"run_id": str(uuid.uuid4()), "batch": {"n": 1, "of": 1}, "conversations": []}
    assert (await watchtower.post("/api/v1/linkedin/history/request", headers=_as(rep))).json()["code"] == "disabled"
    old = await watchtower.post("/api/v1/linkedin/history", json=body, headers={**_as(rep), "X-Beacon-Client": "watchtower/0.3.5"})
    assert (old.status_code, old.json()["code"]) == (426, "client_too_old")
    await runs.set_switch(db_session, admin, True, datetime.utcnow())
    nothing = await watchtower.post("/api/v1/linkedin/history", json=body, headers=_as(rep))
    assert (nothing.status_code, nothing.json()["code"]) == (409, "no_request")
    run_id = (await watchtower.post("/api/v1/linkedin/history/request", headers=_as(rep))).json()["run_id"]
    assert (await watchtower.post("/api/v1/linkedin/history/request", headers=_as(rep))).json()["run_id"] == run_id  # Asking twice starts one.
    assert (await watchtower.post("/api/v1/linkedin/history", json=body, headers=_as(rep))).json()["code"] == "run_mismatch"
    assert (await watchtower.post("/api/v1/linkedin/history", json={**body, "run_id": run_id, "test": True}, headers=_as(rep))).json()["code"] == "test_mismatch"
    many = {**body, "run_id": run_id, "conversations": [_conversation(f"p{index}", ("sent", "hi")) for index in range(11)]}
    big = await watchtower.post("/api/v1/linkedin/history", json=many, headers=_as(rep))
    assert (big.status_code, big.json()["code"]) == (413, "too_large")
    assert (await watchtower.get("/api/v1/linkedin/history-config", headers={"Authorization": "Bearer nope"})).status_code == 401


async def test_a_stopped_batch_keeps_the_run_open_with_its_reason(watchtower, db_session):
    rep, *_ = await _scene(db_session)
    run_id = (await watchtower.post("/api/v1/linkedin/history/request", headers=_as(rep))).json()["run_id"]
    body = {"run_id": run_id, "batch": {"n": 3, "of": 10}, "conversations": [], "stopped": {"reason": "checkpoint", "detail": "LinkedIn asked to verify"}}
    assert (await watchtower.post("/api/v1/linkedin/history", json=body, headers=_as(rep))).json()["done"] is False
    run = await runs.open_run(db_session, rep)
    assert (run.status, run.stop_reason, run.batches_in) == ("stopped", "checkpoint", 3)
    assert (await watchtower.get("/api/v1/linkedin/history-config", headers=_as(rep))).json()["run_id"] == run_id


async def test_a_test_import_keeps_its_results_apart_and_flags_nobody(api, watchtower, db_session):
    rep, admin, dana, _ = await _scene(db_session)
    admin_headers = bearer(token_for(admin, "admin"))
    rep_headers = bearer(token_for(rep, "sdr"))
    assert (await api.post(f"/api/v2/linkedin-history/reps/{admin}/request", json={}, headers=rep_headers)).status_code == 403
    view = (await api.post(f"/api/v2/linkedin-history/reps/{rep}/request", json={"test": True}, headers=admin_headers)).json()
    assert next(row for row in view["reps"] if row["user"]["id"] == str(rep))["last"]["test"] is True
    config = (await watchtower.get("/api/v1/linkedin/history-config", headers=_as(rep))).json()
    assert config["test"] is True
    body = {"run_id": config["run_id"], "batch": {"n": 1, "of": 1}, "test": True, "conversations": [_conversation("dana-lee", ("received", "Not interested"))]}
    assert (await watchtower.post("/api/v1/linkedin/history", json=body, headers=_as(rep))).json()["imported"] == 1
    assert await _activities(db_session, dana) == []
    assert (await db_session.get(ProspectRecord, dana, populate_existing=True)).optout_review_at is None
    view = (await api.get("/api/v2/linkedin-history", headers=admin_headers)).json()
    assert next(row for row in view["reps"] if row["user"]["id"] == str(rep))["test_items"] == 1
    assert (await api.delete(f"/api/v2/linkedin-history/reps/{rep}/test-items", headers=admin_headers)).status_code == 204
    assert await db_session.scalar(select(func.count()).select_from(text("linkedin_history_test_items"))) == 0


async def test_only_an_admin_switches_it(api, db_session):
    rep, admin, *_ = await _scene(db_session, on=False)
    assert (await api.put("/api/v2/linkedin-history/switch", json={"enabled": True}, headers=bearer(token_for(rep, "sdr")))).status_code == 403
    view = (await api.put("/api/v2/linkedin-history/switch", json={"enabled": True}, headers=bearer(token_for(admin, "admin")))).json()
    assert view["enabled"] is True and view["can_manage"] is True


def test_the_key_ignores_spacing_and_the_day_estimate_but_not_a_repeat():
    first = runs.message_key("https://www.linkedin.com/messaging/thread/X/?a=1", "sent", "Hi  there", 1)
    assert first == runs.message_key("https://www.linkedin.com/messaging/thread/x", "sent", "Hi there", 1)
    assert first != runs.message_key("https://www.linkedin.com/messaging/thread/x", "sent", "Hi there", 2)
    assert first != runs.message_key("https://www.linkedin.com/messaging/thread/x", "received", "Hi there", 1)


async def test_the_partnerships_team_doesnt_import_for_now(watchtower, api, db_session):
    """Rakesh 4 Nov: sales reps only. Someone given Partnerships personally (and not leading sales) is on that team."""
    _, admin, *_ = await _scene(db_session)
    partner = await make_user(db_session, role="ae", name="Pat Partner")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": partner})
    assert (await watchtower.get("/api/v1/linkedin/history-config", headers=_as(partner))).json()["enabled"] is False
    refused = await watchtower.post("/api/v1/linkedin/history/request", headers=_as(partner))
    assert (refused.status_code, refused.json()["code"]) == (403, "disabled")
    view = (await api.get("/api/v2/linkedin-history", headers=bearer(token_for(admin, "admin")))).json()
    assert str(partner) not in {row["user"]["id"] for row in view["reps"]}
