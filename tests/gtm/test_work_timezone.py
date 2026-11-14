"""A rep's work time zone (R3, 14 Nov): saved on /me, validated, and moving the nightly batch and the day boundary of their daily room."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import text

from gtm.modules.outreach import capacity, drafter
from gtm.modules.outreach import settings as outreach_settings
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import RunRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_outreach import company_for, draft_of, email_step, enrolled, person, rep_actor, sequence_with, set_slot

KOLKATA, LOS_ANGELES = "Asia/Kolkata", "America/Los_Angeles"
# 08:30 UTC on 7 Jan: 14:00 in Kolkata (past 01:00), 00:30 in Los Angeles (not yet), 08:30 in the workspace's UTC.
EARLY = datetime(2030, 1, 7, 8, 30)


async def set_zone(session, rep, name: str | None) -> None:
    await session.execute(text("UPDATE users SET work_timezone = :name WHERE id = :id"), {"name": name, "id": rep.user_id})


async def rep_with_draft(session, name: str, zone: str | None, due: datetime):
    rep = await rep_actor(session)
    contact = await person(session, rep, await company_for(session, rep, name), name)
    await enrolled(session, rep, await sequence_with(session, rep, [email_step()], name=name), contact)
    draft = await draft_of(session, contact)
    (await session.get(RunRecord, draft.run_id)).due_at = due
    await set_zone(session, rep, zone)
    await session.flush()
    return rep, draft


async def test_each_rep_gets_one_batch_after_01_00_in_their_own_zone(db_session):
    await set_slot(db_session)
    due = EARLY + timedelta(hours=20)
    _, kolkata = await rep_with_draft(db_session, "Kay", KOLKATA, due)
    _, angeles = await rep_with_draft(db_session, "Lou", LOS_ANGELES, due)

    assert await drafter.plan(db_session, EARLY, allowed=True) == 1  # only Kolkata's morning has begun
    await db_session.refresh(kolkata), await db_session.refresh(angeles)
    assert kolkata.drafting_run_id is not None and angeles.drafting_run_id is None
    assert await drafter.plan(db_session, EARLY + timedelta(minutes=5), allowed=True) == 0

    assert await drafter.plan(db_session, EARLY + timedelta(hours=1), allowed=True) == 1  # 01:30 in Los Angeles
    await db_session.refresh(angeles)
    assert angeles.drafting_run_id is not None
    assert await drafter.plan(db_session, EARLY + timedelta(hours=1, minutes=5), allowed=True) == 0
    state = await outreach_settings.state_of(db_session)
    assert set(state["last_batch_by_rep"].values()) == {"2030-01-07"} and len(state["last_batch_by_rep"]) == 2


async def test_a_rep_without_a_zone_keeps_the_workspace_batch_and_is_not_touched_by_others(db_session):
    await set_slot(db_session)
    due = EARLY + timedelta(hours=20)
    _, plain = await rep_with_draft(db_session, "Una", None, due)
    _, angeles = await rep_with_draft(db_session, "Lou", LOS_ANGELES, due)

    assert await drafter.plan(db_session, EARLY, allowed=True) == 1  # the workspace (UTC) is past 01:00, Los Angeles is not
    await db_session.refresh(plain), await db_session.refresh(angeles)
    assert plain.drafting_run_id is not None and angeles.drafting_run_id is None
    state = await outreach_settings.state_of(db_session)
    assert state["last_batch_on"] == "2030-01-07" and "last_batch_by_rep" not in state


async def test_changing_zone_the_same_local_day_does_not_write_a_second_batch(db_session):
    await set_slot(db_session)
    rep, draft = await rep_with_draft(db_session, "Kay", KOLKATA, EARLY + timedelta(hours=20))
    assert await drafter.plan(db_session, EARLY, allowed=True) == 1
    await db_session.refresh(draft)
    draft.drafting_run_id = None  # as if the run had finished and left it to be written again
    await db_session.flush()
    assert await drafter.plan(db_session, EARLY + timedelta(minutes=1), allowed=True) == 0


async def test_the_days_room_turns_over_at_midnight_in_the_reps_zone(db_session):
    rep = await rep_actor(db_session)
    contact = await person(db_session, rep, await company_for(db_session, rep), "Dana")
    enrollment = await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step()]), contact)
    enrollment.enrolled_at = datetime(2030, 1, 7, 17, 0)
    await db_session.flush()
    conf, evening = await engine.settings(db_session), datetime(2030, 1, 7, 22, 0)  # 03:30 on 8 Jan in Kolkata

    assert (await capacity.day_numbers(db_session, rep.user_id, conf, evening))[2] == 1  # the workspace's 7 Jan includes 17:00
    await set_zone(db_session, rep, KOLKATA)
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, evening))[2] == 0  # Kolkata's 8 Jan began at 18:30 UTC
    start, end = capacity.day_bounds(conf, evening, KOLKATA)
    assert (start, end) == (datetime(2030, 1, 7, 18, 30), datetime(2030, 1, 8, 18, 30))
    assert capacity.day_bounds(conf, evening)[0] == datetime(2030, 1, 7, 0, 0)


async def test_work_timezone_saves_reads_and_clears(api, db_session):
    me = await make_user(db_session, role="ae")
    headers = bearer(token_for(me, "ae"))
    first = (await api.get("/api/v2/me/work-timezone", headers=headers)).json()
    assert first["work_timezone"] is None and first["workspace_timezone"] and "America/Chicago" in [o["name"] for o in first["friendly"]]
    assert "Europe/Paris" in first["others"] and "America/Chicago" not in first["others"]

    saved = await api.put("/api/v2/me/work-timezone", json={"work_timezone": KOLKATA}, headers=headers)
    assert saved.status_code == 200 and saved.json()["work_timezone"] == KOLKATA
    assert (await api.get("/api/v2/me/work-timezone", headers=headers)).json()["work_timezone"] == KOLKATA
    other = await make_user(db_session, role="ae")
    assert (await api.get("/api/v2/me/work-timezone", headers=bearer(token_for(other, "ae")))).json()["work_timezone"] is None
    cleared = await api.put("/api/v2/me/work-timezone", json={"work_timezone": None}, headers=headers)
    assert cleared.json()["work_timezone"] is None


async def test_an_unknown_zone_is_refused_and_nothing_changes(api, db_session):
    me = await make_user(db_session, role="ae")
    headers = bearer(token_for(me, "ae"))
    await api.put("/api/v2/me/work-timezone", json={"work_timezone": LOS_ANGELES}, headers=headers)
    for bad in ("Mars/Olympus", "../etc/passwd", "PST", "x" * 100):
        refused = await api.put("/api/v2/me/work-timezone", json={"work_timezone": bad}, headers=headers)
        assert refused.status_code == 422, bad
    assert (await api.get("/api/v2/me/work-timezone", headers=headers)).json()["work_timezone"] == LOS_ANGELES
