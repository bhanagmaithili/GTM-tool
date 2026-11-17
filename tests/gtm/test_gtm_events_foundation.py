"""Event foundation (P1): stages, approvals chain, documents, checklist, tasks, payables, alerts, status summary. Sends nothing."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.alerts.engine import due_alerts
from gtm.modules.events import approvals, checklist, checklist_run, config, documents, hooks, service, stages, summary
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventPayableRecord, EventRecord, EventStatusHistoryRecord
from gtm.modules.events.schemas import EventChange, EventCreate
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import capabilities_for
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.events_go import grant_go

NOW = datetime(2026, 11, 15, 12, 0)
# A fixture shaped like a real trade show (test data only; nothing of it lives in code or migrations).
LONDON = dict(name="Example Summit", organiser="Example Organiser", city="London", location="London, UK", date_start=date(2026, 12, 1), date_end=date(2026, 12, 3), expected_cost_cents=3_350_000, currency="USD")


async def actor_of(session, user_id, role="admin") -> Actor:
    return Actor(user_id=user_id, email="x@beacon.test", name="X", role=role, capabilities=await capabilities_for(session, role, user_id))


async def new_event(session, owner=None, **fields) -> EventRecord:
    return await service.create(session, owner or await make_user(session, role="admin"), EventCreate(**{**LONDON, **fields}), NOW, sweep=False)


async def approved_finance(session, event, admin_actor):
    row = await approvals.request(session, event, admin_actor, kind="finance", amount_cents=3_350_000, currency="USD", description="Sponsorship", note=None, now=NOW)
    await approvals.decide(session, row.id, admin_actor, decision="approve", reason=None, now=NOW)
    return row


async def test_a_new_event_starts_proposed_with_the_new_fields_and_old_rows_keep_working(db_session):
    event = await new_event(db_session, type="roundtable", owner_id=None)
    assert (event.status, event.type, event.workspace, event.currency, event.expected_cost_cents) == ("Proposed", "roundtable", "sales", "USD", 3_350_000)
    await service.change(db_session, event.id, EventChange(city="Paris", type="webinar"), NOW)
    assert (event.city, event.type) == ("Paris", "webinar")
    assert next(row for row in await service.list_events(db_session) if row.id == event.id).status == "Proposed"


async def test_stages_move_one_at_a_time_forward_and_back_only_with_a_reason_and_are_logged(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    await grant_go(db_session, event)
    with pytest.raises(Unprocessable, match="one stage at a time"):
        await stages.move(db_session, event, "Quoted", admin, NOW)
    await stages.move(db_session, event, "Qualified", admin, NOW)
    with pytest.raises(Unprocessable, match="Say why"):
        await stages.move(db_session, event, "Proposed", admin, NOW)
    await stages.move(db_session, event, "Proposed", admin, NOW, reason="Wrong date")
    rows = (await db_session.scalars(select(EventStatusHistoryRecord).where(EventStatusHistoryRecord.event_id == event.id).order_by(EventStatusHistoryRecord.changed_at))).all()
    assert [(r.from_status, r.to_status, r.reason) for r in rows] == [("Proposed", "Qualified", None), ("Qualified", "Proposed", "Wrong date")]


async def test_confirmed_needs_a_recorded_finance_approval_and_an_attached_agreement(db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id)
    await grant_go(db_session, event)
    for status in ("Qualified", "Quoted", "Approved"):
        await stages.move(db_session, event, status, admin_id, NOW)
    with pytest.raises(Unprocessable, match="finance approval and the agreement attached"):
        await stages.move(db_session, event, "Confirmed", admin_id, NOW)
    await approved_finance(db_session, event, admin)
    with pytest.raises(Unprocessable, match="agreement attached"):
        await stages.move(db_session, event, "Confirmed", admin_id, NOW)
    await documents.link(db_session, event.id, kind="agreement", filename="Agreement.pdf", url="https://drive.google.com/file/d/abc/view", drive_file_id="abc", content_type="application/pdf", user_id=admin_id, by_name="A", now=NOW)
    await stages.move(db_session, event, "Confirmed", admin_id, NOW)
    assert event.status == "Confirmed"


async def test_an_archived_agreement_does_not_count_and_a_finance_approval_must_be_approved(db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id)
    doc = await documents.link(db_session, event.id, kind="agreement", filename="A.pdf", url="https://drive.example/a", drive_file_id=None, content_type=None, user_id=admin_id, by_name=None, now=NOW)
    await documents.archive(db_session, event.id, doc.id, NOW)
    row = await approvals.request(db_session, event, admin, kind="finance", amount_cents=None, currency=None, description=None, note=None, now=NOW)
    assert await stages.confirmed_gate(db_session, event) == ["a finance approval", "the agreement attached"]
    await approvals.decide(db_session, row.id, admin, decision="reject", reason="Over budget", now=NOW)
    assert "a finance approval" in await stages.confirmed_gate(db_session, event)


async def test_documents_are_links_of_a_known_kind(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    for kind, url in (("invoice", "https://x.example/f"), ("quote", "http://x.example/f")):
        with pytest.raises(Unprocessable):
            await documents.link(db_session, event.id, kind=kind, filename="f", url=url, drive_file_id=None, content_type=None, user_id=admin, by_name=None, now=NOW)
    await documents.link(db_session, event.id, kind="quote", filename="Quote", url="https://drive.example/q", drive_file_id="q", content_type=None, user_id=admin, by_name="A", now=NOW)
    assert [d.kind for d in await documents.listing(db_session, event.id)] == ["quote"]


async def test_the_approval_chain_is_configured_data_and_answers_in_order(db_session):
    first, second, outsider = (await make_user(db_session, role="marketing_head"), await make_user(db_session, role="admin"), await make_user(db_session, role="ae"))
    admin = await actor_of(db_session, second)
    assert (await config.get(db_session))["approval_chain"] == {}  # nobody is named by default
    await config.save(db_session, second, approval_chain={"commercial": [{"user_id": str(first)}, {"user_id": str(second)}]}, tasks_enabled=None, now=NOW)
    event = await new_event(db_session, second)
    row = await approvals.request(db_session, event, await actor_of(db_session, outsider, "ae"), kind="commercial", amount_cents=100, currency="usd", description="Booth", note="n", now=NOW)
    assert (row.currency, row.chain) == ("USD", [{"user_id": str(first)}, {"user_id": str(second)}])
    with pytest.raises(Forbidden):  # an admin can't jump the queue: it's the first approver's turn
        await approvals.decide(db_session, row.id, admin, decision="go", reason=None, now=NOW)
    head = await actor_of(db_session, first, "marketing_head")
    assert [str(u) for u in await approvals.current_approvers(db_session, row)] == [str(first)]
    await approvals.decide(db_session, row.id, head, decision="go_with_changes", reason="Cap the crew costs", now=NOW)
    assert (row.status, row.step) == ("waiting", 1)
    await approvals.decide(db_session, row.id, admin, decision="go", reason=None, now=NOW)
    assert (row.status, row.outcome) == ("approved", "go")


async def test_with_no_chain_any_admin_answers_in_one_step_and_reasons_are_required(db_session):
    admin_id, ae_id = await make_user(db_session, role="admin"), await make_user(db_session, role="ae")
    admin, ae = await actor_of(db_session, admin_id), await actor_of(db_session, ae_id, "ae")
    event = await new_event(db_session, admin_id)
    row = await approvals.request(db_session, event, ae, kind="qualification", amount_cents=None, currency=None, description=None, note=None, now=NOW)
    with pytest.raises(Unprocessable, match="already"):
        await approvals.request(db_session, event, ae, kind="qualification", amount_cents=None, currency=None, description=None, note=None, now=NOW)
    with pytest.raises(Forbidden):
        await approvals.decide(db_session, row.id, ae, decision="approve", reason=None, now=NOW)
    for decision in ("reject", "no_go", "more_info", "go_with_changes"):
        with pytest.raises(Unprocessable, match="Say why"):
            await approvals.decide(db_session, row.id, admin, decision=decision, reason=" ", now=NOW)
    await approvals.decide(db_session, row.id, admin, decision="more_info", reason="Which accounts?", now=NOW)
    assert row.status == "more_info"
    await approvals.answer_more_info(db_session, row.id, ae, note="Twelve of ours attend", now=NOW)
    assert row.status == "waiting" and "Twelve" in row.note
    await approvals.decide(db_session, row.id, admin, decision="no_go", reason="Not our buyers", now=NOW)
    assert (row.status, row.outcome) == ("rejected", "no_go")


async def test_a_small_expense_request_carries_an_amount_a_description_and_a_note(db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id)
    with pytest.raises(Unprocessable, match="what the money is for"):
        await approvals.request(db_session, event, admin, kind="expense", amount_cents=112_800, currency="GBP", description=" ", note=None, now=NOW)
    first = await approvals.request(db_session, event, admin, kind="expense", amount_cents=112_800, currency="GBP", description="Booth setup and AV", note="All in", now=NOW)
    second = await approvals.request(db_session, event, admin, kind="expense", amount_cents=1_500_000, currency="INR", description="Gift kits", note=None, now=NOW)  # several at once are fine
    assert first.id != second.id and (first.amount_cents, first.currency) == (112_800, "GBP")
    await approvals.withdraw(db_session, second.id, admin)
    assert second.status == "withdrawn"
    assert await approvals.has_finance_approval(db_session, event.id) is False  # an expense is not the finance gate


async def test_the_default_checklist_holds_the_contract_questions_as_required_items_and_generates_once(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    assert await checklist.generate(db_session, event, NOW) == len(v.DEFAULT_TEMPLATE)
    assert await checklist.generate(db_session, event, NOW) == 0  # deterministic and idempotent
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    contract = [i for i in items.values() if i.group == "Contract review"]
    assert {i.template_key for i in contract} == {"contract_signatory", "contract_payment_routing", "contract_cost_caps", "contract_exclusions", "contract_vat"}
    assert all(i.required and i.stage == "Quoted" for i in contract)
    assert items["travellers"].due_date == date(2026, 12, 1) - timedelta(days=30) and items["travellers"].owner_id == owner


async def test_a_stage_cannot_close_while_a_required_item_is_open_and_the_error_lists_them(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    await grant_go(db_session, event)
    await checklist.generate(db_session, event, NOW)
    with pytest.raises(Unprocessable, match="Proposed can't close while required checklist items are open: Record the expected cost"):
        await stages.move(db_session, event, "Qualified", admin, NOW)
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    await checklist.change(db_session, event, items["expected_cost"].id, {"status": "covered_by_package"}, NOW)
    await stages.move(db_session, event, "Qualified", admin, NOW)
    await checklist.change(db_session, event, items["quote_requested"].id, {"status": "done"}, NOW)
    await stages.move(db_session, event, "Quoted", admin, NOW)
    with pytest.raises(Unprocessable, match="Who signs.*VAT"):
        await stages.move(db_session, event, "Approved", admin, NOW)
    assert items["quote_requested"].done_at == NOW


async def test_template_rows_in_settings_replace_the_default(db_session):
    from gtm.modules.events.models import EventChecklistTemplateRecord as T

    admin = await make_user(db_session, role="admin")
    await db_session.execute(text("DELETE FROM event_checklist_templates WHERE type = 'webinar'"))  # the shipped webinar rows (migration 626) are replaced by Settings' own
    db_session.add(T(type="webinar", stage="Proposed", key="slides", label="Slides ready", offset_days=7, owner_function="content", required=True, sort=1))
    event = await new_event(db_session, admin, type="webinar")
    await checklist.generate(db_session, event, NOW)
    assert [(i.template_key, i.due_date) for i in await checklist.items(db_session, event.id)] == [("slides", date(2026, 11, 24))]
    other = await new_event(db_session, admin, name="Other", type="tradeshow")
    assert await checklist.generate(db_session, other, NOW) == len(v.DEFAULT_TEMPLATE)


async def test_items_route_to_the_member_with_the_function_and_tasks_are_off_until_switched_on(db_session):
    owner, content = await make_user(db_session, role="admin"), await make_user(db_session, role="marketing")
    await db_session.execute(text("UPDATE users SET function = CAST(:f AS jsonb) WHERE id = :id"), {"f": '["content", "events"]', "id": content})
    event = await new_event(db_session, owner)
    await checklist.generate(db_session, event, NOW)
    items = await checklist.items(db_session, event.id)
    assert {i.owner_id for i in items if i.template_key == "travellers"} == {content}
    assert {i.owner_id for i in items if i.template_key == "contract_vat"} == {owner}  # 'finance' is no member's function: the event owner gets it
    assert (await db_session.scalars(select(task_table.c.id).where(task_table.c.entity_id == event.id))).all() == []
    await config.save(db_session, owner, approval_chain=None, tasks_enabled=True, now=NOW)
    made = len((await db_session.scalars(select(task_table.c.id).where(task_table.c.entity_id == event.id))).all())  # switching on swept the event
    assert made == len([i for i in items if i.due_date]) and await checklist.sync_tasks(db_session, event, NOW) == 0  # one task per dated item, however often (undated items get none)
    first = next(i for i in items if i.template_key == "travellers")
    await checklist.change(db_session, event, first.id, {"status": "done"}, NOW)
    status = await db_session.scalar(select(task_table.c.status).where(task_table.c.system_key.in_((checklist.task_key(first.id), checklist.task_key(first.id) + checklist.CLOSED_BY_ITEM))))  # the item closed it, so it gave up its key
    assert status == "completed"


async def test_confirming_runs_the_registered_hook_and_a_failing_hook_never_blocks_it(db_session, monkeypatch):
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id)
    await grant_go(db_session, event)
    for status in ("Qualified", "Quoted", "Approved"):
        await stages.move(db_session, event, status, admin_id, NOW)
    await approved_finance(db_session, event, admin)
    await documents.link(db_session, event.id, kind="agreement", filename="A", url="https://drive.example/a", drive_file_id=None, content_type=None, user_id=admin_id, by_name=None, now=NOW)
    seen = []

    async def boom(session, e, now):
        seen.append(e.id)
        raise RuntimeError("later phase broke")

    monkeypatch.setattr(hooks, "ON_CONFIRMED", [boom])
    await stages.move(db_session, event, "Confirmed", admin_id, NOW)
    assert seen == [event.id] and event.status == "Confirmed"


async def test_the_weekly_status_counts_done_open_and_overdue_by_stage_and_names_the_next_approvals(db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id, date_start=date(2026, 11, 20), date_end=date(2026, 11, 21))
    await checklist.generate(db_session, event, NOW)
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    await checklist.change(db_session, event, items["travellers"].id, {"status": "done"}, NOW)
    await checklist.change(db_session, event, items["shipping"].id, {"due_date": date(2026, 11, 1)}, NOW)
    await approvals.request(db_session, event, admin, kind="expense", amount_cents=500, currency="USD", description="Shipping", note=None, now=NOW)
    out = await summary.of(db_session, event, date(2026, 11, 15))
    assert out["stages"]["Confirmed"]["done"] == 1 and out["stages"]["Confirmed"]["overdue"] >= 1
    assert out["done"] + out["open"] == len(v.DEFAULT_TEMPLATE) and out["days_to_start"] == 5
    assert [a["description"] for a in out["next_approvals"]] == ["Shipping"]


async def test_payables_are_provision_only_a_table_a_read_and_no_way_to_create_or_send(api, db_session):
    admin_id = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin_id)
    db_session.add(EventPayableRecord(event_id=event.id, amount_cents=112_800, currency="GBP"))
    await db_session.flush()
    headers = bearer(token_for(admin_id, role="admin"))
    rows = (await api.get(f"/api/v2/events/{event.id}/payables", headers=headers)).json()
    assert [(r["amount_cents"], r["status"]) for r in rows] == [(112_800, "pending")]
    assert (await api.post(f"/api/v2/events/{event.id}/payables", json={"amount_cents": 1}, headers=headers)).status_code == 405
    columns = {c.name for c in EventPayableRecord.__table__.columns}
    assert not columns & {"payment_link", "bank_account", "iban", "invoice_number"}


async def test_the_studio_slot_is_registered_off_and_a_run_only_suggests_and_adds_nothing(db_session):
    admin = await make_user(db_session, role="admin")
    slot = await db_session.get(StudioJobSlotRecord, checklist_run.SLOT)
    assert slot is not None and slot.enabled is False and slot.ready is False
    event = await new_event(db_session, admin)
    with pytest.raises(Exception, match="switched off"):
        await checklist_run.queue(db_session, event, NOW)
    await checklist.generate(db_session, event, NOW)
    run = StudioRunRecord(id=__import__("uuid").uuid4(), job_slot=checklist_run.SLOT, status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(event.id)})
    db_session.add(run)
    payload = await checklist_run.build(db_session, run, NOW)
    assert '"template_key": "tradeshow"' in payload["data"] and str(event.id) in payload["data"]
    sent = __import__("json").loads(payload["data"])
    assert {i["key"] for i in sent["template_items"]} == {i["key"] for i in v.DEFAULT_TEMPLATE} and set(sent["template_items"][0]) == {"key", "stage", "label", "required"}
    assert "date_end" in sent["event"]
    before = [(i.template_key, i.status) for i in await checklist.items(db_session, event.id)]
    out = {"items": [{"key": "booth_plan", "stage": "Confirmed", "title": "x", "state": "covered_by_package"}, {"key": "badges", "stage": "Confirmed", "title": "Print badges", "owner_function": "events", "due_date": "2026-11-27", "required": False, "state": "open"}, {"key": "junk", "stage": "Nope", "title": "x"}]}
    await checklist_run.finish(db_session, run, status="succeeded", output=out, error=None, now=NOW)
    # Nothing was added, covered or changed: the extra item is only kept on the run for a person to add.
    assert [(i.template_key, i.status) for i in await checklist.items(db_session, event.id)] == before
    assert [s["key"] for s in run.counts["suggested"]] == ["badges"] and run.counts["suggested"][0]["due_date"] == "2026-11-27"
    await checklist_run.finish(db_session, run, status="succeeded", output=out, error=None, now=NOW)  # a second delivery changes nothing
    assert len(await checklist.items(db_session, event.id)) == len(v.DEFAULT_TEMPLATE)


async def test_the_two_alert_rules_ship_off_and_follow_the_chain(db_session, api):
    from gtm.modules.alerts.catalog import BY_KEY

    assert not BY_KEY["approval_waiting"].starts_on and not BY_KEY["checklist_overdue"].starts_on
    admin_id, owner, head, boss = (await make_user(db_session, role="admin"), await make_user(db_session, role="marketing"), await make_user(db_session, role="marketing_head"), await make_user(db_session, role="ceo"))
    admin_headers = bearer(token_for(admin_id, role="admin"))
    assert not [a for a in await due_alerts(db_session) if a.kind in ("approval_waiting", "checklist_overdue")]  # off
    event = await new_event(db_session, admin_id, date_start=date.today() + timedelta(days=30), date_end=date.today() + timedelta(days=32))
    await checklist.generate(db_session, event, datetime.utcnow())
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "travellers")
    await checklist.change(db_session, event, item.id, {"owner_id": owner, "due_date": date.today() - timedelta(days=4)}, datetime.utcnow())
    await config.save(db_session, admin_id, approval_chain={"expense": [{"user_id": str(head)}]}, tasks_enabled=None, now=NOW)
    await approvals.request(db_session, event, await actor_of(db_session, owner, "marketing"), kind="expense", amount_cents=100, currency=None, description="Gifts", note=None, now=datetime.utcnow() - timedelta(days=2))
    rule = {"enabled": True, "settings": {"owner_after_days": 1, "first_after_days": 3, "first_notify": [str(head)], "last_after_days": 7, "last_notify": [str(boss)]}}
    assert (await api.put("/api/v2/alerts/rules/checklist_overdue", json=rule, headers=admin_headers)).status_code == 200
    assert (await api.put("/api/v2/alerts/rules/approval_waiting", json={"enabled": True, "settings": {"after_hours": 24, "notify": []}}, headers=admin_headers)).status_code == 200
    alerts = await due_alerts(db_session)
    late = {(a.user_id, a.dedup_key.rsplit(":", 1)[1]) for a in alerts if a.kind == "checklist_overdue" and f":{item.id}:" in a.dedup_key}
    assert late == {(owner, "owner"), (head, "first")}  # four days late: the owner, then the first step; the last step is not yet
    assert [a.user_id for a in alerts if a.kind == "approval_waiting"] == [head]
    # A sales-owned item follows the sales chain: its own first step, not the marketing head.
    await checklist.change(db_session, event, item.id, {"owner_kind": "sales"}, datetime.utcnow())
    rule["settings"].update({"sales_first_notify": [str(admin_id)], "sales_last_notify": []})
    assert (await api.put("/api/v2/alerts/rules/checklist_overdue", json=rule, headers=admin_headers)).status_code == 200
    late = {(a.user_id, a.dedup_key.rsplit(":", 1)[1]) for a in await due_alerts(db_session) if a.kind == "checklist_overdue" and f":{item.id}:" in a.dedup_key}
    assert (admin_id, "first") in late and (head, "first") not in late


async def test_creating_and_editing_events_is_a_capability_for_marketing_and_settings_stay_with_sourcing(api, db_session):
    marketing, ae = await make_user(db_session, role="marketing"), await make_user(db_session, role="ae")
    body = {"name": "Roundtable", "type": "roundtable", "city": "Austin"}
    created = await api.post("/api/v2/events", json=body, headers=bearer(token_for(marketing, role="marketing")))
    assert created.status_code == 201 and created.json()["items"][0]["status"] == "Proposed"
    from gtm.platform.identity import CAPABILITY_DEFAULTS

    assert {role for role, caps in CAPABILITY_DEFAULTS.items() if caps["manage_events"]} == {"marketing", "marketing_head"}  # AEs and SDRs read events but do not edit them
    assert not CAPABILITY_DEFAULTS["ae"]["manage_sourcing"]  # and sales users did not get sourcing setup to do it
    event_id = created.json()["items"][0]["id"]
    assert (await api.patch(f"/api/v2/events/{event_id}", json={"city": "Dallas"}, headers=bearer(token_for(ae, role="ae")))).status_code == 403  # an AE reads but does not edit
    assert (await api.get(f"/api/v2/events/{event_id}/detail", headers=bearer(token_for(ae, role="ae")))).status_code == 200
    assert (await api.delete(f"/api/v2/events/{event_id}", headers=bearer(token_for(marketing, role="marketing")))).status_code == 403  # deleting stays with sourcing setup
    assert (await api.put("/api/v2/events/config", json={"tasks_enabled": True}, headers=bearer(token_for(marketing, role="marketing")))).status_code == 403
    assert (await api.put("/api/v2/events/settings", json={"weekly_enabled": True}, headers=bearer(token_for(marketing, role="marketing")))).status_code == 403


async def test_the_event_page_reads_and_moves_through_the_api(api, db_session):
    admin_id = await make_user(db_session, role="admin")
    headers = bearer(token_for(admin_id, role="admin"))
    event = await new_event(db_session, admin_id)
    await grant_go(db_session, event)
    detail = (await api.get(f"/api/v2/events/{event.id}/detail", headers=headers)).json()
    assert detail["stages"] == list(v.STATUSES) and detail["next_status"] == "Qualified" and detail["can_edit"] is True
    assert [t["key"] for t in detail["tabs"]] == ["accounts", "logistics", "leads", "results"] and detail["fit_summary"] is None
    moved = await api.post(f"/api/v2/events/{event.id}/status", json={"to_status": "Qualified"}, headers=headers)
    assert moved.status_code == 200 and moved.json()["history"][0]["to_status"] == "Qualified"
    assert (await api.post(f"/api/v2/events/{event.id}/status", json={"to_status": "Approved"}, headers=headers)).status_code == 422
    ask = await api.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "expense", "amount_cents": 5000, "currency": "USD", "description": "Cue cards", "note": "ok"}, headers=headers)
    approval = ask.json()["approvals"][0]
    assert approval["can_decide"] is True and approval["steps"] == 1
    decided = await api.post(f"/api/v2/events/approvals/{approval['id']}/decide", json={"decision": "approve"}, headers=headers)
    assert decided.json()["approvals"][0]["status"] == "approved"
    doc = await api.post(f"/api/v2/events/{event.id}/documents", json={"kind": "quote", "filename": "Quote.pdf", "url": "https://drive.example/q"}, headers=headers)
    assert doc.status_code == 201
    listed = (await api.post(f"/api/v2/events/{event.id}/checklist/generate", headers=headers)).json()
    assert len(listed) == len(v.DEFAULT_TEMPLATE)
    summary_ = (await api.get(f"/api/v2/events/{event.id}/status-summary", headers=headers)).json()
    assert summary_["open"] == len(v.DEFAULT_TEMPLATE) and summary_["status"] == "Qualified"


async def test_no_secrets_or_event_data_are_in_the_migration_or_code():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    text_ = (root / "alembic/versions/532_events_foundation.py").read_text() + (root / "gtm/modules/events/vocabulary.py").read_text()
    for banned in ("London", "Raghav", "Rakesh", "Satish", "Encore", "InterContinental"):
        assert banned not in text_


async def test_item_history_is_kept_with_comments_reopens_reassignments_and_handoffs(db_session):
    from gtm.modules.events.models import EventChecklistItemHistoryRecord as H

    owner, other = await make_user(db_session, role="admin"), await make_user(db_session, role="marketing")
    event = await new_event(db_session, owner)
    await checklist.generate(db_session, event, NOW)
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "shipping")
    await checklist.change(db_session, event, item.id, {"status": "done"}, NOW, actor_id=owner, comment="Sent by courier")
    await checklist.change(db_session, event, item.id, {"status": "pending"}, NOW + timedelta(hours=1), actor_id=owner)
    await checklist.change(db_session, event, item.id, {"owner_id": other, "owner_kind": "sales"}, NOW + timedelta(hours=2), actor_id=owner)
    await checklist.comment(db_session, event, item.id, "Waiting on the organiser", other, NOW + timedelta(hours=3))
    rows = (await db_session.scalars(select(H).where(H.item_id == item.id).order_by(H.at))).all()
    assert [r.kind for r in rows] == ["status", "reopened", "reassigned", "handoff", "comment"]
    assert rows[0].comment == "Sent by courier" and rows[0].actor_id == owner  # who, when and the comment stay on the done entry
    assert (rows[3].from_value, rows[3].to_value, rows[3].comment) == ("marketing", "sales", "state: pending")
    assert item.done_at is None and item.done_by_id is None  # reopened
    with pytest.raises(Unprocessable):
        await checklist.comment(db_session, event, item.id, " ", other, NOW)


async def test_progress_overall_by_stage_and_by_area_and_the_list_line(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    await checklist.generate(db_session, event, NOW)
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    await checklist.change(db_session, event, items["travellers"].id, {"status": "done"}, NOW)
    await checklist.change(db_session, event, items["contract_vat"].id, {"status": "covered_by_package"}, NOW)
    out = checklist.progress(await checklist.items(db_session, event.id))
    assert out["overall"]["done"] == 2 and out["overall"]["total"] == len(v.DEFAULT_TEMPLATE)
    assert out["by_stage"]["Quoted"] == {"done": 1, "total": 5, "percent": 20}
    assert out["by_area"]["finance"]["done"] == 1 and out["by_area"]["events"]["done"] == 1
    row = next(r for r in await service.list_events(db_session) if r.id == event.id)
    assert (row.progress_done, row.progress_total) == (2, len(v.DEFAULT_TEMPLATE))


async def test_a_task_completed_from_my_day_shows_on_the_event_with_who_and_when(db_session):
    owner = await make_user(db_session, role="marketing")
    await db_session.execute(text("UPDATE users SET function = '[\"events\"]'::jsonb WHERE id = :id"), {"id": owner})
    event = await new_event(db_session, owner)
    await config.save(db_session, owner, approval_chain=None, tasks_enabled=True, now=NOW)
    await checklist.generate(db_session, event, NOW)
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "gifts")
    key = checklist.task_key(item.id)
    await db_session.execute(text("UPDATE tasks SET status = 'completed', completed_at = :at WHERE system_key = :key"), {"at": NOW + timedelta(days=1), "key": key})
    assert await checklist.reconcile_from_tasks(db_session, event, NOW + timedelta(days=2)) == 1
    assert (item.status, item.done_by_id, item.done_at) == ("done", owner, NOW + timedelta(days=1))
    assert await checklist.reconcile_from_tasks(db_session, event, NOW + timedelta(days=2)) == 0
    views = await detail_views(db_session, event)
    mine = next(v_ for v_ in views if v_.id == item.id)
    assert mine.bucket == "done" and mine.history[-1].source == "task" and mine.done_by.id == owner


async def detail_views(session, event):
    from gtm.modules.events import detail

    return await detail.checklist_views(session, event, date.today())


async def test_buckets_split_due_overdue_and_not_ready_and_alerts_are_written_on_the_item(db_session, api):
    from gtm.modules.events.models import EventChecklistItemHistoryRecord as H

    owner, head = await make_user(db_session, role="marketing"), await make_user(db_session, role="marketing_head")
    admin_id = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner, date_start=date.today() + timedelta(days=90), date_end=date.today() + timedelta(days=91))
    await checklist.generate(db_session, event, datetime.utcnow())
    views = {x.template_key: x for x in await detail_views(db_session, event)}
    assert views["fit_summary"].bucket == "due" and views["travellers"].bucket == "not_ready"
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "fit_summary")
    await checklist.change(db_session, event, item.id, {"due_date": date.today() - timedelta(days=4)}, datetime.utcnow())
    assert {x.template_key: x for x in await detail_views(db_session, event)}["fit_summary"].bucket == "overdue"
    headers = bearer(token_for(admin_id, role="admin"))
    rule = {"enabled": True, "settings": {"owner_after_days": 1, "first_after_days": 3, "first_notify": [str(head)], "last_after_days": 7, "last_notify": []}}
    assert (await api.put("/api/v2/alerts/rules/checklist_overdue", json=rule, headers=headers)).status_code == 200
    await due_alerts(db_session)
    await due_alerts(db_session)  # run again: each nudge is written once
    rows = (await db_session.scalars(select(H).where(H.item_id == item.id, H.source == "alert"))).all()
    assert sorted(r.kind for r in rows) == ["escalation", "nudge"]
