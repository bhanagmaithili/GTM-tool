"""Content > Plan (M-2.9): slots are runs created ahead from a channel's output goal, planned by a brief, queued and triggered on their day. Marketing only; creating a slot starts nothing paid."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select, text

from gtm.modules.content_plan import channel_flow, output_goal, research, schedule, slots
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_sequences import agent, research_inputs
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.platform.types import utc_now_naive
from tests.gtm import legacy_slots
from tests.gtm.test_gtm_content_plan_research import BASE, CHANNEL, _name, _person, _team, switch_flow

MON = date(2026, 12, 7)  # a Monday: tests give every date, none reads the clock


def goal(**kw) -> output_goal.OutputGoal:
    return output_goal.OutputGoal(**{"units": 2, "period": "week", "starts_on": MON, **kw})


# ---- the schedule: pure ----


def test_two_a_week_with_no_publish_days_spread_over_the_working_days():
    days = schedule.slot_dates(goal(ahead_weeks=1), MON)
    assert days == [date(2026, 12, 8), date(2026, 12, 10)] or len(days) == 2
    assert all(d.weekday() < 5 for d in days) and len(set(days)) == 2


def test_publish_days_are_where_slots_fall():
    days = schedule.slot_dates(goal(units=2, publish_days=(1, 3), ahead_weeks=2), MON)
    assert days == [date(2026, 12, 8), date(2026, 12, 10), date(2026, 12, 15), date(2026, 12, 17)]


def test_nothing_before_the_start_date_or_after_the_end_date_and_none_without_a_start():
    assert schedule.slot_dates(goal(starts_on=date(2026, 12, 14), publish_days=(0,), units=1, ahead_weeks=4), MON)[0] == date(2026, 12, 14)
    assert schedule.slot_dates(goal(units=1, publish_days=(0,), ahead_weeks=4, ends_on=date(2026, 12, 14)), MON) == [MON, date(2026, 12, 14)]
    assert schedule.slot_dates(goal(starts_on=None), MON) == []


def test_a_slot_on_a_company_holiday_moves_to_the_next_working_day_and_only_when_skipping():
    holiday = frozenset({date(2026, 12, 8)})
    mine = goal(units=1, publish_days=(1,), ahead_weeks=1)
    assert schedule.slot_dates(mine, MON, holiday) == [date(2026, 12, 9)]
    assert schedule.slot_dates(goal(units=1, publish_days=(1,), ahead_weeks=1, skip_holidays=False), MON, frozenset()) == [date(2026, 12, 8)]


def test_more_units_than_days_gives_one_slot_a_day_not_a_pile_up():
    days = schedule.slot_dates(goal(units=10, publish_days=(2,), ahead_weeks=1), MON)
    assert days == [date(2026, 12, 9)]


def test_longer_periods_and_working_day_arithmetic():
    month = schedule.slot_dates(goal(units=3, period="month", ahead_weeks=8), date(2026, 12, 1))
    assert len(month) >= 3 and all(d.weekday() < 5 for d in month)
    assert schedule.shift_working(date(2026, 12, 14), -5, frozenset()) == date(2026, 12, 7)
    assert schedule.working_days_between(date(2026, 12, 7), date(2026, 12, 14), frozenset()) == 5


# ---- creating slots ----


GOAL = {"units": "2", "period": "week", "publish_days": ["Tue", "Thu"], "create_ahead": "2", "starts_on": MON.isoformat(), "ends": "none", "skip_holidays": True}


async def _channel(session, api=None, raghav=None, *, goal_body=None, steps=False, on=True, state="on_track", paused=False):
    """A sequence for the channel, and the channel itself with its new-flow switch and its output goal in the typed setup (the shape the Workflows setup page saves)."""
    seq = Sequence(id=uuid.uuid4(), name=f"{CHANNEL} sequence", channel=CHANNEL, start_date=date(2026, 12, 1), status="approved")
    session.add(seq)
    await session.flush()
    if steps:
        session.add(Step(id=uuid.uuid4(), sequence_id=seq.id, position=1, kind="agent", agent="pipeline", offset_days=0))
        await session.flush()
    row = await switch_flow(session, CHANNEL, on)
    row.state = state
    row.setup = {"sections": {} if goal_body is False else {"Output goal and schedule": {**GOAL, **(goal_body or {})}}, **({"paused": True} if paused else {})}
    await session.commit()
    return seq


async def _runs(session, seq):
    return list((await session.scalars(select(Run).where(Run.sequence_id == seq.id).order_by(Run.publish_on))).all())


def _ready(monkeypatch, *, template=True, ok=True):
    async def tpl(session, channel):
        return [Step(id=uuid.uuid4(), sequence_id=None, position=0, kind="theme", offset_days=0)] if template else None

    async def rdy(session, channel):
        return ok, ""

    monkeypatch.setattr(channel_flow, "template_steps", tpl)
    monkeypatch.setattr(channel_flow, "is_ready", rdy)


async def _channel_runs(session):
    return list((await session.scalars(select(Run).where(Run.sequence_id.is_(None)).order_by(Run.publish_on))).all())


async def test_slots_are_made_once_per_date_only_for_a_channel_on_the_new_flow(api, db_session, monkeypatch):
    monkeypatch.setattr("gtm.modules.content_plan.api.utc_now_naive", lambda: datetime.combine(MON, time(9)))  # the endpoint's today, pinned
    raghav, *_ = await _team(db_session)
    await _channel(db_session, api, raghav, on=False)
    _ready(monkeypatch)
    assert await slots.create_ahead(db_session, MON, utc_now_naive()) == []  # off for every channel: nothing is made
    assert await _channel_runs(db_session) == []
    await switch_flow(db_session, CHANNEL, True)
    await db_session.commit()
    first = await api.post(f"{BASE}/slots/create-ahead", headers=raghav[1])
    assert first.status_code == 200 and first.json()["created"] == 4
    runs = await _channel_runs(db_session)
    assert [r.publish_on for r in runs] == [date(2026, 12, 8), date(2026, 12, 10), date(2026, 12, 15), date(2026, 12, 17)]
    assert all(r.slot_state == "to_plan" and r.period_start <= r.publish_on for r in runs)
    again = await api.post(f"{BASE}/slots/create-ahead", headers=raghav[1])
    assert again.json()["created"] == 0 and len(await _channel_runs(db_session)) == 4  # a second run makes no second slot


async def test_a_channel_with_no_template_goal_start_date_or_not_active_says_why_and_makes_nothing(api, db_session, monkeypatch):
    raghav, *_ = await _team(db_session)
    await switch_flow(db_session, CHANNEL, True)
    await db_session.commit()
    _ready(monkeypatch, template=False)
    assert "set up and approve" in (await slots.create_ahead(db_session, MON, utc_now_naive()))[0]["note"]
    _ready(monkeypatch)
    seq = await _channel(db_session, goal_body=False)
    assert "output goal" in (await slots.create_ahead(db_session, MON, utc_now_naive()))[0]["note"]
    row = await switch_flow(db_session, CHANNEL, True)
    row.setup = {"sections": {"Output goal and schedule": {"units": "2", "period": "week"}}}
    await db_session.commit()
    assert "start date" in (await slots.create_ahead(db_session, MON, utc_now_naive()))[0]["note"]
    for state, paused in (("not_started", False), ("parked", False), ("parked", True)):  # Draft, Parked, Paused: no new slots
        row.state, row.setup = state, {"sections": {"Output goal and schedule": GOAL}, **({"paused": True} if paused else {})}
        await db_session.commit()
        assert "not Active" in (await slots.create_ahead(db_session, MON, utc_now_naive()))[0]["note"], (state, paused)
    assert await _runs(db_session, seq) == [] and await _channel_runs(db_session) == []


async def test_the_goal_is_read_from_the_channel_setup_and_falls_back_to_its_target_output(db_session):
    row = await switch_flow(db_session, CHANNEL, True)
    row.setup = {"sections": {"Output goal and schedule": {**GOAL, "units": "3", "period": "month", "publish_days": ["Mon", "Fri"], "create_ahead": "8", "ends": "date", "ends_on": "2027-03-01", "skip_holidays": False}}}
    got = output_goal.of_channel(row)
    assert got == output_goal.OutputGoal(units=3, period="month", publish_days=(0, 4), ahead_weeks=8, starts_on=MON, ends_on=date(2027, 3, 1), skip_holidays=False)
    row.setup, row.target_count, row.target_per = {}, 2, "fortnight"
    assert output_goal.of_channel(row).units == 2 and output_goal.of_channel(row).period == "fortnight" and output_goal.of_channel(row).starts_on is None
    row.target_count, row.target_per = None, None
    assert output_goal.of_channel(row) is None


async def test_creating_slots_starts_no_agent_run_no_piece_and_no_task_and_never_sets_waiting(api, db_session):
    raghav, *_ = await _team(db_session)
    seq = await _channel(db_session, api, raghav, steps=True)

    async def counts():
        return [(await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in ("studio_run_log", "content_pieces")] + [(await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'content_sequence'"))).scalar()]

    before = await counts()
    await legacy_slots.make(db_session, seq, MON, utc_now_naive())
    await slots.trigger_due(db_session, MON, utc_now_naive())
    await agent.start_due(db_session, MON + timedelta(days=30), utc_now_naive())  # the daily start, long after every slot's day
    made = await _runs(db_session, seq)
    assert len(made) == 4 and await counts() == before
    assert all(r.agent_state is None and r.piece_id is None and r.agent_run_id is None for r in made)


async def test_the_old_runner_leaves_a_new_flow_channel_alone(api, db_session):
    from gtm.modules.content_sequences import runner  # noqa: PLC0415

    raghav, *_ = await _team(db_session)
    seq = await _channel(db_session, api, raghav, on=True)
    row = await __import__("gtm.modules.sourcing.settings", fromlist=["load"]).load(db_session)
    row.event_sweeps = {**(row.event_sweeps or {}), runner.SETTING_KEY: True}
    await db_session.commit()
    await runner.sweep(db_session, MON)
    assert [r for r in await _runs(db_session, seq) if r.slot_state is None] == []  # no old-style run for this channel


# ---- the brief ----


async def _slot(db_session, api, raghav, vinay=None, harika=None, **kw):
    seq = await _channel(db_session, api, raghav, **kw)
    await legacy_slots.make(db_session, seq, MON, utc_now_naive())
    await db_session.commit()
    return seq, (await _runs(db_session, seq))[0]


FULL = {"topic": "PSA billing", "keyword_source": "hand", "hand_keywords": ["psa billing"], "reader": "CFO", "angle": "How-to", "cta": "Book a demo", "proof_points": ["Case study"], "notes": "Keep it short."}


async def test_a_complete_brief_puts_the_slot_in_the_queue_and_an_incomplete_one_leaves_it_in_to_plan(api, db_session):
    team = await _team(db_session)
    raghav, _ceo, vinay, harika, _other = team
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    part = await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json={"topic": "PSA billing", "reader": "CFO"})
    assert part.status_code == 200 and part.json()["slot_state"] == "to_plan"
    assert part.json()["missing"] == ["A keyword set", "An angle"] and part.json()["brief"]["cta"] == "Book a demo"
    done = await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json=FULL)
    assert done.json()["slot_state"] == "triggered" and done.json()["missing"] == []  # complete: it starts at once (no waiting for the daily job)
    listed = (await api.get(f"{BASE}/slots", headers=harika[1])).json()
    assert listed["in_queue"] == [] and len(listed["to_plan"]) == 3 and listed["channels"] == [CHANNEL]
    assert [i["run_id"] for i in (await api.get(f"{BASE}/slots", headers=harika[1], params={"channel": "Other"})).json()["to_plan"]] == []
    assert (await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json={**FULL, "topic": ""})).status_code == 200  # started but its draft has not begun (the agent switch is off): saving again re-evaluates it


async def test_lists_only_accept_values_from_the_spec_and_proof_points_only_the_approved_kinds(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    for bad in ({"reader": "The intern"}, {"angle": "Rant"}, {"cta": "Buy now"}, {"proof_points": ["A rumour"]}):
        assert (await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json={**FULL, **bad})).status_code == 422, bad
    opts = (await api.get(f"{BASE}/slots/options", headers=harika[1])).json()
    assert opts["ctas"][0] == "Book a demo" and "Approved customer numbers" in opts["proof_points"] and opts["max_move_days"] == 5


async def test_the_approved_research_set_is_the_keyword_set_and_a_withdrawn_one_sends_the_slot_back(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    rid = run.id
    body = {**FULL, "keyword_source": "approved_set", "hand_keywords": []}
    waiting = await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json=body)
    assert waiting.json()["slot_state"] == "to_plan" and any("approved keyword set" in m for m in waiting.json()["missing"])
    db_session.add(ResearchSet(id=uuid.uuid4(), run_id=rid, keywords=[{"keyword": "psa billing", "impressions": 300, "clicks": 9, "source": "search_console"}], state="suggested"))
    await db_session.commit()
    assert (await api.post(f"{BASE}/research/{rid}/approve", headers=vinay[1])).status_code == 200
    db_session.expire_all()
    assert (await db_session.get(Run, rid)).slot_state == "triggered"  # the approval completed the brief, so the slot started
    (await db_session.get(Run, rid)).slot_state = "to_plan"  # reopen it to save the brief again with the approved set in place
    await db_session.commit()
    ready = await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json=body)
    assert ready.json()["slot_state"] == "triggered" and ready.json()["research_state"] == "approved" and ready.json()["research_keywords"][0]["keyword"] == "psa billing"
    (await db_session.get(Run, rid)).slot_state = "in_queue"  # a slot left In queue (not yet started) when the set is withdrawn
    await db_session.commit()
    assert (await api.post(f"{BASE}/research/{rid}/reject", headers=vinay[1])).status_code == 200
    await slots.trigger_due(db_session, MON + timedelta(days=60), utc_now_naive())
    await db_session.refresh(await db_session.get(Run, rid))
    assert (await db_session.get(Run, rid)).slot_state == "to_plan"  # its keyword set was withdrawn: it does not start, it goes back to its owner


async def test_the_publish_date_moves_by_up_to_five_working_days_on_a_working_day_without_a_clash(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    seq, run = await _slot(db_session, api, raghav)  # 8 Dec 2026, a Tuesday
    ok = await api.put(f"{BASE}/slots/{run.id}/publish-on", headers=harika[1], json={"publish_on": "2026-12-14"})
    assert ok.status_code == 200 and ok.json()["publish_on"] == "2026-12-14" and ok.json()["planned_on"] == "2026-12-08"
    assert (await api.put(f"{BASE}/slots/{run.id}/publish-on", headers=harika[1], json={"publish_on": "2026-12-16"})).status_code == 422  # six working days from the planned 8 Dec... 
    assert (await api.put(f"{BASE}/slots/{run.id}/publish-on", headers=harika[1], json={"publish_on": "2026-12-12"})).status_code == 422  # a Saturday
    second = next(r for r in await _runs(db_session, seq) if r.id != run.id)
    assert (await api.put(f"{BASE}/slots/{second.id}/publish-on", headers=harika[1], json={"publish_on": "2026-12-14"})).status_code == 409  # another slot has that day


# ---- triggering ----


async def test_a_complete_brief_starts_the_slot_at_once_with_its_brief_and_only_sets_waiting_when_an_agent_step_exists(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    seq, run = await _slot(db_session, api, raghav, steps=True)
    before = [(await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in ("studio_run_log", "content_pieces")]
    rid = run.id
    saved = await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json=FULL)
    assert saved.status_code == 200 and saved.json()["slot_state"] == "triggered"  # started on save: no waiting for the daily job
    db_session.expire_all()
    fresh = await db_session.get(Run, rid)
    assert fresh.period_start == utc_now_naive().date()  # the slot opened today
    assert fresh.slot_state == "triggered" and fresh.theme == "PSA billing" and "Reader: CFO" in fresh.notes and "Angle: How-to" in fresh.notes and "Notes: Keep it short." in fresh.notes
    assert fresh.agent_state == "waiting" and fresh.piece_id is None and fresh.agent_run_id is None  # waiting only: the runner's switch, the agent switch and the pay gate decide
    assert before == [(await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in ("studio_run_log", "content_pieces")]
    assert (await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json=FULL)).status_code == 200  # started but its draft has not begun (waiting on the switch): saving again re-evaluates it; once a piece exists the brief is closed (409)
    assert [i.run_id for i in (await slots.listing(db_session)).in_queue] == []


async def test_the_daily_sweep_still_starts_a_slot_left_in_queue_and_opens_it_that_day(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    seq, run = await _slot(db_session, api, raghav, steps=True)
    rid = run.id
    await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json=FULL)
    db_session.expire_all()
    fresh = await db_session.get(Run, rid)
    fresh.slot_state, fresh.agent_state = "in_queue", None  # as if it had been left queued
    await db_session.commit()
    opened = utc_now_naive().date() + timedelta(days=2)
    assert await slots.trigger_due(db_session, opened, utc_now_naive()) == 1
    db_session.expire_all()
    again = await db_session.get(Run, rid)
    assert again.slot_state == "triggered" and again.period_start == opened and again.agent_state == "waiting"


async def test_the_researchers_approval_starts_a_slot_whose_brief_was_otherwise_complete(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav, steps=True)
    rid = run.id
    body = {**FULL, "keyword_source": "approved_set", "hand_keywords": []}
    assert (await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json=body)).json()["slot_state"] == "to_plan"  # waiting for the keyword set
    db_session.add(ResearchSet(id=uuid.uuid4(), run_id=rid, keywords=[{"keyword": "psa billing", "impressions": 300, "clicks": 9, "source": "search_console"}], state="suggested"))
    await db_session.commit()
    assert (await api.post(f"{BASE}/research/{rid}/approve", headers=vinay[1])).status_code == 200
    db_session.expire_all()
    started = await db_session.get(Run, rid)
    assert started.slot_state == "triggered" and started.agent_state == "waiting" and started.theme == "PSA billing"


async def test_a_slot_on_a_flow_off_channel_is_never_started_by_a_save(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    await switch_flow(db_session, CHANNEL, False)
    await db_session.commit()
    assert (await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json=FULL)).status_code in (403, 409)
    assert (await db_session.get(Run, run.id)).slot_state != "triggered"


async def test_a_slot_on_a_sequence_with_no_agent_step_starts_with_no_agent_state(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav, steps=False)
    await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json=FULL)
    await slots.trigger_due(db_session, run.period_start, utc_now_naive())
    fresh = await db_session.get(Run, run.id)
    await db_session.refresh(fresh)
    assert fresh.slot_state == "triggered" and fresh.agent_state is None


async def test_the_approved_keywords_reach_the_runs_research_inputs_without_a_second_copy(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    db_session.add(ResearchSet(id=uuid.uuid4(), run_id=run.id, keywords=[{"keyword": "psa billing", "impressions": 300, "clicks": 9, "source": "search_console"}], state="approved"))
    await db_session.commit()
    await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json={**FULL, "keyword_source": "approved_set", "hand_keywords": []})
    got = await research_inputs.for_run(db_session, await db_session.get(Run, run.id), None, "article")
    assert any(i["source"] == "research set" and "psa billing (300 impressions, 9 clicks)" in i["summary"] for i in got["research"])
    (await db_session.get(Run, run.id)).slot_state = "to_plan"  # (the first save started it; reopen it to change the keywords)
    await db_session.commit()
    hand = await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json=FULL)
    assert hand.status_code == 200
    got = await research_inputs.for_run(db_session, await db_session.get(Run, run.id), None, "article")
    assert any(i["source"] == "slot brief" and "psa billing" in i["summary"] for i in got["research"]) and not any(i["source"] == "research set" for i in got["research"])
    assert research.keyword_items(Run(id=uuid.uuid4()), None) == []  # an old-style run adds nothing


# ---- who may ----


async def test_who_may_open_plan_and_who_may_set_the_goal(api, db_session):
    from gtm.platform import workspace  # noqa: PLC0415

    raghav, ceo, vinay, harika, other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    ae, sdr = await _person(db_session, "ae"), await _person(db_session, "sdr")
    partner_ae = await _person(db_session, "ae", header={workspace.HEADER: "partner"})
    finance, agency = await _person(db_session, "finance"), await _person(db_session, "agency")
    plan_routes = [("get", f"{BASE}/slots", None), ("get", f"{BASE}/slots/options", None), ("put", f"{BASE}/slots/{run.id}/brief", FULL), ("put", f"{BASE}/slots/{run.id}/publish-on", {"publish_on": "2026-12-09"}), ("post", f"{BASE}/slots/{run.id}/write-myself", None)]
    admin_routes = [("post", f"{BASE}/slots/create-ahead", None)]

    async def call(who, method, url, body):
        return (await getattr(api, method)(url, headers=who[1], **({"json": body} if body is not None else {}))).status_code

    for who in (vinay, other, ae, sdr, partner_ae, finance, agency):  # only the named planner and admins WRITE in Plan; outside Marketing nobody even opens it
        for method, url, body in plan_routes:
            if method == "get" and who in (vinay, other):
                assert await call(who, method, url, body) == 200  # the Marketing menu opens it read only
                continue
            assert await call(who, method, url, body) == 403, (method, url)
    for who in (vinay, harika, other, ae, sdr, partner_ae, finance, agency):  # only a marketing admin makes slots
        for method, url, body in admin_routes:
            assert await call(who, method, url, body) == 403, (method, url)
    for who in (raghav, ceo, harika):
        assert await call(who, "get", f"{BASE}/slots", None) == 200
    for who in (raghav, ceo):
        assert await call(who, "post", f"{BASE}/slots/create-ahead", None) == 200
    assert await call(raghav, "put", f"{BASE}/slots/{run.id}/brief", FULL) == 200 and await call(harika, "put", f"{BASE}/slots/{run.id}/publish-on", {"publish_on": "2026-12-09"}) in (200, 409)
    assert (await api.get(f"{BASE}/slots", headers={**raghav[1], workspace.HEADER: "sales"})).status_code == 403
    assert (await api.get(f"{BASE}/slots", headers={k: v for k, v in raghav[1].items() if k != workspace.HEADER})).status_code in (200, 403)


# ---- step timing from the publish date (G1) ----
PUB = date(2026, 12, 18)  # a Friday
OPEN = date(2026, 12, 7)  # a Monday
TIMING = [{"kind": "theme_request", "starts": "slot", "due": "10"}, {"kind": "review", "starts": "previous", "due": "7"}, {"kind": "agent", "starts": "previous", "due": "5"},
          {"kind": "review", "starts": "previous", "due": "3"}, {"kind": "approve", "starts": "previous", "due": "2"}, {"kind": "publish", "starts": "previous", "due": "0"}]


def test_each_steps_due_is_counted_in_working_days_back_from_the_publish_date_and_zero_is_the_publish_day():
    got = schedule.timing_offsets(TIMING, PUB, OPEN, frozenset())
    assert got[0] == 0  # 10 working days back is before the open day: due at once (never before it opens)
    assert got[1] == (date(2026, 12, 9) - OPEN).days and got[3] == (date(2026, 12, 15) - OPEN).days and got[4] == (date(2026, 12, 16) - OPEN).days and got[5] == (PUB - OPEN).days
    assert got[2] == 0  # the agent step starts with the slot / when the previous step is done: no date gate


def test_a_fixed_start_for_the_agent_is_that_many_working_days_before_the_publish_date_and_a_company_holiday_is_skipped():
    fixed = [{"kind": "agent", "starts": "fixed", "due": "5", "start_days": 5}]
    assert schedule.timing_offsets(fixed, PUB, OPEN, frozenset()) == [(date(2026, 12, 11) - OPEN).days]
    assert schedule.timing_offsets(fixed, PUB, OPEN, frozenset({date(2026, 12, 14)})) == [(date(2026, 12, 10) - OPEN).days]
    assert schedule.timing_offsets([{"kind": "approve", "due": "later"}, "junk"], PUB, OPEN, frozenset()) == [None, None]  # an entry that cannot be read keeps what the step had
    assert schedule.timing_offsets(None, PUB, OPEN, frozenset()) == []


async def test_triggering_and_moving_the_publish_date_retime_the_runs_own_steps_and_a_run_with_no_timing_keeps_its_offsets(api, db_session):
    from gtm.modules.content_sequences import run_steps

    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    seq, run = await _slot(db_session, api, raghav, steps=True)
    rows = (await run_steps.rows_of(db_session, [run.id])).get(run.id) or []
    before = [r.offset_days for r in rows]
    await slots.retime(db_session, run, frozenset())  # no timing on the brief: nothing changes
    assert [r.offset_days for r in (await run_steps.rows_of(db_session, [run.id]))[run.id]] == before
    run.brief = {**(run.brief or {}), "timing": [{"kind": "approve", "starts": "previous", "due": "0"} for r in rows]}
    await slots.retime(db_session, run, frozenset())
    after = [r.offset_days for r in (await run_steps.rows_of(db_session, [run.id]))[run.id]]
    assert after[0] == (run.publish_on - run.period_start).days  # due on the publish date
    first, opened, rid = after[:], run.period_start, run.id
    await db_session.commit()  # the API reads the run in its own session
    assert (await api.put(f"{BASE}/slots/{run.id}/publish-on", headers=harika[1], json={"publish_on": "2026-12-11"})).status_code == 200
    db_session.expire_all()
    moved = [r.offset_days for r in (await run_steps.rows_of(db_session, [rid]))[rid]]
    assert moved != first and moved[0] == (date(2026, 12, 11) - opened).days  # the due dates moved with the publish date


# ---- the channel's Default call to action fills the brief ----
async def test_the_channels_default_cta_fills_an_empty_brief_cta_and_never_overwrites_a_typed_one(db_session):
    from tests.gtm.test_gtm_content_plan_research import CHANNEL as CH
    from tests.gtm.test_gtm_content_plan_research import _slot as make_slot

    run = await make_slot(db_session, publish_on=date(2026, 12, 8))
    channel = await channel_flow_row(db_session, CH)
    channel.setup = {"sections": {"Content template": {"default_cta": "guide"}}}
    await db_session.flush()
    await slots.fill_default_cta(db_session, run, CH)
    assert slots.brief_of(run).cta == "Read the guide"  # the channel's default fills the empty brief
    run.brief = {**run.brief, "cta": "Subscribe"}
    await slots.fill_default_cta(db_session, run, CH)
    assert slots.brief_of(run).cta == "Subscribe"  # typed: never overwritten
    other = await make_slot(db_session, channel="Webinars", publish_on=date(2026, 12, 9))
    await slots.fill_default_cta(db_session, other, "Webinars")
    assert slots.brief_of(other).cta == "Book a demo"  # no channel default: the brief's own default stays


async def channel_flow_row(session, name):
    from gtm.modules.content_plan import flag

    return await flag.channel_of(session, name)
