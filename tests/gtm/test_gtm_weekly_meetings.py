"""The weekly qualified-meeting target: the plan's monthly target over four, rounded up, counted with the plan's own lists (Rakesh, 14 Nov 2026)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.plan import service as plan_service
from gtm.modules.plan import weekly
from gtm.modules.plan.calendar import week_of
from gtm.modules.reports import settings as report_settings
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_sales_plan import ALL_CHECKS, _meeting, _on_plan

# A fixed Wednesday noon, so a run that crosses Monday 00:00 UTC (a whole-suite run did on 16 Nov) can't see two different weeks.
NOW = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)
TODAY = NOW.date()
WEEK = week_of(TODAY)


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    monkeypatch.setattr(plan_service, "datetime", _Frozen)


def _monday(offset_days: int = 0) -> datetime:
    return datetime.combine(WEEK.start + timedelta(days=offset_days), datetime.min.time()) + timedelta(hours=12)


@pytest.mark.parametrize(("monthly", "expected"), [(16, 4), (10, 3), (11, 3), (13, 4), (1, 1), (0, 0)])
def test_the_weekly_target_is_the_monthly_one_over_four_rounded_up(monthly, expected):
    assert weekly.weekly_target(monthly) == expected


def test_a_week_runs_monday_to_sunday():
    span = week_of(datetime(2026, 11, 12).date())  # a Thursday
    assert (span.start.isoformat(), span.end.isoformat()) == ("2026-11-09", "2026-11-15") and span.start.weekday() == 0 and span.label == "Week of 9 Nov"


async def _world(api, db):
    admin = token_for(await make_user(db, role="admin"), "admin")
    ae, other_ae = await make_user(db, role="ae", name="Ada"), await make_user(db, role="ae", name="Other AE")
    sdr = await make_user(db, role="sdr", name="Sam")
    await _on_plan(api, admin, (ae, "ae", "2025-01-01"), (other_ae, "ae", "2025-01-01"), (sdr, "sdr", "2025-01-01"))
    ids = {}
    for key, (name, domain, ae_id, sdr_id, at) in {
        "this_a": ("Alpha", "alpha.example", ae, sdr, _monday()), "this_b": ("Beta", "beta.example", ae, None, _monday()),
        "last_week": ("Gamma", "gamma.example", ae, sdr, _monday() - timedelta(days=7)), "theirs": ("Delta", "delta.example", other_ae, None, _monday()),
    }.items():
        account = await make_account(db, name=name, domain=domain, assigned_to_id=ae_id, sdr_id=sdr_id)
        deal = await make_deal(db, account, name=f"{name} - Beacon", assigned_to_id=ae_id, sdr_id=sdr_id)
        ids[key] = await _meeting(db, account, deal, at=at, title=f"{name} first call")
    await db.commit()
    ae_token = bearer(token_for(ae, "ae"))
    for key in ids:
        assert (await api.put(f"/api/v2/plan/meetings/{ids[key]}", json={"outcome": "qualified", "motion": "M1", "checks": ALL_CHECKS},
                              headers=bearer(token_for(other_ae, "ae")) if key == "theirs" else ae_token)).status_code == 200
    return admin, ae, other_ae, sdr, ids


async def _get(api, path, who, **params):
    response = await api.get(path, params=params, headers=bearer(who))
    assert response.status_code == 200, response.text
    return response.json()


async def test_an_ae_and_an_sdr_see_their_week_against_the_weekly_target_and_it_opens_exactly_that_list(api, db_session):
    admin, ae, _, sdr, ids = await _world(api, db_session)
    line = await _get(api, "/api/v2/plan/week/me", token_for(ae, "ae"))
    assert (line["count"], line["target"], line["remaining"], line["met"], line["list_kind"]) == (2, 4, 2, False, "qualified")  # this week's two, not last week's, not another AE's
    assert line["week_start"] == WEEK.start.isoformat() and line["week_end"] == WEEK.end.isoformat()
    sdr_line = await _get(api, "/api/v2/plan/week/me", token_for(sdr, "sdr"))
    assert (sdr_line["count"], sdr_line["target"], sdr_line["list_kind"]) == (1, 3, "counted")  # 10 a month is 3 a week
    for who, user, kind, expected in ((admin, ae, "qualified", {ids["this_a"], ids["this_b"]}), (admin, sdr, "counted", {ids["this_a"]})):
        body = await _get(api, "/api/v2/meetings", who, view="past", scope="team", plan=kind, plan_user=str(user), plan_period="week", plan_on=WEEK.start.isoformat(), limit=100)
        assert {item["id"] for item in body["items"]} == expected and body["total"] == len(expected)  # the count is the list


async def test_the_target_follows_the_plan_in_force_on_the_weeks_monday_and_writes_nothing_to_the_plan(api, db_session):
    admin, ae, _, _, _ = await _world(api, db_session)
    saved = (await _get(api, "/api/v2/plan/settings", admin))["settings"]
    saved["ae"]["activity"]["qualified_first_meetings"] = 40
    midweek = (WEEK.start + timedelta(days=3)).isoformat()
    assert (await api.put("/api/v2/plan/settings", json={"settings": saved, "effective_from": midweek, "note": "later in the week"}, headers=bearer(admin))).status_code == 200
    line = await _get(api, "/api/v2/plan/week/me", token_for(ae, "ae"))
    if TODAY >= WEEK.start + timedelta(days=3):
        assert line["target"] == 4  # a change in the middle of the week applies from the next one
    next_week = await _get(api, "/api/v2/plan/week/me", token_for(ae, "ae"), on=(WEEK.start + timedelta(days=7)).isoformat())
    assert next_week["target"] == 10 and "weekly" not in str((await _get(api, "/api/v2/plan/settings", admin))["settings"]).lower()


async def test_the_team_view_is_for_those_who_see_every_scorecard_and_groups_the_weeks_by_pod(api, db_session):
    admin, ae, other_ae, sdr, _ = await _world(api, db_session)
    assert (await api.get("/api/v2/plan/week/team", headers=bearer(token_for(ae, "ae")))).status_code == 403
    emails = {row.id: row.email for row in (await db_session.execute(text("SELECT id, email FROM users"))).all()}
    await report_settings.set_pod(db_session, ae, "us", "US pod", [emails[ae], emails[sdr]])
    team = await _get(api, "/api/v2/plan/week/team", admin)
    pods = {pod["key"]: pod for pod in team["pods"]}
    assert set(pods) == {"us", "none"}
    us = pods["us"]
    assert [line["plan_role"] for line in us["lines"]] == ["ae", "sdr"] and (us["count"], us["target"]) == (2, 4)  # the SDR is listed, the AE delivers: not added twice
    assert str(other_ae) in [line["person"]["id"] for line in pods["none"]["lines"]] and pods["none"]["count"] == 1  # anyone on no roster is in No pod (Jacob, an SDR the plan already measured, too)
    assert (team["count"], team["target"]) == (3, 8)
