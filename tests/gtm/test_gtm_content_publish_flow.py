"""The publish step, the flow: sending to the website staging area (injected Studio call), the before-publish audit trigger, what a staged answer makes (a task and the alert event), the status check (edited, removed, live),
Refresh status on the list, no manual Mark as posted for a piece that goes to the website, the exact answer shape and the hourly beat entry. Nothing talks to Studio or the website: every call is a stub."""
from __future__ import annotations

import uuid

import pytest
from celery.schedules import crontab
from sqlalchemy import select

from app.celery_app import celery_app
from gtm.modules.content import one_row, publish, publish_audit, publish_flow, publish_follow
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.notifications import service as notifications
from gtm.modules.tasks.repo import tasks
from gtm.platform.errors import Conflict
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_posting import MARKETING, _approved

BASE = "/api/v2/content-pieces"
DETAILS = {"slug": "what-is-it", "meta_title": "Meta", "meta_description": "Desc", "target": "Pillar pages"}


async def _ready_page(api, db_session, fill=True, **details):
    admin = await make_user(db_session, role="admin")
    head = {**bearer(token_for(admin, "admin")), **MARKETING}
    await api.put(f"{BASE}/publish-targets", headers=head, json={"targets": [{"name": "Pillar pages", "collection": "Pillars"}]})
    pid, author, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    if fill:
        assert (await api.patch(f"{BASE}/{pid}/publish-details", headers=mine, json={**DETAILS, **details})).status_code == 200
    row = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(pid)))).one()
    return pid, author, mine, row


class Starts:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail = fail

    async def __call__(self, session, payload):
        self.calls.append(payload)
        if self.fail:
            raise RuntimeError("Studio is down")
        return None


def _count_audits(monkeypatch) -> list[int]:
    seen: list[int] = []

    async def fake(session):
        seen.append(1)
        return []

    monkeypatch.setattr(publish_audit, "trigger_before_publish", fake)
    return seen


async def test_nothing_leaves_none_without_the_studio_call(api, db_session, monkeypatch):
    _, _, _, row = await _ready_page(api, db_session)
    audits = _count_audits(monkeypatch)
    with pytest.raises(publish_flow.NotConnected):
        await publish_flow.begin(db_session, row, None)
    assert row.publish_state == "none" and not audits  # no state change and no audit


async def test_a_start_moves_to_publishing_triggers_the_audit_once_and_a_repeat_of_the_same_key_does_nothing(api, db_session, monkeypatch):
    _, author, _, row = await _ready_page(api, db_session)
    audits, start = _count_audits(monkeypatch), Starts()
    assert await publish_flow.begin(db_session, row, author, start) is True
    assert (row.publish_state, row.publish_requested_by_id) == ("publishing", author) and row.publish_key
    key = row.publish_key
    assert await publish_flow.begin(db_session, row, author, start) is False  # a retried start of the same attempt
    assert row.publish_key == key and len(audits) == 1 and len(start.calls) == 1
    sent = start.calls[0]
    assert (sent["stage"], sent["collection"], sent["target"], sent["idempotency_key"], sent["slug"]) == ("publish", "Pillars", "Pillar pages", key, "what-is-it")


async def test_a_failed_start_is_kept_on_the_piece_never_raised_and_a_new_attempt_makes_a_new_key(api, db_session, monkeypatch):
    _, author, _, row = await _ready_page(api, db_session)
    audits = _count_audits(monkeypatch)
    assert await publish_flow.begin(db_session, row, author, Starts(fail=True)) is True
    assert (row.publish_state, row.publish_note) == ("failed", "The website step could not be started.")
    first = row.publish_key
    assert await publish_flow.begin(db_session, row, author, Starts()) is True
    assert row.publish_state == "publishing" and row.publish_key != first and len(audits) == 2  # a new attempt, a new audit


async def test_a_begin_needs_the_details_and_the_sections_collection(api, db_session, monkeypatch):
    _, author, _, row = await _ready_page(api, db_session, fill=False)
    _count_audits(monkeypatch)
    with pytest.raises(Conflict, match="Fill in"):
        await publish_flow.begin(db_session, row, author, Starts())
    assert row.publish_state == "none"


