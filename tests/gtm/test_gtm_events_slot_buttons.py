"""Events E7: the seven slot buttons. The slot-status read, the new checklist endpoint, fit scoring in chunks of 50, and Not needed on a checklist item."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from sqlalchemy import select

from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import checklist, checklist_run, slot_status
from gtm.modules.events.accounts_models import EventFitRecord
from gtm.modules.events.models import EventParticipationRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_events_foundation import new_event

NOW = datetime(2026, 11, 16, 12, 0)
V2 = "/api/v2/events"


async def switch_on(session, key: str) -> None:
    slot = await session.get(StudioJobSlotRecord, key)
    slot.enabled, slot.studio_id = True, "agent-1"
    await session.flush()


async def test_slot_status_lists_the_nine_slots_off_with_the_reason_and_writes_nothing(api, db_session):
    admin = await make_user(db_session, role="admin")
    headers = bearer(token_for(admin, role="admin"))
    rows = (await api.get(f"{V2}/slot-status", headers=headers)).json()
    assert [r["slot"] for r in rows] == ["events.checklist", "events.brief_pack", "events.debrief", "events.fit_score", "events.goodies_qty", "events.not_attending_rank", "events.pass_suggestions", "events.review", "events.fit_research"]
    assert all(r["ready"] is False and r["reason"] == "Agent not set up" for r in rows)
    await switch_on(db_session, "events.fit_score")
    on = {r.slot: r for r in await slot_status.statuses(db_session)}
    assert on["events.fit_score"].ready and on["events.fit_score"].reason is None and not on["events.debrief"].ready
    assert (await api.put(f"{V2}/slot-status", json={}, headers=headers)).status_code == 405  # read-only


async def test_the_checklist_endpoint_is_refused_while_off_and_then_only_suggests(api, db_session):
    admin = await make_user(db_session, role="admin")
    head = bearer(token_for(admin, role="admin"))
    event = await new_event(db_session, admin)
    await checklist.generate(db_session, event, NOW)
    assert (await api.post(f"{V2}/{event.id}/checklist/tailor", headers=head)).status_code == 409
    assert (await api.get(f"{V2}/{event.id}/checklist/suggestions", headers=head)).json()["status"] == "none"
    await switch_on(db_session, "events.checklist")
    before = [(i.template_key, i.status) for i in await checklist.items(db_session, event.id)]
    started = await api.post(f"{V2}/{event.id}/checklist/tailor", headers=head)
    assert started.status_code == 202
    assert (await api.post(f"{V2}/{event.id}/checklist/tailor", headers=head)).status_code == 409  # already running
    run = await db_session.get(StudioRunRecord, uuid.UUID(started.json()["run_id"]))
    assert run.job_slot == "events.checklist" and run.started_by_id == admin
    out = {"items": [{"key": "badges", "stage": "Confirmed", "title": "Print badges", "owner_function": "events", "due_date": "2026-11-27", "state": "open"}, {"key": "booth_plan", "stage": "Confirmed", "title": "dup", "state": "open"}]}
    await checklist_run.finish(db_session, run, status="succeeded", output=out, error=None, now=NOW)
    shown = (await api.get(f"{V2}/{event.id}/checklist/suggestions", headers=head)).json()
    assert shown["status"] == "succeeded" and [i["key"] for i in shown["items"]] == ["badges"]
    assert [(i.template_key, i.status) for i in await checklist.items(db_session, event.id)] == before  # nothing was added
    added = await api.post(f"{V2}/{event.id}/checklist", json={"stage": "Confirmed", "label": "Print badges"}, headers=head)
    assert added.status_code == 201
    assert (await api.get(f"{V2}/{event.id}/checklist/suggestions", headers=head)).json()["items"] == []  # added by a person: no longer a suggestion


async def test_the_checklist_endpoint_follows_the_edit_rule_of_its_neighbours(api, db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    await switch_on(db_session, "events.checklist")
    reader = await make_user(db_session, role="ae")
    assert (await api.post(f"{V2}/{event.id}/checklist/tailor", headers=bearer(token_for(reader, role="ae")))).status_code == 403
    assert (await api.get(f"{V2}/{event.id}/checklist/suggestions", headers=bearer(token_for(reader, role="ae")))).status_code == 200


async def test_not_needed_closes_the_item_and_its_task_counts_as_done_and_is_never_a_delete(api, db_session):
    admin = await make_user(db_session, role="admin")
    head = bearer(token_for(admin, role="admin"))
    event = await new_event(db_session, admin)
    await checklist.generate(db_session, event, NOW)
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "gifts")
    await checklist.change(db_session, event, item.id, {"owner_id": admin}, NOW)
    from gtm.modules.events import config

    await config.save(db_session, admin, approval_chain=None, tasks_enabled=True, now=NOW)
    await checklist.sync_tasks(db_session, event, NOW)
    key = checklist.task_key(item.id)
    assert (await db_session.execute(select(task_table.c.status).where(task_table.c.system_key == key))).scalar() == "open"
    total = len(await checklist.items(db_session, event.id))
    out = await api.patch(f"{V2}/{event.id}/checklist/{item.id}", json={"status": "not_needed", "comment": "Not giving gifts at this one"}, headers=head)
    assert out.status_code == 200
    row = next(r for r in out.json() if r["id"] == str(item.id))
    assert (row["status"], row["bucket"]) == ("not_needed", "done") and row["done_at"] is not None
    # A task the item itself closed gives up its key (":closed"), so look under both.
    closed = select(task_table.c.status).where(task_table.c.system_key.in_([key, key + checklist.CLOSED_BY_ITEM]))
    assert (await db_session.execute(closed)).scalar() == "completed"
    assert len(out.json()) == total  # the row stays: there is no delete
    assert (await api.delete(f"{V2}/{event.id}/checklist/{item.id}", headers=head)).status_code == 405
    reopened = await api.patch(f"{V2}/{event.id}/checklist/{item.id}", json={"status": "pending"}, headers=head)
    assert next(r for r in reopened.json() if r["id"] == str(item.id))["status"] == "pending"


async def participants(session, event, n: int) -> list[uuid.UUID]:
    ids = []
    for i in range(n):
        company = await make_account(session, name=f"Company {i}", domain=f"c{i}.example.com")
        session.add(EventParticipationRecord(event_id=event.id, company_id=company, edition_year=2026, role="sponsor", confirmed=True, rejected=False))
        ids.append(company)
    await session.flush()
    return ids


def answer(ids: list[uuid.UUID], summary: dict, recommendation: str) -> dict:
    return {"summary": summary, "accounts": [{"company_id": str(i), "motion": "M1", "fit": "A", "persona_match": "champion", "reason": "x"} for i in ids], "recommendation": recommendation}


async def test_fit_scoring_runs_50_participants_at_a_time_and_merges_into_one_summary(api, db_session):
    admin = await make_user(db_session, role="admin")
    head = bearer(token_for(admin, role="admin"))
    event = await new_event(db_session, admin)
    ids = await participants(db_session, event, 120)
    assert await fit.fit_chunks(db_session, event.id) == 3
    await switch_on(db_session, fit.FIT_SLOT)
    started = await api.post(f"{V2}/{event.id}/fit/run", headers=head)
    assert started.status_code == 202
    first = await db_session.get(StudioRunRecord, uuid.UUID(started.json()["run_id"]))
    assert first.request["chunk"] == 0 and first.request["chunks"] == 3
    assert (await api.post(f"{V2}/{event.id}/fit/run", headers=head)).status_code == 409  # already running
    shown = (await api.get(f"{V2}/{event.id}/fit", headers=head)).json()
    assert (shown["running"], shown["parts_done"], shown["parts_total"]) == (True, 0, 3)

    seen: list[str] = []
    run, cursor = first, 0
    for part, (size, summary, text) in enumerate([(50, {"accounts": 50, "icp_accounts": 20, "avg_fit": 0.8, "by_motion": {"M1": 30}, "notes": ["a"]}, "Go"),
                                                  (50, {"accounts": 50, "icp_accounts": 10, "avg_fit": 0.4, "by_motion": {"M1": 5, "M2": 7}, "notes": ["a", "b"]}, "Go with care"),
                                                  (20, {"accounts": 20, "icp_accounts": 5, "avg_fit": 0.2, "by_motion": {"M2": 1}, "notes": []}, "Go")]):
        sent = json.loads((await fit.build_fit(db_session, run, NOW))["data"])
        assert len(sent["participants"]) == size and sent["part"] == {"chunk": part, "chunks": 3}
        assert not set(p["company_id"] for p in sent["participants"]) & set(seen)  # each participant is sent once
        seen += [p["company_id"] for p in sent["participants"]]
        await fit.finish_fit(db_session, run, status="succeeded", output=answer([uuid.UUID(p["company_id"]) for p in sent["participants"]], summary, text), error=None, now=NOW)
        cursor += size
        queued = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == fit.FIT_SLOT, StudioRunRecord.status == "queued", StudioRunRecord.id != run.id))).all()
        run.status = "succeeded"
        if part < 2:
            assert len(queued) == 1 and queued[0].request["chunk"] == part + 1 and queued[0].started_by_id == admin
            run = queued[0]
        else:
            assert queued == []  # the last part queues nothing
    assert len(seen) == 120 == len(set(seen))
    saved = (await db_session.scalars(select(EventFitRecord).where(EventFitRecord.event_id == event.id))).one()
    assert saved.summary["accounts"] == 120 and saved.summary["icp_accounts"] == 35 and saved.summary["by_motion"] == {"M1": 35, "M2": 8} and saved.summary["notes"] == ["a", "b"]
    assert 0.5 < saved.summary["avg_fit"] < 0.6  # weighted by participants, not a plain mean of the three parts
    assert len(saved.accounts) == 120 and saved.recommendation == "Go\n\nGo with care"
    done = (await api.get(f"{V2}/{event.id}/fit", headers=head)).json()
    assert done["scored"] and done["running"] is False and len(done["accounts"]) == 120


async def test_a_new_scoring_starts_a_new_summary_and_a_failed_part_queues_nothing(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    ids = await participants(db_session, event, 60)
    await switch_on(db_session, fit.FIT_SLOT)
    run = await fit.queue_fit(db_session, event, NOW)
    await fit.finish_fit(db_session, run, status="failed", output=answer(ids[:50], {"accounts": 50}, "x"), error="boom", now=NOW, partial=True)
    assert (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.status == "queued", StudioRunRecord.id != run.id))).all() == []
    again = StudioRunRecord(id=uuid.uuid4(), job_slot=fit.FIT_SLOT, status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(event.id), "chunk": 0, "chunks": 2})
    db_session.add(again)
    await fit.finish_fit(db_session, again, status="succeeded", output=answer(ids[:50], {"accounts": 7}, "fresh"), error=None, now=NOW)
    saved = (await db_session.scalars(select(EventFitRecord).where(EventFitRecord.event_id == event.id))).one()
    assert saved.summary == {"accounts": 7} and saved.recommendation == "fresh" and len(saved.accounts) == 50


def test_merge_summary_adds_counts_averages_decimals_and_keeps_text():
    merged = fit.merge_summary({"n": 2, "rate": 1.0, "label": "first", "flag": True, "inner": {"a": 1}, "list": [1]}, {"n": 3, "rate": 0.0, "label": "later", "flag": False, "inner": {"a": 2, "b": 1}, "list": [1, 2], "new": 5}, 50, 50)
    assert merged == {"n": 5, "rate": 0.5, "label": "first", "flag": True, "inner": {"a": 3, "b": 1}, "list": [1, 2], "new": 5}


async def test_the_fit_read_names_each_scored_account_without_changing_the_stored_answer(api, db_session):
    admin = await make_user(db_session, role="admin")
    head = bearer(token_for(admin, role="admin"))
    event = await new_event(db_session, admin)
    ids = await participants(db_session, event, 2)
    await switch_on(db_session, fit.FIT_SLOT)
    run = await fit.queue_fit(db_session, event, NOW)
    out = answer(ids, {"icp_accounts": 2, "right_persona": 1, "in_crm": 0, "by_motion": {"M1": 2}}, "Go")
    out["accounts"].append({"company_id": "not-an-id", "motion": "M2", "fit": "C"})  # an odd answer from the agent is kept as it is
    await fit.finish_fit(db_session, run, status="succeeded", output=out, error=None, now=NOW)
    await db_session.commit()
    shown = (await api.get(f"{V2}/{event.id}/fit", headers=head)).json()
    assert [a.get("name") for a in shown["accounts"]] == ["Company 0", "Company 1", None]
    saved = (await db_session.scalars(select(EventFitRecord).where(EventFitRecord.event_id == event.id))).one()
    assert all("name" not in a for a in saved.accounts)
