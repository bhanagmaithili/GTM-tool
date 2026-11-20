"""The Activity pass is built once for a period and shared for a few seconds (20 Nov: the same reads ran for every card on a page and queued behind each other).

The figures must not change: every route returns the same body with the share on as with it off, including the as-of-touch exclusion and the SDR pay gate lines. A failed pass is never kept,
two workspaces never share one, and each person's lines stay their own.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.analytics import reach
from gtm.modules.analytics.vocabulary import load_stages
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect
from tests.gtm.test_analytics_drills import RECENT, _world

PARTNER = {workspace.HEADER: "partner"}


async def _fixture(db):
    """The drills world plus the shapes the exclusion and the gate care about: a deal worked at the touch then parked (Deputy), one worked now, a customer, and a LinkedIn thread with text."""
    w = await _world(db)
    now = utc_now_naive()
    sdr = w["sdr_id"]
    sam = await db.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": sdr})
    parked = await make_account(db, name="Parked Co", sdr_id=sdr, assigned_to_id=w["ae_id"])
    deal = await make_deal(db, parked, name="Parked deal", stage="nurture", assigned_to_id=w["ae_id"])
    for stage, days in (("msa_review", 20), ("nurture", 5)):
        await insert_row(db, "deal_stage_history", deal_id=deal, from_stage=None, to_stage=stage, changed_at=now - timedelta(days=days))
    worked = await make_account(db, name="Worked Co", sdr_id=sdr, assigned_to_id=w["ae_id"])
    await make_deal(db, worked, name="Worked deal", stage="demo_scheduled", assigned_to_id=w["ae_id"])
    won = await make_account(db, name="Won Co", sdr_id=sdr, assigned_to_id=w["ae_id"])
    await make_deal(db, won, name="Won deal", stage="closed_won", assigned_to_id=w["ae_id"])
    for account, days in ((parked, 10), (parked, 2), (worked, 1), (won, 1)):
        address = f"s.{uuid.uuid4().hex[:8]}@shared.example"
        person = await make_prospect(db, account, sdr_id=sdr, email=address)
        await add_activity(db, type="call", medium="call", source="manual", created_by_id=sdr, created_at=now - timedelta(days=days), contact_id=person, call_outcome="connected")
        await add_activity(db, type="email", medium="email", source="personal_email_sync", contact_id=person, email_from=address, email_to=sam, email_message_id=f"s-{uuid.uuid4().hex[:8]}", created_by_id=sdr, created_at=now - timedelta(days=days))
    open_co = await make_account(db, name="Open Co", sdr_id=sdr, assigned_to_id=w["ae_id"])
    person = await make_prospect(db, open_co, sdr_id=sdr, email=f"o.{uuid.uuid4().hex[:8]}@shared.example")
    await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=sdr, created_at=now - RECENT, contact_id=person, content="Hello there", metadata={"event": "linkedin_message"})
    await add_activity(db, type="linkedin", medium="linkedin", source="watchtower", created_at=now - RECENT, contact_id=person, content="Yes please", metadata={"event": "reply_received"})
    await db.commit()
    return w


async def _everything(api, w):
    sdr = str(w["sdr_id"])
    out = {}
    for name, path, who, params in (
        ("activity", "/api/v2/analytics/activity", "admin", {"window_days": 30}),
        ("mine", "/api/v2/analytics/mine", "sdr", {"window_days": 30}),
        ("funnel", "/api/v2/analytics/funnel", "admin", {"window_days": 30}),
        ("card", f"/api/v2/plan/people/{sdr}", "admin", {"period": "month"}),
        ("rows_calls", "/api/v2/analytics/mine/activity-rows", "admin", {"window_days": 30, "kind": "calls", "user_id": sdr}),
        ("rows_responded", "/api/v2/analytics/mine/activity-rows", "admin", {"window_days": 30, "kind": "responded", "user_id": sdr}),
        ("plan_rows", f"/api/v2/plan/people/{sdr}/activity-rows", "admin", {"kind": "touches", "period": "month"}),
    ):
        response = await api.get(path, params=params, headers=bearer(w[who]))
        assert response.status_code == 200, (name, response.text[:200])
        out[name] = response.json()
    return out


async def test_every_figure_is_the_same_with_the_shared_pass_on_as_off_including_the_exclusion_and_the_gate_lines(api, db_session, monkeypatch):
    w = await _fixture(db_session)
    plain = await _everything(api, w)
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    first = await _everything(api, w)   # builds the passes
    second = await _everything(api, w)  # served from them
    assert first == plain and second == plain
    assert reach._cache  # the share was really used
    # The exclusion is in what was compared: the parked deal's touch while it was worked, the worked deal's and the customer's are out; the others count.
    row = next(r for r in plain["activity"]["sdrs"] if r["id"] == str(w["sdr_id"]))
    assert row["calls"] >= 1 and row["emails"] >= 1
    # The SDR pay gate lines (touches and dials against their targets) are part of the card compared above.
    assert {m["key"] for m in plain["card"]["sdr"]["activity"]} >= {"touches", "dials"}


async def test_two_workspaces_never_share_a_pass_and_each_persons_lines_stay_their_own(api, db_session, monkeypatch):
    w = await _fixture(db_session)
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    window = dict(window_days=30)
    sales = (await api.get("/api/v2/analytics/mine", params=window, headers=bearer(w["sdr"]))).json()["activity"]["calls"]
    await api.get("/api/v2/analytics/partners/mine", params=window, headers={**bearer(w["admin"]), **PARTNER})
    assert (await api.get("/api/v2/analytics/mine", params=window, headers=bearer(w["sdr"]))).json()["activity"]["calls"] == sales
    stages = await load_stages(db_session)
    now = utc_now_naive()
    mine = await reach.load(db_session, now - timedelta(days=30), now, stages, keep=w["sdr_id"])
    other = await reach.load(db_session, now - timedelta(days=30), now, stages, keep=w["ae_id"])
    assert mine is not other and len(reach._cache) >= 2
    assert all(event.channel for event in (mine.by_rep.get(w["sdr_id"]) or reach.Work()).events)
    assert not (other.by_rep.get(w["sdr_id"]) or reach.Work()).events  # the AE's keep holds none of the SDR's lines


async def test_a_failed_pass_is_not_kept_and_asking_while_one_is_built_runs_it_once(db_session, monkeypatch):
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    stages = await load_stages(db_session)
    now = utc_now_naive()
    calls = {"n": 0}
    real = reach._load

    async def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database hiccup")
        await asyncio.sleep(0.2)
        return await real(*args, **kwargs)

    monkeypatch.setattr(reach, "_load", flaky)
    with pytest.raises(RuntimeError):
        await reach.load(db_session, now - timedelta(days=7), now, stages)
    assert not reach._cache  # nothing kept from the failure
    # Two callers at once: one build serves both (the second runs on its own session in production; here they share the test's, so run them in turn).
    first = await reach.load(db_session, now - timedelta(days=7), now, stages)
    again = await reach.load(db_session, now - timedelta(days=7), now, stages)
    assert again is first and calls["n"] == 2


async def test_timing_of_a_page_load_with_and_without_the_shared_pass(api, db_session, monkeypatch, capsys):
    """Not a gate: prints the before and after for the same fixture (a page asks for the same pass four times)."""
    w = await _fixture(db_session)
    now = utc_now_naive()
    sdr = w["sdr_id"]
    account = await make_account(db_session, name="Bulk Co", sdr_id=sdr, assigned_to_id=w["ae_id"])
    people = [await make_prospect(db_session, account, sdr_id=sdr, email=f"b{i}.{uuid.uuid4().hex[:6]}@bulk.example") for i in range(40)]
    for i in range(1500):
        await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=sdr, created_at=now - timedelta(minutes=5 + i), contact_id=people[i % 40], call_outcome="attempted")
    await db_session.commit()

    async def page():
        started = time.perf_counter()
        for path, who, params in (
            ("/api/v2/analytics/mine", "sdr", {"window_days": 30}),
            ("/api/v2/analytics/activity", "admin", {"window_days": 30}),
            ("/api/v2/analytics/funnel", "admin", {"window_days": 30}),
            ("/api/v2/plan/me", "sdr", {}),
        ):
            await api.get(path, params=params, headers=bearer(w[who]))
        return time.perf_counter() - started

    before = await page()
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    cold = await page()
    warm = await page()
    with capsys.disabled():
        print(f"\nTIMING page of four requests, 30 days, 1,500 extra calls: shared pass off {before:.2f}s, on (first load) {cold:.2f}s, on (repeat) {warm:.2f}s")


async def test_two_different_visible_sets_never_share_a_pass_and_a_new_month_is_its_own_entry(db_session, monkeypatch):
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    stages = await load_stages(db_session)
    now = utc_now_naive()
    window = (now - timedelta(days=7), now)
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    first = await reach.load(db_session, *window, stages, within={a, b})
    other = await reach.load(db_session, *window, stages, within={a, c})
    same = await reach.load(db_session, *window, stages, within={b, a})  # the same set in another order
    assert first is not other and same is first
    # The key is the full sorted ids, never a hash(): sets that differ in one id differ in the key.
    assert reach._within_key({a, b}) != reach._within_key({a, c}) and reach._within_key({a, b}) == reach._within_key({b, a}) and reach._within_key(None) is None
    # The pay gate's month: the first of the month starts a different period, so it can never be served the month before's pass.
    november = now.replace(month=11, day=1, hour=0, minute=0, second=0, microsecond=0) if now.month == 11 else now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    october = (november - timedelta(days=1)).replace(day=1)
    keys = {reach._key(db_session, start, end, stages, None, None, None, False) for start, end in ((october, november), (november, november + timedelta(days=30)), (november, november + timedelta(days=31)))}
    assert len(keys) == 3
    before = len(reach._cache)
    await reach.load(db_session, october, november, stages)
    await reach.load(db_session, november, november + timedelta(days=30), stages)
    assert len(reach._cache) == before + 2


async def test_no_route_changes_a_shared_pass_in_place_and_it_cannot_be_changed_by_accident(api, db_session, monkeypatch):
    """Deep snapshot of every cached pass before and after all seven routes (twice, the second time served from the cache): identical. And the pass is read-only: its sets and lines are frozen."""
    import copy

    w = await _fixture(db_session)
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    await _everything(api, w)
    assert reach._cache
    snapshot = {key: copy.deepcopy((dict(value.by_rep), dict(value.people))) for key, (_, value) in reach._cache.items()}
    await _everything(api, w)
    await _everything(api, w)
    assert set(reach._cache) >= set(snapshot)
    for key, (by_rep, people) in snapshot.items():
        current = reach._cache[key][1]
        assert (dict(current.by_rep), dict(current.people)) == (by_rep, people)
    # Read-only on purpose.
    some = next(iter(reach._cache.values()))[1]
    work = next(iter(some.by_rep.values()))
    with pytest.raises(AttributeError):
        work.responded.add(uuid.uuid4())  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        work.events.append(None)  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        some.by_rep[uuid.uuid4()] = work  # type: ignore[index]


class _Anyone:
    """The stand-in some callers pass for "every person": equal to anything, and not hashable."""

    __hash__ = None  # type: ignore[assignment]

    def __eq__(self, other: object) -> bool:
        return True


def _same(a, b) -> bool:
    return {k: (w.calls, w.emails, w.linkedin, sorted(w.reached), sorted(w.responded), len(w.events)) for k, w in a.by_rep.items()} == {k: (w.calls, w.emails, w.linkedin, sorted(w.reached), sorted(w.responded), len(w.events)) for k, w in b.by_rep.items()}


async def test_every_shape_of_caller_works_with_the_sharing_on_and_gives_the_same_figures(db_session, monkeypatch):
    """Every way the load() call sites ask (grep of gtm: no keep, a person, keep_unassigned, geographies, a visible set), plus an equals-everything keep: no TypeError, identical figures, and nothing odd kept."""
    w = await _fixture(db_session)
    stages = await load_stages(db_session)
    now = utc_now_naive()
    start, end = now - timedelta(days=30), now
    some = {uuid.uuid4(), uuid.uuid4()}
    shapes = [
        {}, {"keep": w["sdr_id"]}, {"keep": w["ae_id"]}, {"keep_unassigned": True}, {"geographies": {"America"}}, {"within": some}, {"within": set()},
        {"keep": w["sdr_id"], "within": some}, {"keep": _Anyone()}, {"keep": _Anyone(), "geographies": {"America"}},
    ]
    off = []
    for shape in shapes:
        off.append(await reach._load(db_session, start, end, stages, **shape))
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    reach._cache.clear()
    for shape, plain in zip(shapes, off, strict=True):
        first = await reach.load(db_session, start, end, stages, **shape)
        again = await reach.load(db_session, start, end, stages, **shape)
        assert _same(first, plain) and _same(again, plain), shape
    # Only plain keys were kept; the equals-everything caller built its own pass every time and left no entry.
    assert all(type(part) in (str, type(start), tuple, uuid.UUID, bool, type(None)) for key in reach._cache for part in key)
    before = len(reach._cache)
    await reach.load(db_session, start, end, stages, keep=_Anyone())
    assert len(reach._cache) == before


async def test_a_key_is_none_for_anything_that_is_not_a_plain_value():
    from datetime import datetime

    now = datetime(2026, 11, 21, 12, 0, 0)

    class _Session:
        info: dict = {}

    key = lambda **kw: reach._key(_Session(), now, now, "stages", kw.get("geographies"), kw.get("keep"), kw.get("within"), kw.get("keep_unassigned", False))  # noqa: E731
    assert key() is not None and key(keep=uuid.uuid4()) is not None and key(within={uuid.uuid4()}) is not None and key(geographies={"America"}) is not None
    for odd in (_Anyone(), object(), [1], {"a": 1}):
        assert key(keep=odd) is None
    assert key(within=[uuid.uuid4()]) is None and key(within={_Anyone.__name__: 1}) is None
    assert key(geographies={1}) is None


@pytest.mark.parametrize("side", ["sales", "partners"])
@pytest.mark.parametrize(("path", "params"), [
    ("/api/v2/analytics/activity", {"window_days": 30}), ("/api/v2/analytics/mine", {"window_days": 30}), ("/api/v2/analytics/funnel", {"window_days": 30}),
    ("/api/v2/analytics/mine/activity-rows", {"window_days": 30, "kind": "calls"}), ("/api/v2/analytics/mine/activity-rows", {"window_days": 30, "kind": "emails"}),
    ("/api/v2/analytics/mine/activity-rows", {"window_days": 30, "kind": "responded"}), ("/api/v2/analytics/activity/unassigned-rows", {"window_days": 30}),
    ("/api/v2/analytics/partners/mine", {"window_days": 30}),
])
async def test_every_analytics_route_answers_the_same_with_the_sharing_on_as_off(api, db_session, monkeypatch, side, path, params):
    """The suite runs with the sharing off, which hides a failure that only the cache's key can cause: each route, in each workspace, off then on twice, must give one body."""
    w = await _fixture(db_session)
    headers = {**bearer(w["admin"]), **({workspace.HEADER: "partner"} if side == "partners" else {})}
    if side == "partners" and "partners" not in path and "activity" not in path and "mine" not in path:
        pytest.skip("a Sales-only route")
    plain = await api.get(path, params=params, headers=headers)
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    reach._cache.clear()
    first = await api.get(path, params=params, headers=headers)
    second = await api.get(path, params=params, headers=headers)
    assert plain.status_code < 500 and first.status_code == plain.status_code == second.status_code, (side, path, first.text[:200])
    assert first.json() == plain.json() == second.json() if plain.status_code == 200 else True


