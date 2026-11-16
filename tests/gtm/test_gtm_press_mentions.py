"""B21-3: monthly analyst and press mentions typed by hand (source 'manual', as of the 1st), never over a synced value, edits journaled, listed rows linked to a target only by a person, future months refused, Marketing only."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, LogRecord, MotionRecord
from gtm.modules.press_targets import mentions
from gtm.modules.press_targets.models import PressMentionRecord
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/press-targets/mentions"
TARGETS = "/api/v2/press-targets"
MARKETING = {workspace.HEADER: "marketing"}


async def _person(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _plan(session):
    motion = MotionRecord(key="be-trusted", letter="B", name="Be trusted", sort_order=2)
    session.add(motion)
    await session.flush()
    session.add(ChannelRecord(motion_id=motion.id, name="Analyst and press relations", state="planned"))
    await session.commit()


def _month(back=1):
    first = utc_now_naive().replace(day=1)
    for _ in range(back):
        first = (first - timedelta(days=1)).replace(day=1)
    return first.strftime("%Y-%m")


def _body(month, analyst=3, press=7, **more):
    return {"month": month, "analyst": analyst, "press": press, **more}


async def test_counts_are_stored_as_manual_on_the_first_edited_and_journaled(api, db_session):
    user, headers = await _person(db_session)
    await _plan(db_session)
    month = _month()
    done = (await api.put(URL, headers=headers, json=_body(month, note="Gartner wave"))).json()
    assert done["saved"] == 2 and done["skipped_synced"] == []
    rows = (await db_session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key.like("press_mentions_%")))).all()
    assert {r.metric_key: (float(r.value), r.source) for r in rows} == {"press_mentions_analyst_monthly": (3.0, "manual"), "press_mentions_press_monthly": (7.0, "manual")}
    assert all(r.as_of == datetime.strptime(month, "%Y-%m") and r.entered_by_id == user and r.note == "Gartner wave" for r in rows)
    assert (await api.put(URL, headers=headers, json=_body(month, analyst=5, press=7, note="Gartner wave"))).json()["saved"] == 1
    shown = (await api.get(URL, headers=headers, params={"month": month})).json()
    assert [c["value"] for c in shown["counts"]] == [5, 7] and shown["note"] == "Gartner wave"
    assert len((await db_session.scalars(select(MetricValueRecord))).all()) == 2
    assert any("from 3 to 5" in line for line in (await db_session.scalars(select(LogRecord.text))).all()), "the edit is journaled"


async def test_a_synced_count_is_never_overwritten(api, db_session):
    _, headers = await _person(db_session)
    month = _month()
    db_session.add(MetricValueRecord(metric_key="press_mentions_press_monthly", value=40, as_of=datetime.strptime(month, "%Y-%m"), source="studio scan"))
    await db_session.commit()
    done = (await api.put(URL, headers=headers, json=_body(month, analyst=2, press=1))).json()
    assert done["saved"] == 1 and done["skipped_synced"] == ["press"]
    press = next(c for c in done["mentions"]["counts"] if c["kind"] == "press")
    assert press["value"] == 40 and press["locked"] is True


async def test_future_months_and_bad_input_are_refused(api, db_session):
    _, headers = await _person(db_session)
    future = (utc_now_naive().replace(day=1) + timedelta(days=40)).strftime("%Y-%m")
    assert (await api.put(URL, headers=headers, json=_body(future))).status_code == 422
    assert (await api.put(URL, headers=headers, json=_body("nov"))).status_code == 422
    assert (await api.put(URL, headers=headers, json=_body(_month(), analyst=-1))).status_code == 422
    assert (await api.put(URL, headers=headers, json=_body(_month(), mentions=[{"outlet": "FT", "url": "ftp://x"}]))).status_code == 422
    too_many = [{"outlet": "FT", "url": f"https://ft.example/{i}"} for i in range(11)]
    assert (await api.put(URL, headers=headers, json=_body(_month(), mentions=too_many))).status_code == 422
    assert (await db_session.scalars(select(MetricValueRecord))).all() == []


async def test_listed_mentions_are_added_once_and_only_suggest_a_target(api, db_session):
    _, headers = await _person(db_session)
    target = (await api.post(TARGETS, headers=headers, json={"name": "Dana Lee", "outlet": "Gartner", "kind": "analyst"})).json()
    month = _month()
    rows = [{"outlet": "gartner", "url": "https://g.example/a"}, {"outlet": "Gartner", "url": "https://g.example/b", "author": "Someone Else"}]
    done = (await api.put(URL, headers=headers, json=_body(month, mentions=rows))).json()
    assert done["listed_added"] == 2 and done["listed_skipped"] == 0
    first, second = sorted(done["mentions"]["listed"], key=lambda m: m["url"])
    assert [s["id"] for s in first["suggested"]] == [target["id"]] and first["target"] is None, "suggested, not linked"
    assert second["suggested"] == [], "an author that does not match narrows the suggestion away"
    assert (await db_session.scalars(select(PressMentionRecord.target_id))).all() == [None, None]
    again = (await api.put(URL, headers=headers, json=_body(month, mentions=rows[:1]))).json()
    assert again["listed_added"] == 0 and again["listed_skipped"] == 1


async def test_a_person_links_a_mention_and_it_shows_in_the_targets_history(api, db_session):
    _, headers = await _person(db_session)
    target = (await api.post(TARGETS, headers=headers, json={"name": "Dana Lee", "outlet": "Gartner", "kind": "analyst"})).json()
    done = (await api.put(URL, headers=headers, json=_body(_month(), mentions=[{"outlet": "Gartner", "url": "https://g.example/a"}]))).json()
    mention = done["mentions"]["listed"][0]
    linked = await api.put(f"{URL}/{mention['id']}/target", headers=headers, json={"target_id": target["id"]})
    assert linked.status_code == 200 and linked.json()["target"]["id"] == target["id"]
    listed = (await api.get(f"{TARGETS}/{target['id']}/mentions", headers=headers)).json()
    assert [m["url"] for m in listed] == ["https://g.example/a"]
    history = (await api.get(f"{TARGETS}/{target['id']}/history", headers=headers)).json()
    assert any("Mention in" in (e["body"] or "") for e in history)
    cleared = await api.put(f"{URL}/{mention['id']}/target", headers=headers, json={"target_id": None})
    assert cleared.json()["target"] is None


async def test_the_reader_gives_the_control_panel_both_counts(api, db_session):
    _, headers = await _person(db_session)
    month = _month()
    await api.put(URL, headers=headers, json=_body(month, analyst=1, press=2))
    read = await mentions.monthly_mentions(db_session, month)
    assert [(c.kind, c.value, c.source) for c in read.counts] == [("analyst", 1, "manual"), ("press", 2, "manual")]


async def test_only_marketing_and_admins_reach_the_mentions(api, db_session):
    _, mkt = await _person(db_session)
    target = (await api.post(TARGETS, headers=mkt, json={"name": "Dana Lee", "outlet": "Gartner"})).json()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.get(URL, headers=headers)).status_code == 403, role
            assert (await api.put(URL, headers=headers, json=_body(_month()))).status_code == 403, role
            assert (await api.put(f"{URL}/{target['id']}/target", headers=headers, json={"target_id": None})).status_code == 403, role
            assert (await api.get(f"{TARGETS}/{target['id']}/mentions", headers=headers)).status_code == 403, role
    _, admin = await _person(db_session, "admin")
    assert (await api.get(URL, headers=admin)).status_code == 200
