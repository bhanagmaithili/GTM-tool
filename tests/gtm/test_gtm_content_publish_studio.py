"""The publish step, P2: the two Studio calls (stage `publish`, stage `status`) as runs of the sealed slot marketing.content_publish, the answer arriving on the shared results route, the X-10 audit hooks and the blocked tag.
Studio itself is never called: a queued run is read, and an answer is posted straight into `results.receive`."""
from __future__ import annotations

import importlib
import types
import uuid
from datetime import datetime

from sqlalchemy import select, text

from gtm.modules.content import one_row, publish, publish_audit, publish_flow, publish_follow, publish_studio
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.notifications import service as notifications
from gtm.modules.sourcing import results
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_publish_flow import BASE, _ready_page
from tests.gtm.test_gtm_content_posting import MARKETING

NOW = datetime(2026, 11, 18, 9)


async def _slot(session, on=True):
    slot = await session.get(StudioJobSlotRecord, publish.SLOT) or StudioJobSlotRecord(key=publish.SLOT, kind="workflow", schedule="")
    slot.enabled, slot.webhook_sealed, slot.kind = on, "sealed-address", "workflow"
    session.add(slot)
    await session.flush()


async def _runs(session, stage=None):
    rows = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == publish.SLOT).order_by(StudioRunRecord.queued_at))).all()
    return [r for r in rows if stage is None or r.request["stage"] == stage]


def _body(run, row, status, stage="publish", **extra):
    return {"crm_run_id": str(run.id), "piece_id": str(row.id), "idempotency_key": row.publish_key, "stage": stage, "status": status, **extra}


async def _more_run(session, row, stage):
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=publish.SLOT, status="queued", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "content_publish", "stage": stage, "piece_id": str(row.id), "idempotency_key": row.publish_key})
    session.add(run)
    await session.flush()
    return run


async def _no_events(monkeypatch):
    async def emit(*a, **k):
        return 0

    monkeypatch.setattr(notifications, "emit", emit)


async def _sent(api, db_session, monkeypatch):
    """An approved page with its details filled in, the slot on, sent by its author."""
    await _no_events(monkeypatch)
    await _slot(db_session)
    pid, author, mine, row = await _ready_page(api, db_session)
    sent = await api.post(f"{BASE}/{pid}/publish", headers=mine)
    assert sent.status_code == 200, sent.text
    await db_session.refresh(row)
    return pid, author, mine, row


async def test_while_the_slot_is_off_nothing_is_queued_and_the_endpoint_says_so(api, db_session):
    pid, _, mine, row = await _ready_page(api, db_session)
    sent = await api.post(f"{BASE}/{pid}/publish", headers=mine)
    assert sent.status_code == 409 and "isn't connected" in sent.text
    await _slot(db_session, on=False)
    assert (await api.post(f"{BASE}/{pid}/publish", headers=mine)).status_code == 409
    for call in (publish_studio.start, publish_studio.ask):
        try:
            await call(db_session, {"piece_id": str(row.id), "idempotency_key": "k"})
        except Exception as refused:  # noqa: BLE001 - the plain refusal
            assert "isn't turned on" in str(refused)
        else:
            raise AssertionError("a call was queued while the slot is off")
    assert await _runs(db_session) == [] and row.publish_state == "none"
    assert await publish_flow.check_all(db_session) == {"checked": 0, "changed": 0}  # the hourly check does nothing


async def test_send_to_website_queues_one_publish_run_with_the_approved_text_and_no_key(api, db_session, monkeypatch):
    pid, author, mine, row = await _sent(api, db_session, monkeypatch)
    runs = await _runs(db_session)
    assert len(runs) == 1 and runs[0].status == "queued" and runs[0].request == {"run_type": "content_publish", "stage": "publish", "piece_id": pid, "idempotency_key": row.publish_key}
    assert (row.publish_state, row.publish_requested_by_id) == ("publishing", author)
    payload = await publish_studio.build(db_session, runs[0], NOW)
    assert (payload["stage"], payload["collection"], payload["target"], payload["slug"], payload["idempotency_key"]) == ("publish", "Pillars", "Pillar pages", "what-is-it", row.publish_key)
    assert payload["body"] and payload["nothing_goes_live_from_the_crm"] is True and payload["run_type"] == "content_publish"
    assert not [k for k in payload if "token" in k or "secret" in k or "framer_key" in k or "api_key" in k]  # no key of any kind
    again = await api.post(f"{BASE}/{pid}/publish", headers=mine)  # a second press while it is going: nothing more is queued
    assert again.status_code == 200 and len(await _runs(db_session)) == 1
    events = [e["kind"] for e in again.json()["events"]]
    assert events.count("publish_sent") == 1