async def test_the_audit_wrapper_is_import_tolerant_passes_the_moment_and_never_blocks(monkeypatch):
    import importlib
    import types

    real = importlib.import_module
    monkeypatch.setattr(importlib, "import_module", lambda name: (_ for _ in ()).throw(ImportError(name)) if name == publish_audit.MODULE else real(name))
    assert await publish_audit.trigger_before_publish(None) == []  # the module is not on this build
    seen = []

    async def fine(session, moment):
        seen.append(moment)
        return ["a1", "a2"]

    async def broken(session, moment):
        raise RuntimeError("audit down")

    for fake, expected in ((fine, ["a1", "a2"]), (broken, [])):
        module = types.SimpleNamespace(trigger=fake)
        monkeypatch.setattr(importlib, "import_module", lambda name, module=module: module if name == publish_audit.MODULE else real(name))
        assert await publish_audit.trigger_before_publish(None) == expected
    assert seen == ["before_publish"]


async def _publishing(api, db_session, monkeypatch):
    pid, author, mine, row = await _ready_page(api, db_session)
    _count_audits(monkeypatch)
    await publish_flow.begin(db_session, row, author, Starts())
    return pid, author, mine, row


def _answer(row, status, stage="publish", **extra):
    return {"piece_id": str(row.id), "idempotency_key": row.publish_key, "stage": stage, "status": status, **extra}


async def test_staging_makes_one_deploy_task_for_the_author_and_raises_the_alert_event_once(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)  # the one-line revert: the old task comes back
    _, author, _, row = await _publishing(api, db_session, monkeypatch)
    raised: list[tuple[str, dict]] = []

    async def emit(session, event, details, now):
        raised.append((event, details))
        return 0

    monkeypatch.setattr(notifications, "emit", emit)
    staged = _answer(row, "staged", staging_url="https://staging.example.com/what-is-it", framer_item_id="item-1")
    assert await publish_flow.apply_result(db_session, row, staged) is True
    assert await publish_flow.apply_result(db_session, row, staged) is False  # a repeat changes nothing
    assert await publish_follow.make_task(db_session, row, row.updated_at) is False  # even asked again: one task per attempt
    rows = (await db_session.execute(select(tasks.c.assigned_to_id, tasks.c.title, tasks.c.description, tasks.c.workspace).where(tasks.c.source == publish_follow.TASK_SOURCE))).all()
    assert len(rows) == 1 and rows[0].assigned_to_id == author and rows[0].title.startswith("Deploy in Framer:") and "https://staging.example.com/what-is-it" in rows[0].description and rows[0].workspace == "marketing"
    assert [e for e, _ in raised][0] == "content.staged" and raised[0][1]["workspace"] == "marketing" and raised[0][1]["tokens"]["staging_url"] == "https://staging.example.com/what-is-it"
    assert len(raised) == 1  # the event is raised once, however often the answer repeats


async def test_a_problem_in_the_alert_never_stops_the_page_reaching_staging(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)

    async def broken(session, event, details, now):
        raise RuntimeError("chat down")

    monkeypatch.setattr(notifications, "emit", broken)
    assert await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x")) is True
    assert row.publish_state == "staged"


