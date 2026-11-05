"""Account Backlog: what's in it, what needs an owner on priority, assigning to AEs, and the move off the old deal stage."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from app.tasks.sourcing import sync_assignments
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.sourcing import backlog, backlog_migration, known
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

NOW = datetime(2026, 10, 30, 17, 0)
TODAY = NOW.date()
SALES = {"sales", "partner"}


def backlog_row(domain: str, *, section: str = "sales", motion: str = "M1", status: str = "approved", **columns: Any) -> SourcingAccountRecord:
    values = {
        "company_name": domain.split(".")[0].title(), "research": {"key_signals": ["One", "Two", "Three", "Four"]}, "research_history": [], "routing_notes": [],
        "review_loop_state": "none", "backlog_at": NOW - timedelta(days=3), **columns,
    }  # fmt: skip
    return SourcingAccountRecord(section=section, motion=motion, domain=domain, status=status, **values)


def actor_for(user_id, name: str = "Annie") -> Actor:
    return Actor(user_id=user_id, role="sdr", name=name, email="annie@beacon.test")


async def add(session, *rows: SourcingAccountRecord) -> list[SourcingAccountRecord]:
    session.add_all(rows)
    await session.flush()
    return list(rows)


async def test_the_backlog_lists_by_view_and_ranks_by_fit_and_intent(db_session):
    ae = await make_user(db_session, role="ae", name="Ada AE")
    await add(
        db_session,
        backlog_row("lowfit.com", icp_fit=3, intent=2, tier="A"),
        backlog_row("topfit.com", icp_fit=9, intent=8, tier="B", intent_trend="rising"),
        backlog_row("moved.com", status="backlog", icp_fit=5, intent=5),
        backlog_row("snoozy.com", status="snoozed", snoozed_until=date(2026, 12, 1)),
        backlog_row("taken.com", status="assigned", assigned_ae_id=ae, assigned_at=NOW),
        backlog_row("gone.com", status="dismissed", dismissed_reason="Acquired"),
        backlog_row("waiting.com", status="pending_review"),
        backlog_row("testonly.com", is_test=True, run_id="r1"),
        backlog_row("partner.com", section="partner", motion="M3"),
    )  # fmt: skip

    items, total = await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 50, 0, TODAY)

    assert total == 3 and [item.domain for item in items] == ["topfit.com", "moved.com", "lowfit.com"]
    top = items[0]
    assert (top.days_in_backlog, top.intent_trend, top.latest_signals) == (3, "rising", ["One", "Two", "Three"])
    assert top.suggested_ae.name == "Ada AE"

    assert [i.domain for i in (await backlog.list_backlog(db_session, "sales", "snoozed", "rank", None, 50, 0, TODAY))[0]] == ["snoozy.com"]
    assigned = (await backlog.list_backlog(db_session, "sales", "assigned", "rank", None, 50, 0, TODAY))[0][0]
    assert assigned.domain == "taken.com" and assigned.assigned_ae.name == "Ada AE" and assigned.suggested_ae is None
    assert (await backlog.list_backlog(db_session, "sales", "dismissed", "rank", None, 50, 0, TODAY))[0][0].dismissed_reason == "Acquired"
    assert [i.domain for i in (await backlog.list_backlog(db_session, "sales", "unassigned", "company", "top", 50, 0, TODAY))[0]] == ["topfit.com"]


async def test_suggestions_share_out_evenly_and_keep_a_companys_own_ae(db_session):
    busy = await make_user(db_session, role="ae", name="Busy AE")
    free = await make_user(db_session, role="ae", name="Free AE")
    await make_user(db_session, role="ae", name="Gone AE", is_active=False)
    company = await make_account(db_session, name="Owned", domain="owned.com", assigned_to_id=busy)
    await add(
        db_session,
        backlog_row("taken1.com", status="assigned", assigned_ae_id=busy), backlog_row("taken2.com", status="assigned", assigned_ae_id=busy),
        backlog_row("a.com", icp_fit=9), backlog_row("b.com", icp_fit=8), backlog_row("c.com", icp_fit=7), backlog_row("d.com", icp_fit=6), backlog_row("owned.com", icp_fit=5, company_id=company),
    )  # fmt: skip

    items, _ = await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 50, 0, TODAY)

    assert {item.domain: item.suggested_ae.id for item in items}["owned.com"] == busy
    assert [item.suggested_ae.id for item in items[:3]] == [free, free, busy]
    assert all(item.suggested_ae.id != free or item.suggested_ae.name == "Free AE" for item in items)


async def test_action_items_are_hot_accounts_with_no_owner(db_session):
    await make_user(db_session, role="ae", name="Ada AE")
    payload = {"title": "New VP of Implementation", "why_now": "Started this week", "evidence": [{"title": "Post", "url": "https://example.org/post"}]}
    hot, _taken, _snoozed, _cold, _partner = await add(
        db_session,
        backlog_row("hot.com", high_intent=True, high_intent_payload=payload),
        backlog_row("taken.com", status="assigned", high_intent=True),
        backlog_row("snoozed.com", status="snoozed", high_intent=True),
        backlog_row("cold.com"),
        backlog_row("hotpartner.com", section="partner", motion="M3", high_intent=True),
    )  # fmt: skip

    items = await backlog.action_items(db_session, "sales", TODAY)

    assert [item.id for item in items] == [hot.id]
    item = items[0]
    assert (item.trigger, item.why_now, item.evidence_url, item.suggested_ae.name) == ("New VP of Implementation", "Started this week", "https://example.org/post", "Ada AE")
    assert await backlog.action_item_count(db_session, "sales", TODAY) == 1


async def test_assigning_creates_or_links_the_company_and_the_tick_writes_the_owner(db_session):
    ae = await make_user(db_session, role="ae", name="Ada AE", email="ada@beacon.test")
    annie = await make_user(db_session, role="sdr", name="Annie")
    existing = await make_account(db_session, name="Existing Co", domain="existing.com")
    fresh, linked, skipped = await add(
        db_session, backlog_row("freshco.com", company_name="Fresh Co"), backlog_row("existing.com", company_name="Existing Co"), backlog_row("dismissed.com", status="dismissed"),
    )  # fmt: skip

    outcome = await backlog.assign(db_session, actor_for(annie), SALES, [fresh.id, linked.id, skipped.id], ae, NOW)

    assert outcome.changed == 2 and outcome.skipped == [{"company": "Dismissed", "reason": "Already dismissed"}]
    # Annie, 5 Nov: with an AE and no SDR yet, an account stays in Unassigned, its AE chosen and written all the same.
    assert (fresh.status, fresh.assigned_ae_id, fresh.assigned_at, fresh.assign_synced_at) == ("approved", ae, NOW, None)
    assert linked.company_id == existing
    created = await db_session.get(AccountRecord, fresh.company_id)
    assert (created.name, created.domain) == ("Fresh Co", "freshco.com")

    assert await sync_assignments(db_session) == 2
    db_session.expire_all()
    owner = await db_session.get(AccountRecord, existing)
    assert (owner.assigned_to_id, owner.assigned_rep, owner.assigned_rep_email) == (ae, "Ada AE", "ada@beacon.test")
    rows = (await db_session.execute(text("SELECT title, action_payload FROM notifications WHERE user_id = :u ORDER BY title"), {"u": ae})).all()
    assert [row.title for row in rows] == ["New account: Existing Co", "New account: Fresh Co"]
    assert rows[0].action_payload["url"] == f"/accounts/{existing}"

    # Done means done: the next tick has nothing to do and tells nobody twice.
    assert await sync_assignments(db_session) == 0
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :u"), {"u": ae})).scalar() == 2


async def test_only_an_active_teammate_can_be_given_accounts(db_session):
    annie = await make_user(db_session, role="sdr")
    gone = await make_user(db_session, role="ae", is_active=False)
    row, = await add(db_session, backlog_row("acme.com"))
    with pytest.raises(Unprocessable):
        await backlog.assign(db_session, actor_for(annie), SALES, [row.id], gone, NOW)
    assert row.status == "approved"


async def test_snooze_wakes_on_its_date_and_dismiss_needs_a_reason(db_session):
    row, other = await add(db_session, backlog_row("acme.com"), backlog_row("beta.com"))
    row_id, other_id = row.id, other.id
    with pytest.raises(Unprocessable):
        await backlog.snooze(db_session, SALES, [row.id], TODAY, TODAY, NOW)

    outcome = await backlog.snooze(db_session, SALES, [row.id], date(2026, 11, 5), TODAY, NOW)
    assert outcome.changed == 1 and (row.status, row.snoozed_until) == ("snoozed", date(2026, 11, 5))

    assert await backlog.wake_snoozed(db_session, date(2026, 11, 4)) == 0
    assert await backlog.wake_snoozed(db_session, date(2026, 11, 5)) == 1
    db_session.expire_all()
    awake = await db_session.get(SourcingAccountRecord, row_id)
    assert (awake.status, awake.snoozed_until) == ("backlog", None)

    with pytest.raises(Unprocessable):
        await backlog.dismiss(db_session, SALES, [other_id], "  ", NOW)
    await backlog.dismiss(db_session, SALES, [other_id], " Acquired ", NOW)
    gone = await db_session.get(SourcingAccountRecord, other_id)
    assert (gone.status, gone.dismissed_reason) == ("dismissed", "Acquired")
    # Whatever becomes of it, the company stays out of research.
    assert "beta.com" in (await known.build(db_session, TODAY)).domains


async def test_overview_says_when_to_assign_and_when_the_backlog_runs_low(db_session):
    await add(db_session, backlog_row("a.com"), backlog_row("b.com", status="backlog"), backlog_row("s.com", status="snoozed"))

    mid_quarter = await backlog.overview(db_session, "sales", date(2026, 11, 1))
    assert (mid_quarter.unassigned, mid_quarter.snoozed, mid_quarter.floor, mid_quarter.below_floor) == (2, 1, 200, True)
    assert (mid_quarter.window.open, mid_quarter.window.quarter, mid_quarter.window.closes_on) == (False, "Q4", date(2026, 12, 31))

    assert (await backlog.overview(db_session, "sales", date(2026, 12, 20))).window.open is True
    assert (await backlog.overview(db_session, "sales", date(2026, 12, 16))).window.open is False


async def test_the_backlog_api_opens_only_to_its_section(api, db_session):
    reviewer = await make_user(db_session, role="sdr")
    db_session.add(UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True))
    outsider = await make_user(db_session, role="ae")
    ae = await make_user(db_session, role="ae", name="Ada AE")
    await db_session.flush()
    headers, other = bearer(token_for(reviewer, "sdr")), bearer(token_for(outsider, "ae"))
    row, hot, _partner = await add(db_session, backlog_row("acme.com"), backlog_row("hot.com", high_intent=True), backlog_row("hotpartner.com", section="partner", motion="M3", high_intent=True))

    assert (await api.get("/api/v2/sourcing/backlog", params={"section": "sales"}, headers=other)).status_code == 403
    assert (await api.get("/api/v2/sourcing/backlog/overview", params={"section": "partner"}, headers=headers)).status_code == 403
    listed = (await api.get("/api/v2/sourcing/backlog", params={"section": "sales"}, headers=headers)).json()
    assert listed["total"] == 2
    assert (await api.get("/api/v2/sourcing/backlog/overview", params={"section": "sales"}, headers=headers)).json()["action_items"][0]["id"] == str(hot.id)
    assert (await api.get("/api/v2/sourcing/badges", headers=headers)).json() == {"sales": 1, "partner": 0}
    assert (await api.get("/api/v2/sourcing/badges", headers=other)).json() == {"sales": 0, "partner": 0}

    assert (await api.post("/api/v2/sourcing/backlog/assign", json={"ids": [str(row.id)], "ae_id": str(ae)}, headers=other)).status_code == 403
    assigned = await api.post("/api/v2/sourcing/backlog/assign", json={"ids": [str(row.id)], "ae_id": str(ae)}, headers=headers)
    assert assigned.status_code == 200 and assigned.json()["changed"] == 1
    snoozed = await api.post("/api/v2/sourcing/backlog/snooze", json={"ids": [str(hot.id)], "until": "2099-01-01"}, headers=headers)
    assert snoozed.json()["changed"] == 1
    dismissed = await api.post("/api/v2/sourcing/backlog/dismiss", json={"ids": [str(hot.id)], "reason": "No"}, headers=headers)
    assert dismissed.json()["changed"] == 1


async def stored_stages(session) -> list[str]:
    stored = (await session.execute(text("SELECT deal_stage_settings FROM workspace_settings WHERE id = 1"))).scalar()
    return [stage["id"] for stage in stored]


async def set_stages(session, stages: list[dict[str, str]]) -> None:
    await session.execute(
        text("INSERT INTO workspace_settings (id, deal_stage_settings) VALUES (1, CAST(:s AS json)) ON CONFLICT (id) DO UPDATE SET deal_stage_settings = CAST(:s AS json)"), {"s": json.dumps(stages)},
    )  # fmt: skip


STAGES = [
    {"id": "demo_done", "label": "DEMO DONE", "group": "active", "color": "#1d4ed8"},
    {"id": "closed_won", "label": "CLOSED WON", "group": "closed", "color": "#22c55e"},
    {"id": "backlog", "label": "BACKLOG", "group": "closed", "color": "#f97316"},
    {"id": "cold", "label": "COLD", "group": "closed", "color": "#94a3b8"},
]


async def test_a_stage_list_without_backlog_stays_without_it():
    assert [stage.id for stage in deal_stages.normalize_stages([{"id": "demo_done", "label": "Demo"}, {"id": "closed_won", "label": "Won", "group": "closed"}])] == ["demo_done", "closed_won"]


async def test_the_migration_shows_first_then_moves_the_deals_and_retires_the_stage(db_session):
    await set_stages(db_session, STAGES)
    owner = await make_user(db_session, role="ae", name="Past Owner")
    company = await make_account(db_session, name="Moved Co", domain="movedco.com", icp_score=70)
    placeholder = await make_account(db_session, name="No Domain Co", domain="nodomain.unknown")
    deal = await make_deal(db_session, company, name="Moved Co - Beacon", stage="backlog", stage_entered_at=NOW - timedelta(days=40), assigned_to_id=owner, qualification={"close_reason": "timing"})
    second = await make_deal(db_session, company, name="Moved Co - Second", stage="backlog", stage_entered_at=NOW - timedelta(days=20))
    await make_deal(db_session, placeholder, name="No Domain Co - Beacon", stage="backlog")
    untouched = await make_deal(db_session, company, name="Moved Co - Live", stage="demo_done")
    task = (await db_session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, created_at, updated_at) "
        "VALUES (gen_random_uuid(), 'deal', :deal, 'manual', 'Follow up', 'open', 'normal', now(), now()) RETURNING id"), {"deal": deal})).scalar()  # fmt: skip

    preview = await backlog_migration.run(db_session, motion="M1", apply=False, now=NOW)

    assert (preview.deals, sorted(preview.rows_to_add), preview.retired) == (3, ["movedco.com", "nodomain.unknown"], True)
    assert (await db_session.scalars(select(SourcingAccountRecord))).first() is None
    assert (await db_session.get(DealRecord, deal)).deleted_at is None

    applied = await backlog_migration.run(db_session, motion="M2", apply=True, now=NOW)

    assert applied.retired is True
    rows = {row.domain: row for row in (await db_session.scalars(select(SourcingAccountRecord))).all()}
    assert set(rows) == {"movedco.com", "nodomain.unknown"}
    moved = rows["movedco.com"]
    assert (moved.section, moved.motion, moved.status, moved.company_id, moved.icp_fit, moved.review_loop_state) == ("sales", "M2", "backlog", company, 7, "none")
    assert moved.backlog_at == NOW - timedelta(days=40)
    assert [note["deal"] for note in moved.routing_notes] == ["Moved Co - Beacon", "Moved Co - Second"]
    past = {item["name"]: item for item in moved.past_context["deals"]}
    assert past["Moved Co - Beacon"]["lost_reason"] == "timing" and past["Moved Co - Beacon"]["owner"] == "Past Owner"

    db_session.expire_all()
    assert (await db_session.get(DealRecord, deal)).deleted_at == NOW and (await db_session.get(DealRecord, second)).deleted_at == NOW
    assert (await db_session.get(DealRecord, untouched)).deleted_at is None
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :t"), {"t": task})).scalar() == "dismissed"
    assert await stored_stages(db_session) == ["demo_done", "closed_won", "cold"]
    assert "backlog" not in [stage.id for stage in (await deal_stages.load(db_session)).stages]

    again = await backlog_migration.run(db_session, motion="M2", apply=True, now=NOW)
    assert (again.deals, again.rows_to_add) == (0, [])
    assert len((await db_session.scalars(select(SourcingAccountRecord))).all()) == 2


async def test_a_deal_with_no_company_keeps_the_stage_alive(db_session):
    await set_stages(db_session, STAGES)
    orphan = await make_deal(db_session, None, name="Orphan - Beacon", stage="backlog")

    plan = await backlog_migration.run(db_session, motion="M1", apply=True, now=NOW)

    assert plan.left_in_stage == ["Orphan - Beacon"] and plan.retired is False
    assert "backlog" in await stored_stages(db_session)
    assert (await db_session.get(DealRecord, orphan)).deleted_at is None


async def test_a_company_already_in_a_queue_gets_a_note_not_a_second_row(db_session):
    await set_stages(db_session, STAGES)
    company = await make_account(db_session, name="Queued Co", domain="queuedco.com")
    deal = await make_deal(db_session, company, name="Queued Co - Beacon", stage="backlog")
    row, = await add(db_session, backlog_row("queuedco.com", status="pending_review"))

    plan = await backlog_migration.run(db_session, motion="M1", apply=True, now=NOW)

    assert plan.rows_existing == ["queuedco.com"] and plan.rows_to_add == []
    assert row.status == "pending_review" and row.routing_notes[0]["deal_id"] == str(deal)
    assert len((await db_session.scalars(select(SourcingAccountRecord))).all()) == 1