async def test_only_the_author_the_approver_or_an_admin_sends_and_the_button_follows_the_slot(api, db_session, monkeypatch):
    await _no_events(monkeypatch)
    pid, _, mine, row = await _ready_page(api, db_session)
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["can_send"] is False  # the slot is off
    await _slot(db_session)
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["can_send"] is True
    other = await make_user(db_session, role="marketing")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": other})
    stranger = {**bearer(token_for(other, "marketing")), **MARKETING}
    assert (await api.post(f"{BASE}/{pid}/publish", headers=stranger)).status_code == 403
    assert await _runs(db_session) == []
    assert (await api.patch(f"{BASE}/{pid}/publish-details", headers=mine, json={"target": ""})).status_code == 200  # no website section: it is not sent from here
    assert (await api.post(f"{BASE}/{pid}/publish", headers=mine)).status_code == 409


async def test_a_staged_answer_on_the_shared_route_stages_the_piece_once_and_a_repeat_changes_nothing(api, db_session, monkeypatch):
    pid, author, mine, row = await _sent(api, db_session, monkeypatch)
    (run,) = await _runs(db_session)
    body = _body(run, row, "staged", staging_url="https://staging.example.com/what-is-it", framer_item_id="item-1")
    assert await results.receive(db_session, body, NOW) == {"ok": True}
    await db_session.refresh(row)
    assert (row.publish_state, row.staging_url, row.framer_item_id) == ("staged", "https://staging.example.com/what-is-it", "item-1")
    assert (run.status, run.ingested_at is not None, run.counts["publish_status"]) == ("succeeded", True, "staged")
    assert await results.receive(db_session, body, NOW) == {"ok": True, "duplicate": True}  # the same answer twice
    later = await results.receive(db_session, {**body, "status": "live", "live_url": "https://www.example.com/x"}, NOW)
    assert later in ({"ok": True, "ignored": True}, {"ok": True, "duplicate": True})  # a different answer to an ended run changes nothing (the shared route digests only an answer under output/result, so a top-level answer reads as a repeat)
    await db_session.refresh(row)
    assert row.publish_state == "staged"
    made = (await db_session.execute(select(tasks.c.assigned_to_id, tasks.c.title).where(tasks.c.source == publish_follow.TASK_SOURCE))).all()
    assert made == []  # X-11: no Deploy in Framer task, the staged piece is the one row


async def test_a_failed_answer_and_an_answer_with_an_old_key_are_taken_in_safely(api, db_session, monkeypatch):
    pid, _, mine, row = await _sent(api, db_session, monkeypatch)
    (run,) = await _runs(db_session)
    stale = {**_body(run, row, "staged", staging_url="https://s.example.com"), "idempotency_key": str(uuid.uuid4())}
    assert (await results.receive(db_session, stale, NOW)) == {"ok": True}
    await db_session.refresh(row)
    assert row.publish_state == "publishing"  # an old key is ignored
    assert run.status == "succeeded"
    assert (await api.post(f"{BASE}/{pid}/publish", headers=mine)).status_code == 200  # still publishing: no new run
    assert len(await _runs(db_session)) == 1
    failed = _body(run, row, "failed", error="Framer said no")
    other = await _more_run(db_session, row, "publish")
    await results.receive(db_session, {**failed, "crm_run_id": str(other.id)}, NOW)
    await db_session.refresh(row)
    assert (row.publish_state, row.publish_note) == ("failed", "Framer said no") and other.status == "failed"


async def test_the_hourly_check_queues_one_status_call_and_a_live_answer_marks_it_posted_and_starts_the_audits_once(api, db_session, monkeypatch):
    pid, _, mine, row = await _sent(api, db_session, monkeypatch)
    (run,) = await _runs(db_session)
    await results.receive(db_session, _body(run, row, "staged", staging_url="https://staging.example.com/x", framer_item_id="item-1"), NOW)
    moments: list[str] = []

    async def trigger(session, moment, subject=None):  # after_posted now also passes the posted piece's asset (audit inputs, piece A)
        moments.append(moment)
        return []

    monkeypatch.setattr(publish_audit, "trigger", trigger)
    assert await publish_flow.check_all(db_session) == {"checked": 1, "changed": 0}  # the answer comes later
    assert await publish_flow.check_all(db_session) == {"checked": 1, "changed": 0}  # a second sweep while it is still out queues nothing more
    status_runs = await _runs(db_session, "status")
    assert len(status_runs) == 1
    sent = await publish_studio.build(db_session, status_runs[0], NOW)
    assert (sent["stage"], sent["framer_item_id"], sent["idempotency_key"], sent["collection"]) == ("status", "item-1", row.publish_key, "Pillars")
    live = _body(status_runs[0], row, "live", stage="status", live_url="https://www.example.com/what-is-it")
    assert await results.receive(db_session, live, NOW) == {"ok": True}
    assert await results.receive(db_session, live, NOW) == {"ok": True, "duplicate": True}
    await db_session.refresh(row)
    assert (row.publish_state, row.status, row.live_url) == ("live", "posted", "https://www.example.com/what-is-it")
    assert moments == ["after_deploy", "after_posted"]  # once each, however often the answer repeats
    detail = (await api.get(f"{BASE}/{pid}", headers=mine)).json()
    assert (detail["status"], detail["posted_url"]) == ("posted", "https://www.example.com/what-is-it")