async def test_with_no_owner_the_deploy_task_still_shows_on_someones_list(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    row.author_id = row.publish_requested_by_id = None
    await make_user(db_session, role="admin")
    await publish_follow.make_task(db_session, row, row.updated_at)
    (who,) = (await db_session.execute(select(tasks.c.assigned_to_id).where(tasks.c.source == publish_follow.TASK_SOURCE))).scalars().all()
    assert who is not None  # an active marketing head or admin: never nobody


async def test_the_check_flags_edited_and_removed_sees_it_staged_again_and_live_marks_it_posted(api, db_session, monkeypatch):
    pid, _, mine, row = await _publishing(api, db_session, monkeypatch)
    monkeypatch.setattr(notifications, "emit", lambda *a, **k: _zero())
    await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x"))
    answers = iter([{"status": "edited"}, {"status": "staged"}, None, {"status": "live", "live_url": "https://www.example.com/what-is-it"}])  # (removed is not asked about again: see the next test)

    async def ask(session, payload):
        assert payload["stage"] == "status" and payload["idempotency_key"] == row.publish_key
        return next(answers)

    states = []
    for _ in range(4):
        await publish_flow.check_status(db_session, row, ask)
        states.append(row.publish_state)
    assert states == ["edited", "staged", "staged", "live"]
    await db_session.commit()
    detail = (await api.get(f"{BASE}/{pid}", headers=mine)).json()
    assert (detail["status"], detail["posted_url"], detail["publish_state"], detail["publish"]["state"]) == ("posted", "https://www.example.com/what-is-it", "live", "live")
    assert await publish_flow.check_status(db_session, row, ask) is False  # nothing after live


async def _zero():
    return 0


async def test_an_answer_must_have_the_exact_shape_and_a_live_answer_needs_its_address(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    assert publish_flow.RESULT_KEYS == ("piece_id", "idempotency_key", "stage", "status", "staging_url", "live_url", "framer_item_id", "error")
    assert publish_flow.STAGES == ("publish", "status") and publish_flow.STATUSES["status"] == ("staged", "live", "edited", "removed", "failed")
    with pytest.raises(Conflict):
        await publish_flow.apply_result(db_session, row, _answer(row, "live", stage="publish", live_url="https://x.example.com"))  # the publish stage never says live
    with pytest.raises(Conflict):
        await publish_flow.apply_result(db_session, row, _answer(row, "staged", stage="preview"))  # no preview / promote stages any more
    await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x"))
    with pytest.raises(Conflict):
        await publish_flow.apply_result(db_session, row, _answer(row, "live", stage="status"))  # live without the live address
    other = _answer(row, "staged")
    other["piece_id"] = str(uuid.uuid4())
    assert await publish_flow.apply_result(db_session, row, other) is False  # an answer for another piece is ignored


async def test_the_hourly_check_does_nothing_while_the_slot_is_off_and_a_failing_check_is_logged_and_skipped(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    row.publish_state = "staged"
    calls = []

    async def ask(session, payload):
        calls.append(payload["piece_id"])
        if len(calls) == 1:
            raise RuntimeError("boom")
        return None

    assert await publish_flow.check_all(db_session) == {"checked": 0, "changed": 0}  # the slot is OFF: nothing is asked
    with pytest.raises(publish_flow.NotConnected):
        await publish_flow.check_all(db_session, strict=True)  # the list's Refresh status says so
    assert await publish_flow.check_all(db_session, ask) == {"checked": 0, "changed": 0} and calls == [str(row.id)]  # the failing one is logged and skipped
    assert await publish_flow.check_all(db_session, ask) == {"checked": 1, "changed": 0}


async def test_refresh_status_on_the_list_says_the_check_isnt_connected_until_the_studio_call_exists(api, db_session):
    _, _, mine, _ = await _ready_page(api, db_session)
    refused = await api.post(f"{BASE}/publish-refresh", headers=mine)
    assert refused.status_code == 409 and "isn't connected" in refused.text


async def test_a_page_that_goes_to_the_website_has_no_manual_mark_as_posted_even_when_its_section_is_cleared(api, db_session):
    pid, _, mine, row = await _ready_page(api, db_session)
    url = f"{BASE}/{pid}/mark-posted"
    blocked = await api.post(url, headers=mine, json={"url": "https://www.example.com/what-is-it"})
    assert blocked.status_code == 409 and "website check" in blocked.text
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["by_check_only"] is True
    assert (await api.patch(f"{BASE}/{pid}/publish-details", headers=mine, json={"target": None})).status_code == 200
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["by_check_only"] is False
    assert (await api.post(url, headers=mine, json={"url": "https://www.example.com/what-is-it"})).status_code == 409  # P4: a page is never posted by hand, cleared section or not


async def test_the_list_shows_where_a_page_is_with_the_website_and_nothing_for_other_kinds(api, db_session, monkeypatch):
    pid, _, mine, row = await _publishing(api, db_session, monkeypatch)
    await db_session.commit()
    post_id, _, post_mine, *_ = await _approved(api, db_session, kind="post")
    rows = (await api.get(f"{BASE}?scope=all", headers=mine)).json()
    assert {r["id"]: r["publish_state"] for r in rows}.get(pid) == "publishing"
    others = (await api.get(f"{BASE}?scope=all", headers=post_mine)).json()
    assert next(r for r in others if r["id"] == post_id)["publish_state"] is None


async def test_the_hourly_check_is_a_crontab_at_a_fixed_minute():
    entry = celery_app.conf.beat_schedule["check-content-publish-status"]
    assert entry["task"] == "app.tasks.content_publish_status.check_content_publish_status"
    assert isinstance(entry["schedule"], crontab) and entry["schedule"].minute == {17} and entry["schedule"].hour == set(range(24))


async def test_the_edited_and_removed_states_are_shown_to_the_piece_and_refresh_is_offered(api, db_session, monkeypatch):
    pid, _, mine, row = await _publishing(api, db_session, monkeypatch)
    monkeypatch.setattr(notifications, "emit", lambda *a, **k: _zero())
    await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x"))
    await publish_flow.apply_result(db_session, row, _answer(row, "edited", stage="status"))
    await db_session.commit()
    block = (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]
    assert (block["state"], block["can_refresh"], block["staging_url"]) == ("edited", True, "https://s.example.com/x") and "changed" in block["note"]
    await publish_flow.apply_result(db_session, row, _answer(row, "removed", stage="status"))
    assert row.publish_state == "removed" and row.publish_state not in publish.CHECKED_STATES  # removed can be sent again, and is not asked about again


async def _staged(api, db_session, monkeypatch):
    _count_audits(monkeypatch)
    pid, author, mine, row = await _ready_page(api, db_session)
    await publish_flow.begin(db_session, row, author, Starts())
    await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x"))
    return pid, author, row


async def test_the_deploy_task_goes_to_the_named_website_owner_before_the_author(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)  # this test is about the old task (one-line revert)
    from gtm.modules.content import chains
    from gtm.modules.sourcing.settings import load as load_settings

    owner = await make_user(db_session, role="marketing")
    row_settings = await load_settings(db_session)
    row_settings.event_sweeps = {**(row_settings.event_sweeps or {}), chains.HOLDERS_KEY: {"website_owner": str(owner)}}
    await db_session.flush()
    _, _, row = await _staged(api, db_session, monkeypatch)
    task = (await db_session.execute(select(tasks).where(tasks.c.system_key.like(f"content_staged:{row.id}:%")))).one()
    assert task.assigned_to_id == owner and task.status == "open" and task.workspace == "marketing" and task.title.startswith("Deploy in Framer")


async def test_the_deploy_task_closes_itself_when_the_piece_turns_live_and_only_then(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)
    _, _, row = await _staged(api, db_session, monkeypatch)
    like = tasks.c.system_key.like(f"content_staged:{row.id}:%")
    assert (await db_session.execute(select(tasks.c.status).where(like))).scalar_one() == "open"
    await publish_flow.apply_result(db_session, row, {**_answer(row, "edited", stage="status")})
    assert (await db_session.execute(select(tasks.c.status).where(like))).scalar_one() == "open"  # an edited copy is not the end
    await publish_flow.apply_result(db_session, row, {**_answer(row, "live", stage="status"), "live_url": "https://www.example.com/what-is-it"})
    done = (await db_session.execute(select(tasks.c.status, tasks.c.completed_at).where(like))).one()
    assert done.status == "completed" and done.completed_at is not None




async def test_staging_makes_no_second_row_the_staged_piece_is_the_row_and_the_alert_still_fires(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    raised: list[str] = []

    async def emit(session, event, details, now):
        raised.append(event)
        return 0

    monkeypatch.setattr(notifications, "emit", emit)
    assert await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x")) is True
    assert row.publish_state == "staged" and raised == ["content.staged"]
    assert (await db_session.execute(select(tasks.c.id).where(tasks.c.source == publish_follow.TASK_SOURCE))).all() == []
    assert await publish_follow.make_task(db_session, row, row.updated_at) is False


async def test_an_existing_deploy_task_is_left_open_while_staged_and_closed_by_the_cleanup_when_live(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    monkeypatch.setattr(one_row, "ONE_ROW", False)
    await publish_follow.make_task(db_session, row, row.updated_at)
    monkeypatch.setattr(one_row, "ONE_ROW", True)
    monkeypatch.setattr(notifications, "emit", lambda *a, **k: _zero())
    await publish_follow.on_staged(db_session, row, row.updated_at)  # staging again touches nothing
    (status,) = (await db_session.execute(select(tasks.c.status).where(tasks.c.source == publish_follow.TASK_SOURCE))).scalars().all()
    assert status == "open"
    assert await publish_follow.close_task(db_session, row, row.updated_at) == 1
    assert await publish_follow.close_task(db_session, row, row.updated_at) == 0  # safe to run again, and with none at all
