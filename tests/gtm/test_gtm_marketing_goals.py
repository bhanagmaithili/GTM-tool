"""Phase 1 track B (M-2.5): result goals at motion, category and channel level, one shared record, an append-only target history that judges each past period against the target that applied then.
Marketing admins only: the CEO by role, Raghav by name; nobody else."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from gtm.modules.marketing_goals import history, service
from gtm.modules.marketing_goals.history import TargetRow
from gtm.modules.marketing_goals.models import GoalRecord, GoalTargetRecord
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/goals"


def _row(target, effective, hour=0):
    return TargetRow(Decimal(str(target)), effective, datetime(2026, 11, 1, hour))


# ---- the history rule, pure ----

def test_a_past_period_keeps_the_target_that_applied_then_and_a_period_before_the_first_had_none():
    rows = [_row(100, date(2026, 9, 1)), _row(150, date(2026, 11, 1))]
    assert history.target_in_effect(rows, date(2026, 8, 3)) is None
    assert history.target_in_effect(rows, date(2026, 9, 28)) == Decimal("100")
    assert history.target_in_effect(rows, date(2026, 10, 26)) == Decimal("100")  # October is still judged against 100
    assert history.target_in_effect(rows, date(2026, 11, 2)) == Decimal("150")


def test_two_targets_from_the_same_date_the_later_one_wins():
    rows = [_row(100, date(2026, 11, 1), hour=1), _row(120, date(2026, 11, 1), hour=2)]
    assert history.target_in_effect(rows, date(2026, 11, 9)) == Decimal("120")


def test_period_starts_and_effective_dates():
    today = date(2026, 11, 19)  # a Thursday
    assert history.period_start("week", today) == date(2026, 11, 16)
    assert history.period_start("month", today) == date(2026, 11, 1)
    assert history.period_start("quarter", today) == date(2026, 10, 1)
    assert history.effective_date("period_start", "week", today, None) == date(2026, 11, 16)
    assert history.effective_date("today", "month", today, None) == today
    assert history.effective_date("date", "month", today, date(2026, 12, 1)) == date(2026, 12, 1)
    with pytest.raises(Unprocessable):
        history.effective_date("date", "month", today, date(2026, 10, 31))  # would re-judge October
    with pytest.raises(Unprocessable):
        history.effective_date("date", "month", today, None)


def test_colour_red_below_the_first_threshold_orange_below_the_second_green_from_there():
    assert history.judge(49, 100) == "red" and history.judge(50, 100) == "orange" and history.judge(74, 100) == "orange"
    assert history.judge(75, 100) == "green" and history.judge(140, 100) == "green"
    assert history.judge(30, 100, red_below=20, orange_below=40) == "orange"
    assert history.judge(None, 100) is None and history.judge(5, None) is None and history.judge(5, 0) is None


# ---- the records ----

async def _setup(db_session):
    ceo, ceo_h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    channel = (await db_session.scalars(select(ChannelRecord).where(ChannelRecord.name == "Blog articles"))).one()
    return ceo, ceo_h, channel


def _body(channel, **extra):
    return {"level": "channel", "applies_to": str(channel.id), "metric": "organic_sessions", "target": 1000, "measured": "month", "owner_user_id": str(extra.pop("owner")), **extra}


async def test_a_result_goal_is_one_record_the_channel_and_the_goals_page_both_show_and_its_target_is_never_edited(api, db_session):
    ceo, h, channel = await _setup(db_session)
    made = (await api.post(BASE, json=_body(channel, owner=ceo), headers=h)).json()
    assert made["level"] == "channel" and made["applies_to"] == "Blog articles" and made["target"] == 1000 and len(made["history"]) == 1
    assert made["red_below"] == 50 and made["orange_below"] == 75 and made["metric_label"] == "Organic sessions"
    on_channel = (await api.get(f"{BASE}/by-channel/{channel.id}", headers=h)).json()
    on_goals_page = (await api.get(BASE, headers=h)).json()["items"]
    assert [g["id"] for g in on_channel["channel_goals"]] == [made["id"]] == [g["id"] for g in on_goals_page]
    up = await api.post(f"{BASE}/{made['id']}/targets", json={"target": 1500, "effective_from": "today", "reason": "Raised after Q3"}, headers=h)
    assert up.status_code == 201 and up.json()["target"] == 1500
    hist = up.json()["history"]
    assert sorted(t["target"] for t in hist) == [1000, 1500]  # both kept, nothing overwritten
    assert next(t for t in hist if t["target"] == 1500)["reason"] == "Raised after Q3"
    assert len((await db_session.scalars(select(GoalTargetRecord).where(GoalTargetRecord.goal_id == made["id"]))).all()) == 2


async def test_a_new_target_from_next_month_leaves_this_month_on_the_old_one(api, db_session):
    ceo, h, channel = await _setup(db_session)
    made = (await api.post(BASE, json=_body(channel, owner=ceo), headers=h)).json()
    future = date.fromordinal(date.today().toordinal() + 40)
    r = await api.post(f"{BASE}/{made['id']}/targets", json={"target": 2000, "effective_from": "date", "effective_date": future.isoformat()}, headers=h)
    assert r.status_code == 201 and r.json()["target"] == 1000  # today is still judged against 1000
    assert sorted(t["target"] for t in r.json()["history"]) == [1000, 2000]
    past = await api.post(f"{BASE}/{made['id']}/targets", json={"target": 5, "effective_from": "date", "effective_date": "2020-01-01"}, headers=h)
    assert past.status_code == 422


async def test_the_history_table_is_append_only(db_session):
    ceo, _, channel = await _setup(db_session)
    from gtm.modules.marketing_goals.schemas import GoalBody

    goal = await service.add_goal(db_session, ceo, GoalBody(level="channel", applies_to=str(channel.id), metric="meetings", target=4, measured="week", owner_user_id=ceo))
    row = (await db_session.scalars(select(GoalTargetRecord).where(GoalTargetRecord.goal_id == goal.id))).one()
    row.target = Decimal("99")
    with pytest.raises(RuntimeError, match="append-only"):
        await db_session.flush()
    await db_session.rollback()


async def test_motion_and_category_goals_count_toward_a_channel_and_are_not_a_sum(api, db_session):
    ceo, h, channel = await _setup(db_session)
    await api.post(BASE, json={"level": "motion", "applies_to": "Be found", "metric": "organic_sessions", "target": 50000, "measured": "month", "owner_user_id": str(ceo)}, headers=h)
    await api.post(BASE, json={"level": "category", "applies_to": "Content", "metric": "qualified_leads", "target": 30, "measured": "quarter", "owner_user_id": str(ceo)}, headers=h)
    mine = (await api.get(f"{BASE}/by-channel/{channel.id}", headers=h)).json()
    assert mine["category"] == "Content" and mine["channel_goals"] == []  # Blog articles is a Content channel by the registry
    assert sorted(g["level"] for g in mine["counts_toward"]) == ["category", "motion"]
    assert {g["target"] for g in mine["counts_toward"]} == {50000, 30}  # each its own target
    filtered = (await api.get(BASE, params={"level": "category"}, headers=h)).json()["items"]
    assert [g["applies_to"] for g in filtered] == ["Content"]


async def test_pieces_per_period_is_not_a_result_goal_and_bad_input_is_refused(api, db_session):
    ceo, h, channel = await _setup(db_session)
    for extra in ({"metric": "pieces_per_period"}, {"measured": "daily"}, {"measured": "date"}, {"red_below": 80, "orange_below": 60}, {"level": "category", "applies_to": "Gizmos"}, {"applies_to": "not-an-id"}):
        r = await api.post(BASE, json=_body(channel, owner=ceo, **extra), headers=h)
        assert r.status_code == 422, extra
    assert await db_session.scalar(select(GoalRecord.id).limit(1)) is None


async def test_owner_and_thresholds_change_but_level_metric_and_target_do_not_via_put_and_a_goal_is_archived_not_deleted(api, db_session):
    ceo, h, channel = await _setup(db_session)
    other, _ = await _person(db_session, "marketing")
    made = (await api.post(BASE, json=_body(channel, owner=ceo), headers=h)).json()
    r = await api.put(f"{BASE}/{made['id']}", json={"owner_user_id": str(other), "red_below": 40, "orange_below": 80, "target": 9, "metric": "meetings"}, headers=h)
    assert r.status_code == 200 and r.json()["owner"]["id"] == str(other) and r.json()["red_below"] == 40 and r.json()["metric"] == "organic_sessions" and r.json()["target"] == 1000
    gone = (await api.delete(f"{BASE}/{made['id']}", headers=h)).json()
    assert gone["archived"] is True and len(gone["history"]) == 1
    assert (await api.get(BASE, headers=h)).json()["items"] == []
    assert len((await api.get(BASE, params={"archived": True}, headers=h)).json()["items"]) == 1


async def test_only_marketing_admins_open_goals_and_nobody_else_does(api, db_session):
    ceo, ceo_h, channel = await _setup(db_session)
    _, raghav_h = await _person(db_session, "marketing_head", grant=True)
    made = (await api.post(BASE, json=_body(channel, owner=ceo), headers=ceo_h)).json()
    gid = made["id"]
    for headers in (ceo_h, raghav_h):
        assert (await api.get(BASE, headers=headers)).status_code == 200
        assert (await api.get(f"{BASE}/options", headers=headers)).status_code == 200
    for role in ("marketing_head", "marketing", "admin", "sales_head", "superadmin", "ae", "sdr", "viewer"):
        _, headers = await _person(db_session, role)
        calls = [api.get(BASE, headers=headers), api.get(f"{BASE}/options", headers=headers), api.get(f"{BASE}/{gid}", headers=headers), api.get(f"{BASE}/by-channel/{channel.id}", headers=headers),
                 api.post(BASE, json=_body(channel, owner=ceo), headers=headers), api.post(f"{BASE}/{gid}/targets", json={"target": 1}, headers=headers),
                 api.put(f"{BASE}/{gid}", json={"red_below": 10}, headers=headers), api.delete(f"{BASE}/{gid}", headers=headers)]
        for call in calls:
            assert (await call).status_code == 403, role


async def test_a_partnerships_workspace_call_is_refused_even_for_the_ceo_and_reads_write_nothing(api, db_session):
    ceo, ceo_h, channel = await _setup(db_session)
    partner = {**ceo_h, "X-Workspace": "partner"}
    from gtm.platform import workspace

    partner = {**ceo_h, workspace.HEADER: "partner"}
    assert (await api.get(BASE, headers=partner)).status_code == 403
    before = await db_session.scalar(select(GoalRecord.id).limit(1))
    await api.get(BASE, headers=ceo_h)
    await api.get(f"{BASE}/options", headers=ceo_h)
    assert before is None and await db_session.scalar(select(GoalRecord.id).limit(1)) is None


async def test_the_channel_page_gets_the_output_goal_beside_the_result_goals_read_only(api, db_session):
    ceo, h, channel = await _setup(db_session)
    empty = (await api.get(f"{BASE}/by-channel/{channel.id}", headers=h)).json()
    assert empty["output"]["label"] is None and empty["output"]["new_flow"] is False and empty["output"]["publish_days"] == []
    channel.target_count, channel.target_per = 2, "week"
    channel.setup = {"sections": {"Output goal and schedule": {"units": "2", "period": "week", "publish_days": ["Mon", "Thu"], "create_ahead": "2", "starts_on": "2026-12-01", "ends": "none", "skip_holidays": True}}}
    channel.new_flow = True
    await db_session.commit()
    out = (await api.get(f"{BASE}/by-channel/{channel.id}", headers=h)).json()["output"]
    assert out == {"label": "2 per week", "units": 2, "period": "week", "publish_days": ["Mon", "Thu"], "create_ahead_weeks": 2, "starts_on": "2026-12-01", "ends_on": None, "skip_holidays": True, "new_flow": True}
    other = (await db_session.scalars(select(ChannelRecord).where(ChannelRecord.name == "Reddit"))).one()
    assert (await api.get(f"{BASE}/by-channel/{other.id}", headers=h)).json()["category"] is None  # a plan name the registry does not recognise has no category, so no category goal counts toward it


async def test_the_options_carry_the_applies_to_list_for_each_level_and_the_people_who_can_own(api, db_session):
    ceo, h, channel = await _setup(db_session)
    options = (await api.get(f"{BASE}/options", headers=h)).json()
    assert [c["label"] for c in options["applies"]["motion"]][:1] == ["Be found"] and {c["label"] for c in options["applies"]["category"]} >= {"Content", "ABM", "Events"}
    assert {"value": str(channel.id), "label": "Blog articles"} in options["applies"]["channel"]
    assert str(ceo) in {p["id"] for p in options["people"]}