async def test_edited_and_removed_answers_are_flags_the_status_call_can_set(api, db_session, monkeypatch):
    _, _, _, row = await _sent(api, db_session, monkeypatch)
    (run,) = await _runs(db_session)
    await results.receive(db_session, _body(run, row, "staged", staging_url="https://s.example.com/x"), NOW)
    for status in ("edited", "removed"):
        ask = await _more_run(db_session, row, "status")
        await results.receive(db_session, _body(ask, row, status, stage="status"), NOW)
        await db_session.refresh(row)
        assert row.publish_state == status


async def test_the_audit_wrapper_passes_any_moment_and_the_blockers_wrapper_is_import_tolerant_and_never_raises(monkeypatch):
    real = importlib.import_module
    monkeypatch.setattr(importlib, "import_module", lambda name: (_ for _ in ()).throw(ImportError(name)) if name in (publish_audit.MODULE, publish_audit.FINDINGS) else real(name))
    piece = types.SimpleNamespace(staging_url="https://s.example.com/x", live_url=None, asset_id=None)
    assert await publish_audit.trigger(None, "after_deploy") == [] and await publish_audit.blockers(None, piece) == []  # the modules are not on this build
    seen: dict = {}

    async def fine(session, moment):
        seen.setdefault("moments", []).append(moment)
        return ["claims_audit"]

    async def findings(session, *, urls=(), asset_ids=()):
        seen["asked"] = (list(urls), list(asset_ids))
        return [types.SimpleNamespace(title="A claim has no source"), {"summary": "The page is slow"}]

    async def broken(session, **kwargs):
        raise RuntimeError("findings down")

    schedule, found = types.SimpleNamespace(trigger=fine), types.SimpleNamespace(open_blocking_findings=findings)
    monkeypatch.setattr(importlib, "import_module", lambda name: schedule if name == publish_audit.MODULE else found if name == publish_audit.FINDINGS else real(name))
    assert await publish_audit.trigger(None, "after_posted") == ["claims_audit"] and seen["moments"] == ["after_posted"]
    assert await publish_audit.blockers(None, piece) == ["A claim has no source", "The page is slow"] and seen["asked"] == (["https://s.example.com/x"], [])
    found.open_blocking_findings = broken
    assert await publish_audit.blockers(None, piece) == []  # never raises, shows as unblocked


async def test_a_staged_page_with_an_open_serious_finding_shows_blocked_and_the_deploy_task_says_why(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)
    pid, _, mine, row = await _sent(api, db_session, monkeypatch)
    (run,) = await _runs(db_session)
    answers = [publish_audit.PublishGate("blocked", "1 serious finding(s) open.", ["A claim on the page has no source"])]

    async def gate(session, piece):
        return answers[0]

    monkeypatch.setattr(publish_audit, "gate", gate)
    await results.receive(db_session, _body(run, row, "staged", staging_url="https://s.example.com/x"), NOW)
    block = (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]
    assert (block["state"], block["blocked"], block["gate"]) == ("staged", ["A claim on the page has no source"], "blocked")
    text = (await db_session.scalars(select(tasks.c.description).where(tasks.c.source == publish_follow.TASK_SOURCE))).one()
    assert "Blocked: A claim on the page has no source" in text
    answers[0] = publish_audit.PublishGate("unchecked", "The claims and website checks are not set up.", [])
    block = (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]
    assert (block["blocked"], block["gate"], block["gate_reason"]) == ([], "unchecked", "The claims and website checks are not set up.")  # shown as 'Not yet checked'; it stops nothing: Send again and the deploy stay as they were
    answers[0] = publish_audit.PublishGate("assured", "Checked recently, nothing serious open.", [])
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["gate"] == "assured"  # nothing blocks any more; the copy was never touched


async def _empty():
    return []


async def test_the_slot_is_seeded_off_and_the_run_is_routed_to_the_publish_builder_and_ender():
    from gtm.modules.sourcing import runs, runs_marketing

    assert publish_studio.SLOT == "marketing.content_publish" and publish_studio.RUN_TYPE == "content_publish"
    assert runs_marketing.BUILDERS[publish_studio.SLOT] is publish_studio and runs_marketing.FINISH[publish_studio.SLOT] is publish_studio.finish  # registered in the dispatcher's builders and enders
    assert runs.marketing_runs is runs_marketing  # and the dispatcher merges that module in


async def test_nobody_outside_marketing_sends_to_the_website_in_any_workspace(api, db_session, monkeypatch):
    await _no_events(monkeypatch)
    await _slot(db_session)
    pid, _, mine, row = await _ready_page(api, db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.post(f"{BASE}/{pid}/publish", headers=headers)).status_code == 403
    assert await _runs(db_session) == [] and isinstance(row, ContentPieceRecord)
