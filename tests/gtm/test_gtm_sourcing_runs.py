"""A research run from button to queue, against a fake Studio: start, poll, gate, insert, recover, log."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations.studio import StudioClient, StudioError, StudioNotConnected
from gtm.modules.sourcing import events, ingest, runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingOtherRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

NOW = datetime(2026, 10, 30, 17, 0)  # Friday, 10:00 in Los Angeles.


def account(domain: str, company: str, **fields: Any) -> dict[str, Any]:
    return {"domain": domain, "company": company, "verdict": "Target", "tier": "A", "icp_fit": 8, "intent": 6, "confidence": "high", "reason": f"{company} fits", **fields}


def output(accounts: list[dict] | None = None, **fields: Any) -> dict[str, Any]:
    found = accounts or []
    return {
        "event": "run.completed", "run_id": "ex-1", "rounds": 2, "researched_count": 10, "qualified_count": len(found), "skipped_known_count": 3, "exa_fallbacks": 1,
        "sources_used": ["SRC-1"], "accounts": found, "cross_routed": [], "others": [], "health": {"ok": True, "issues": [], "shortfall": None}, **fields,
    }  # fmt: skip


class FakeStudio:
    def __init__(self) -> None:
        self.started: list[tuple[str, dict[str, Any]]] = []
        self.executions: dict[str, dict[str, Any]] = {}
        self.fail_start: Exception | None = None
        self.fail_read: Exception | None = None

    async def start(self, workflow_id: str, payload: dict[str, Any]) -> str:
        if self.fail_start:
            raise self.fail_start
        self.started.append((workflow_id, payload))
        execution_id = f"ex-{len(self.started)}"
        self.executions[execution_id] = {"status": "running"}
        return execution_id

    async def execution(self, execution_id: str) -> dict[str, Any]:
        if self.fail_read:
            raise self.fail_read
        return self.executions[execution_id]

    async def workflow_exists(self, workflow_id: str) -> bool | None:
        return True

    def finish(self, execution_id: str, result: dict[str, Any], status: str = "succeeded") -> None:
        self.executions[execution_id] = {"status": status, "context": {"vars": {"publish": {"output": json.dumps(json.dumps(result))}}}}


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def run_through(session, studio: FakeStudio, motion: str = "M1", result: dict | None = None, now: datetime = NOW, **kwargs: Any) -> StudioRunRecord:
    run = await runs.queue_run(session, motion, **kwargs)
    await runs.tick(session, studio, now)
    await session.refresh(run)
    assert run.status == "running", run.error
    if result is not None:
        studio.finish(run.execution_id, result)
        await runs.tick(session, studio, now + timedelta(minutes=10))
        await session.refresh(run)
    return run


async def rows(session, **conditions: Any) -> list[SourcingAccountRecord]:
    stmt = select(SourcingAccountRecord).order_by(SourcingAccountRecord.created_at)
    for key, value in conditions.items():
        stmt = stmt.where(getattr(SourcingAccountRecord, key) == value)
    return list((await session.scalars(stmt)).all())


@pytest.mark.parametrize(
    "value",
    [
        {"accounts": []},
        '{"accounts": []}',
        json.dumps('{"accounts": []}'),
        '```json\n{"accounts": []}\n```',
        json.dumps('```json\n{"accounts": []}\n```'),
    ],
)
def test_output_parses_however_it_is_wrapped(value):
    assert ingest.parse_output(value) == {"accounts": []}


@pytest.mark.parametrize("value", ["not json", "[1, 2]", None, 7])
def test_unreadable_output_is_none(value):
    assert ingest.parse_output(value) is None


def test_final_output_prefers_publish_then_last_output():
    assert ingest.read_final({"context": {"vars": {"publish": {"output": '{"a": 1}'}}}, "lastOutput": '{"a": 2}'}) == {"a": 1}
    assert ingest.read_final({"context": {"vars": {}}, "lastOutput": '{"a": 2}'}) == {"a": 2}


async def test_payload_follows_the_contract(db_session, studio):
    await make_account(db_session, name="Known Co", domain="knownco.com")
    comeback = await make_account(db_session, name="Comeback", domain="comeback.com")
    await make_deal(db_session, comeback, stage="cold", stage_entered_at=NOW - timedelta(days=200))

    await run_through(db_session, studio, "M1")

    workflow_id, payload = studio.started[0]
    assert workflow_id == "6ae4de1829c58bb191244238"
    assert (payload["motion"], payload["target_qualified"], payload["max_researched"], payload["max_rounds"], payload["mock_run"]) == ("M1", 20, 60, 6, False)
    assert "knownco.com" in payload["known_domains"] and "Known Co" in payload["known_company_names"]
    assert "comeback.com" not in payload["known_domains"]
    data = json.loads(payload["data"])  # Nested objects go as a JSON string.
    assert data["category_map"] == []
    assert data["past_context"]["comeback.com"]["deals"][0]["stage"] == "COLD"


async def test_results_reach_the_queue_through_the_gate(db_session, studio):
    existing = await make_account(db_session, name="Syndigo", domain="syndigo.com")
    await make_account(db_session, name="Clarivate", domain="clarivate.com")
    result = output(
        [account("acme.com", "Acme"), account("syndigo.com", "Syndigo"), account("clari.com", "Clari", tier="B")],
        cross_routed=[account("midco.com", "MidCo", motion="M2", routed_from="M1"), account("partner.com", "Partner Co", motion="M3", routed_from="M1"), account("gone.com", "Gone", motion="Out")],
        others=[{"domain": "notthis.com", "company": "Not This", "verdict": "Non-target", "reason": "Too small"}],
    )  # fmt: skip

    run = await run_through(db_session, studio, "M1", result)

    assert run.status == "succeeded" and run.ingested_at is not None
    assert {row.domain: (row.motion, row.section, row.status) for row in await rows(db_session)} == {
        "acme.com": ("M1", "sales", "pending_review"),
        "clari.com": ("M1", "sales", "pending_review"),
        "midco.com": ("M2", "sales", "pending_review"),
        "partner.com": ("M3", "partner", "pending_review"),
    }
    clari = (await rows(db_session, domain="clari.com"))[0]
    assert clari.possible_duplicate and clari.duplicate_of_name == "Clarivate"
    assert run.skipped[0]["domain"] == "syndigo.com" and run.skipped[0]["reason"] == "skipped_duplicate" and run.skipped[0]["matched_id"] == str(existing)
    stored = {other.domain for other in (await db_session.scalars(select(SourcingOtherRecord))).all()}
    assert stored == {"notthis.com", "gone.com"}
    counts = run.counts
    assert (counts["rounds"], counts["researched_count"], counts["qualified_count"], counts["cross_routed_count"], counts["skipped_known_count"]) == (2, 10, 3, 3, 3)
    assert (counts["crm_duplicates_dropped"], counts["possible_duplicates"], counts["exa_fallbacks"], counts["sources_used"], counts["partial"]) == (1, 1, 1, ["SRC-1"], False)
    assert counts["duration_sec"] == 600


async def test_two_motions_finding_one_company_leave_one_row_with_both_notes(db_session, studio):
    await run_through(db_session, studio, "M1", output([account("shared.com", "Shared", reason="Enterprise fit")]))
    await run_through(db_session, studio, "M2", output([account("shared.com", "Shared", reason="Mid-market fit")]))

    found = await rows(db_session, domain="shared.com")
    assert len(found) == 1 and found[0].motion == "M1"
    assert [(note["motion"], note["reason"]) for note in found[0].routing_notes] == [("M1", "Enterprise fit"), ("M2", "Mid-market fit")]


async def test_the_same_company_twice_in_one_output_stands_once(db_session, studio):
    run = await run_through(db_session, studio, "M1", output([account("acme.com", "Acme"), account("acme.io", "Acme Inc")]))

    assert [row.domain for row in await rows(db_session)] == ["acme.com"]
    assert run.skipped[0]["match"] == "name_in_run"


async def test_taking_in_the_same_output_twice_changes_nothing(db_session, studio):
    result = output([account("acme.com", "Acme")], cross_routed=[account("midco.com", "MidCo", motion="M2", routed_from="M1")])
    run = await run_through(db_session, studio, "M1", result)
    await runs.tick(db_session, studio, NOW + timedelta(minutes=20))
    await ingest.apply(db_session, run, result, NOW.date())
    await db_session.flush()

    found = await rows(db_session)
    assert len(found) == 2
    assert all(len(row.routing_notes) == 1 for row in found)


async def test_failed_run_keeps_what_it_found(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    tally = {"accounts": [account("partial.com", "Partial")], "cross_routed": [], "others": [], "qualified_count": 1}
    studio.executions[run.execution_id] = {"status": "failed", "error": "AI step timed out", "context": {"vars": {"tally": {"output": json.dumps(tally)}}}}

    await runs.tick(db_session, studio, NOW + timedelta(minutes=30))
    await db_session.refresh(run)

    assert run.status == "failed" and run.error == "AI step timed out"
    assert run.counts["partial"] is True and run.counts["inserted"] == 1
    assert [row.domain for row in await rows(db_session)] == ["partial.com"]


async def test_run_past_the_timeout_ends_and_keeps_what_it_found(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    studio.executions[run.execution_id] = {"status": "running", "context": {"vars": {"tally": {"output": {"accounts": [account("slow.com", "Slow")]}}}}}

    await runs.tick(db_session, studio, NOW + timedelta(minutes=119))
    await db_session.refresh(run)
    assert run.status == "running"

    await runs.tick(db_session, studio, NOW + timedelta(minutes=121))
    await db_session.refresh(run)
    assert run.status == "failed" and "Timed out" in run.error and run.counts["partial"] is True
    assert [row.domain for row in await rows(db_session)] == ["slow.com"]


async def test_a_blip_reading_studio_keeps_the_run_going(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    studio.fail_read = StudioError("Studio answered 502 when reading an execution")

    await runs.tick(db_session, studio, NOW + timedelta(minutes=2))
    await db_session.refresh(run)
    assert run.status == "running" and "502" in run.error

    studio.fail_read = None
    studio.finish(run.execution_id, output([account("acme.com", "Acme")]))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=3))
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.error is None


async def test_without_credentials_a_run_says_so(db_session, studio):
    studio.fail_start = StudioNotConnected("Studio isn't connected: STUDIO_API_TOKEN isn't set")
    run = await runs.queue_run(db_session, "M1")

    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)

    assert run.status == "failed" and "isn't connected" in run.error


async def test_success_with_unreadable_output_fails_clearly(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    studio.executions[run.execution_id] = {"status": "succeeded", "lastOutput": "not json"}

    await runs.tick(db_session, studio, NOW + timedelta(minutes=2))
    await db_session.refresh(run)

    assert run.status == "failed" and "couldn't be read" in run.error


async def test_health_and_shortfall_are_kept(db_session, studio):
    issue = {"round": 2, "step": "research", "type": "script_error", "source_id": "SRC-1", "tool": "exa", "error": "boom", "recovered": True}
    result = output([account("acme.com", "Acme")], health={"ok": False, "issues": [issue], "shortfall": {"target": 20, "found": 1}})

    run = await run_through(db_session, studio, "M1", result)

    assert run.health["ok"] is False and run.health["issues"][0]["error"] == "boom"


async def test_a_motion_runs_once_at_a_time_but_a_test_can_run_beside_it(db_session, studio):
    from gtm.platform.errors import Conflict

    await runs.queue_run(db_session, "M1")
    with pytest.raises(Conflict):
        await runs.queue_run(db_session, "M1")
    assert await runs.queue_run(db_session, "M1", mock_run=True)
    assert await runs.queue_run(db_session, "M2")


async def test_a_slot_with_no_id_or_switched_off_refuses_a_run(db_session):
    from gtm.platform.errors import Conflict

    slot = await db_session.get(StudioJobSlotRecord, "sourcing.research")
    slot.enabled = False
    await db_session.flush()
    with pytest.raises(Conflict, match="switched off"):
        await runs.queue_run(db_session, "M1")
    slot.enabled, slot.studio_id = True, None
    await db_session.flush()
    with pytest.raises(Conflict, match="no Studio ID"):
        await runs.queue_run(db_session, "M1")


async def test_m3_uses_its_own_workflow_once_it_has_one(db_session, studio):
    await run_through(db_session, studio, "M3")
    assert studio.started[-1][0] == "6ae4de1829c58bb191244238"

    partner = await db_session.get(StudioJobSlotRecord, "partner.research")
    partner.studio_id = "a" * 24
    await db_session.flush()
    studio.executions["ex-1"] = {"status": "failed"}
    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))

    await run_through(db_session, studio, "M3")
    assert studio.started[-1][0] == "a" * 24


async def test_test_runs_stay_apart(db_session, studio):
    result = output([account("acme.com", "Acme"), account("testfound.com", "Test Found")], others=[{"domain": "testother.com", "company": "Test Other", "verdict": "Non-target"}])
    run = await run_through(db_session, studio, "M1", result, mock_run=True, target_qualified=7, max_researched=9, max_rounds=2)
    _, payload = studio.started[0]

    assert (payload["mock_run"], payload["target_qualified"], payload["max_researched"], payload["max_rounds"]) == (True, 7, 9, 2)
    assert all(row.is_test and row.run_id == run.execution_id for row in await rows(db_session))
    assert (await db_session.scalars(select(SourcingOtherRecord))).first() is None

    # Nothing it found is skipped next time, and a real run can still take the same company.
    real = await run_through(db_session, studio, "M1", output([account("testfound.com", "Test Found")]))
    assert "testfound.com" not in studio.started[1][1]["known_domains"]
    assert real.status == "succeeded"
    found = await rows(db_session, domain="testfound.com")
    assert sorted(row.is_test for row in found) == [False, True]


async def test_a_real_run_ignores_motion_limit_overrides(db_session, studio):
    await run_through(db_session, studio, "M1", target_qualified=1, max_researched=1, max_rounds=1)
    _, payload = studio.started[0]
    assert (payload["target_qualified"], payload["max_researched"], payload["max_rounds"]) == (20, 60, 6)


async def test_a_returning_company_comes_back_linked_with_its_past(db_session, studio):
    owner = await make_user(db_session, role="ae", name="Past Owner")
    company = await make_account(db_session, name="Comeback", domain="comeback.com")
    await make_deal(db_session, company, stage="not_a_fit", stage_entered_at=NOW - timedelta(days=300), assigned_to_id=owner, qualification={"close_reason": "timing"})

    await run_through(db_session, studio, "M1", output([account("comeback.com", "Comeback")]))

    row = (await rows(db_session, domain="comeback.com"))[0]
    assert row.company_id == company and row.status == "pending_review"
    deal = row.past_context["deals"][0]
    assert (deal["stage"], deal["owner"], deal["lost_reason"]) == ("NOT FIT", "Past Owner", "timing")


async def test_an_ignored_account_past_its_date_comes_back_on_its_row(db_session, studio):
    db_session.add(SourcingAccountRecord(
        section="sales", motion="M2", domain="ignored.com", company_name="Ignored", status="ignored", ignore_reason="review_later", review_after=NOW.date() - timedelta(days=1),
        research={"reason": "old"}, research_history=[], routing_notes=[], run_id="old-run",
    ))  # fmt: skip
    await db_session.flush()

    await run_through(db_session, studio, "M1", output([account("ignored.com", "Ignored", reason="new")]))

    found = await rows(db_session, domain="ignored.com")
    assert len(found) == 1
    row = found[0]
    assert (row.status, row.motion, row.ignore_reason, row.review_after) == ("pending_review", "M1", None, None)
    assert row.research["reason"] == "new" and row.research_history[0]["research"]["reason"] == "old"
    assert row.past_context["sourcing"][0]["ignore_reason"] == "review_later"


async def test_a_schedule_fires_once_on_working_days_in_its_time_zone(db_session, studio, monkeypatch):
    monkeypatch.setattr(runs, "schedule_allowed", lambda: True)
    row = await sourcing_settings.load(db_session)
    row.motions = {**row.motions, "M1": {**sourcing_settings.motion_of(row, "M1"), "enabled": True}}
    await db_session.flush()

    friday_nine_la = datetime(2026, 10, 30, 16, 0)
    assert (await runs.tick(db_session, studio, friday_nine_la - timedelta(minutes=1)))["fired"] == 0
    assert (await runs.tick(db_session, studio, friday_nine_la))["fired"] == 1
    # It's now running, so a second tick in the window can't start another.
    assert (await runs.tick(db_session, studio, friday_nine_la + timedelta(minutes=1)))["fired"] == 0
    studio.executions["ex-1"] = {"status": "failed"}
    await runs.tick(db_session, studio, friday_nine_la + timedelta(minutes=2))
    # Ended, but this morning's slot was used: the unique schedule key holds.
    assert (await runs.tick(db_session, studio, friday_nine_la + timedelta(minutes=3)))["fired"] == 0
    # Past the window, a missed run waits for the next working day; Saturday doesn't count.
    assert (await runs.tick(db_session, studio, friday_nine_la + timedelta(minutes=16)))["fired"] == 0
    assert (await runs.tick(db_session, studio, friday_nine_la + timedelta(days=1)))["fired"] == 0
    # Monday's nine o'clock is an hour later in UTC: the clocks went back on Sunday.
    assert (await runs.tick(db_session, studio, friday_nine_la + timedelta(days=3)))["fired"] == 0
    assert (await runs.tick(db_session, studio, friday_nine_la + timedelta(days=3, hours=1)))["fired"] == 1


async def test_schedules_stay_quiet_when_off_or_outside_production(db_session, studio, monkeypatch):
    friday_nine_la = datetime(2026, 10, 30, 16, 0)
    row = await sourcing_settings.load(db_session)
    row.motions = {**row.motions, "M1": {**sourcing_settings.motion_of(row, "M1"), "enabled": True}}
    await db_session.flush()
    monkeypatch.setattr(runs, "schedule_allowed", lambda: False)
    assert (await runs.tick(db_session, studio, friday_nine_la))["fired"] == 0

    monkeypatch.setattr(runs, "schedule_allowed", lambda: True)
    row.motions = {**row.motions, "M1": {**sourcing_settings.motion_of(row, "M1"), "enabled": False}}
    await db_session.flush()
    assert (await runs.tick(db_session, studio, friday_nine_la))["fired"] == 0


async def test_one_bad_run_does_not_stop_the_others(db_session, studio, monkeypatch):
    first = await run_through(db_session, studio, "M1")
    second = await run_through(db_session, studio, "M2")
    studio.finish(first.execution_id, output([account("first.com", "First")]))
    studio.finish(second.execution_id, output([account("second.com", "Second")]))
    real_apply = ingest.apply

    async def explode_for_first(session, run, result, today):
        if run.motion == "M1":
            raise RuntimeError("bad row")
        return await real_apply(session, run, result, today)

    monkeypatch.setattr(ingest, "apply", explode_for_first)
    await runs.tick(db_session, studio, NOW + timedelta(minutes=2))
    await db_session.refresh(first)
    await db_session.refresh(second)

    assert first.status == "running" and second.status == "succeeded"
    # It's retried, then given up on past the timeout, with a reason.
    await runs.tick(db_session, studio, NOW + timedelta(minutes=200))
    await db_session.refresh(first)
    assert first.status == "failed" and "couldn't process" in first.error


async def test_events_end_a_run_once(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    event = {**output([account("acme.com", "Acme")]), "execution_id": run.execution_id}

    assert (await events.handle(db_session, event))["handled"] is True
    assert (await events.handle(db_session, event)).get("already_ended") is True
    assert (await events.handle(db_session, {"event": "intent.updated"}))["handled"] is False
    await db_session.refresh(run)
    assert run.status == "succeeded" and len(await rows(db_session)) == 1

    # Polling after the event changes nothing.
    studio.finish(run.execution_id, output([account("other.com", "Other")]))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))
    assert len(await rows(db_session)) == 1


def test_events_need_the_secret(monkeypatch):
    from gtm.platform.config import get_settings

    monkeypatch.setattr(get_settings(), "studio_events_secret", "")
    assert not events.authorized("anything")
    monkeypatch.setattr(get_settings(), "studio_events_secret", "right")
    assert events.authorized("right")
    assert not events.authorized("wrong")
    assert not events.authorized(None)


async def test_client_sends_the_contract_and_hides_the_token():
    seen: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/start"):
            return httpx.Response(200, json={"_id": "ex-9"})
        if request.url.path.endswith("/executions/get"):
            return httpx.Response(500, text="secret-token leaked?")
        return httpx.Response(404)

    client = StudioClient("https://studio.test/", "secret-token", httpx.MockTransport(respond))
    assert await client.start("wf", {"motion": "M1"}) == "ex-9"
    assert json.loads(seen[0].content) == {"workflowId": "wf", "payload": {"motion": "M1"}}
    assert seen[0].headers["authorization"] == "Bearer secret-token"
    with pytest.raises(StudioError) as caught:
        await client.execution("ex-9")
    assert "secret-token" not in str(caught.value)
    assert await client.workflow_exists("nope") is False
    with pytest.raises(StudioNotConnected):
        await StudioClient("https://studio.test", "", httpx.MockTransport(respond)).start("wf", {})


async def grant(session, user_id, capability: str) -> None:
    session.add(UserPermissionRecord(user_id=user_id, capability=capability, allowed=True))
    await session.flush()


async def test_each_section_opens_only_to_its_reviewers_and_admins(api, db_session, studio):
    admin = await make_user(db_session, role="admin")
    ae = await make_user(db_session, role="ae")
    sales = await make_user(db_session, role="sdr")
    partner = await make_user(db_session, role="sdr")
    await grant(db_session, sales, "review_sales_sourcing")
    await grant(db_session, partner, "review_partner_sourcing")
    headers = {name: bearer(token_for(user, role)) for name, user, role in (("admin", admin, "admin"), ("ae", ae, "ae"), ("sales", sales, "sdr"), ("partner", partner, "sdr"))}

    for path in ("overview", "queue", "known-domains"):
        assert (await api.get(f"/api/v2/sourcing/{path}", params={"section": "sales"}, headers=headers["ae"])).status_code == 403
        assert (await api.get(f"/api/v2/sourcing/{path}", params={"section": "sales"}, headers=headers["partner"])).status_code == 403
        assert (await api.get(f"/api/v2/sourcing/{path}", params={"section": "sales"}, headers=headers["sales"])).status_code == 200
        assert (await api.get(f"/api/v2/sourcing/{path}", params={"section": "partner"}, headers=headers["sales"])).status_code == 403
        assert (await api.get(f"/api/v2/sourcing/{path}", params={"section": "partner"}, headers=headers["admin"])).status_code == 200

    assert (await api.post("/api/v2/sourcing/runs", json={"motion": "M1"}, headers=headers["ae"])).status_code == 403
    assert (await api.post("/api/v2/sourcing/runs", json={"motion": "M3"}, headers=headers["sales"])).status_code == 403
    assert (await api.post("/api/v2/sourcing/runs", json={"motion": "M1"}, headers=headers["sales"])).status_code == 202
    assert (await api.post("/api/v2/sourcing/runs", json={"motion": "M1"}, headers=headers["sales"])).status_code == 409
    assert (await api.get("/api/v2/sourcing/runs", headers=headers["ae"])).status_code == 403
    assert (await api.get("/api/v2/sourcing/runs", params={"section": "partner"}, headers=headers["sales"])).status_code == 403
    assert (await api.get("/api/v2/sourcing/runs", headers=headers["sales"])).json()["total"] == 1

    assert (await api.get("/api/v2/sourcing/settings", headers=headers["sales"])).status_code == 403
    assert (await api.get("/api/v2/sourcing/settings", headers=headers["admin"])).status_code == 200


async def test_queue_sorts_filters_and_hides_tests(api, db_session, studio):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    await run_through(db_session, studio, "M1", output([
        account("low.com", "Low", tier="C", icp_fit=9), account("b.com", "Bee", tier="B", icp_fit=7, source_id="SRC-2", fit_type="Direct"),
        account("top.com", "Top", tier="A", icp_fit=9), account("next.com", "Next", tier="A", icp_fit=5, verdict="Needs review", round=2),
    ]))  # fmt: skip
    await run_through(db_session, studio, "M1", output([account("testrow.com", "Test Row")]), mock_run=True)

    async def names(**params: Any) -> list[str]:
        response = await api.get("/api/v2/sourcing/queue", params={"section": "sales", "motion": "M1", **params}, headers=admin)
        assert response.status_code == 200, response.text
        return [item["company_name"] for item in response.json()["items"]]

    assert await names() == ["Top", "Next", "Bee", "Low"]
    assert await names(sort="company") == ["Bee", "Low", "Next", "Top"]
    assert await names(tier="A") == ["Top", "Next"]
    assert await names(verdict="Needs review") == ["Next"]
    assert await names(source="SRC-2") == ["Bee"]
    assert await names(fit_type="Direct") == ["Bee"]
    assert await names(round=2) == ["Next"]
    assert await names(q="to") == ["Top"]
    assert "Test Row" in await names(show_test=True)
    assert await names(status="approved") == []

    facets = (await api.get("/api/v2/sourcing/queue/facets", params={"section": "sales", "motion": "M1"}, headers=admin)).json()
    assert facets["tiers"] == ["A", "B", "C"] and facets["fit_types"] == ["Direct"] and facets["rounds"] == [2]

    overview = (await api.get("/api/v2/sourcing/overview", params={"section": "sales"}, headers=admin)).json()
    m1 = next(item for item in overview["motions"] if item["motion"] == "M1")
    assert m1["pending_review"] == 4 and m1["test_rows"] == 1 and m1["last_run"]["status"] == "succeeded"
    assert m1["last_run"]["shortfall"] is True and m1["active_run"] is None
    assert [item["motion"] for item in overview["motions"]] == ["M1", "M2", "M4"]

    listed = (await api.get("/api/v2/sourcing/queue", params={"section": "sales", "tier": "A"}, headers=admin)).json()["items"][0]
    detail = await api.get(f"/api/v2/sourcing/queue/{listed['id']}", headers=admin)
    assert detail.status_code == 200 and detail.json()["research"]["domain"] == "top.com"


async def test_export_is_csv_safe_and_logged(api, db_session, studio):
    admin_id = await make_user(db_session, role="admin")
    admin = bearer(token_for(admin_id, "admin"))
    await run_through(db_session, studio, "M1", output([account("acme.com", "=Danger", reason="fine")]))

    response = await api.post("/api/v2/sourcing/queue/export", params={"section": "sales"}, headers=admin)

    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert "'=Danger" in response.text and "acme.com" in response.text


async def test_settings_save_and_validate(api, db_session):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))

    view = (await api.get("/api/v2/sourcing/settings", headers=admin)).json()
    assert {slot["key"] for slot in view["slots"]} >= {"sourcing.research", "sourcing.review_loop", "intent.tracking", "intent.agent_direct", "partner.research"}
    assert all(motion["enabled"] is False for motion in view["motions"])  # Nothing runs until someone turns it on.
    assert view["windows"]["not_a_fit"] == 6 and view["windows"]["backlog_floor"] == 200

    saved = await api.put("/api/v2/sourcing/settings/motions/M2", json={"target_qualified": 5, "run_time": "10:30", "sources": [" SRC-1 ", ""], "enabled": True}, headers=admin)
    m2 = next(item for item in saved.json()["motions"] if item["motion"] == "M2")
    assert (m2["target_qualified"], m2["run_time"], m2["sources"], m2["enabled"], m2["max_rounds"]) == (5, "10:30", ["SRC-1"], True, 6)
    assert (await api.put("/api/v2/sourcing/settings/motions/M2", json={"run_time": "25:00"}, headers=admin)).status_code == 422
    assert (await api.put("/api/v2/sourcing/settings/motions/M2", json={"timezone": "Mars/Base"}, headers=admin)).status_code == 422

    windows = await api.put("/api/v2/sourcing/settings/windows", json={"cold": 9}, headers=admin)
    assert windows.json()["windows"]["cold"] == 9 and windows.json()["windows"]["churned"] == 12

    assert (await api.put("/api/v2/sourcing/settings/slots/partner.research", json={"studio_id": "not-an-id"}, headers=admin)).status_code == 422
    slot_saved = await api.put("/api/v2/sourcing/settings/slots/partner.research", json={"studio_id": "b" * 24}, headers=admin)
    assert next(slot for slot in slot_saved.json()["slots"] if slot["key"] == "partner.research")["studio_id"] == "b" * 24
    added = await api.post("/api/v2/sourcing/settings/slots", json={"key": "outbound.send", "kind": "agent"}, headers=admin)
    assert added.status_code == 201 and any(slot["key"] == "outbound.send" for slot in added.json()["slots"])
    assert (await api.post("/api/v2/sourcing/settings/slots", json={"key": "outbound.send"}, headers=admin)).status_code == 409
    assert (await api.put("/api/v2/sourcing/settings/slots/nope", json={"enabled": False}, headers=admin)).status_code == 404

    check = await api.post("/api/v2/sourcing/settings/slots/outbound.send/check", headers=admin)
    assert check.json()["ok"] is False