async def test_memory_is_bounded_expired_passes_are_freed_and_large_ones_are_never_kept(db_session, monkeypatch):
    monkeypatch.setattr(reach, "CACHE_SECONDS", 30.0)
    reach._cache.clear()
    stages = await load_stages(db_session)
    now = utc_now_naive()
    # (1) At most eight entries: the ninth pushes the one expiring soonest out.
    for days in range(1, 12):
        await reach.load(db_session, now - timedelta(days=days), now, stages)
    assert len(reach._cache) == reach._CACHE_MAX == 8
    # (2) Expired entries are freed on a read and on an insert, not only when bumped.
    for key in list(reach._cache):
        expires, value = reach._cache[key]
        reach._cache[key] = (time.monotonic() - 1, value)
    await reach.load(db_session, now - timedelta(days=2), now, stages)  # a read of something else purges the expired
    assert len(reach._cache) == 1
    stale_key = next(iter(reach._cache))
    reach._cache[stale_key] = (time.monotonic() - 1, reach._cache[stale_key][1])
    await reach.load(db_session, now - timedelta(days=3), now, stages)  # an insert purges too
    assert stale_key not in reach._cache and len(reach._cache) == 1
    # (3) A person's lines (keep) are kept up to 30 days, never for longer; a team pass up to 90, never for longer; all time never.
    reach._cache.clear()
    who = uuid.uuid4()
    await reach.load(db_session, now - timedelta(days=30), now, stages, keep=who)
    assert len(reach._cache) == 1
    await reach.load(db_session, now - timedelta(days=31 + 1), now, stages, keep=who)
    await reach.load(db_session, now - timedelta(days=90), now, stages, keep=who)
    assert len(reach._cache) == 1
    await reach.load(db_session, now - timedelta(days=90), now, stages)
    assert len(reach._cache) == 2
    await reach.load(db_session, now - timedelta(days=92), now, stages)
    await reach.load(db_session, now - timedelta(days=1095), now, stages)  # all time
    await reach.load(db_session, now - timedelta(days=1095), now, stages, keep=who)
    assert len(reach._cache) == 2
    # What is not kept is still right: the same figures as the unshared pass.
    big = await reach.load(db_session, now - timedelta(days=1095), now, stages)
    plain = await reach._load(db_session, now - timedelta(days=1095), now, stages)
    assert _same(big, plain)
