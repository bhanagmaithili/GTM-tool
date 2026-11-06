"""The team table's batched calls: overdue counts for several people, and several scorecards, equal what each person's own call says."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from app.api.v1.endpoints import performance
from app.models.user import User
from gtm.platform.clock import local_day
from tests.gtm.factories import bearer, insert_row, make_account, make_prospect, make_user, token_for


async def _get(api, user, path, role="sdr"):
    return await api.get(path, headers=bearer(token_for(user, role)))


async def _day_for(db_session, me, other):
    account = await make_account(db_session, name="Day Co", sdr_id=me)
    parked = await make_account(db_session, name="Parked Co", account_status="not_a_fit", sdr_id=me)
    now = local_day("UTC").now
    await make_prospect(db_session, account, first_name="Late", sdr_id=me, next_followup_at=now - timedelta(days=1))
    await make_prospect(db_session, account, first_name="Later", assigned_to_id=me, next_followup_at=now - timedelta(hours=3))
    await make_prospect(db_session, account, first_name="Stale", sdr_id=me, next_followup_at=now - timedelta(days=20))
    await make_prospect(db_session, account, first_name="No", sdr_id=me, sequence_status="not_interested", next_followup_at=now - timedelta(hours=1))
    await make_prospect(db_session, parked, first_name="Parked", sdr_id=me, next_followup_at=now - timedelta(hours=1))
    await make_prospect(db_session, account, first_name="Theirs", sdr_id=other, assigned_to_id=me, next_followup_at=now - timedelta(hours=1))
    contact = await make_prospect(db_session, account, first_name="Task", sdr_id=me)
    for title, who, due, extra in (("Two days late", me, now - timedelta(days=2), {}), ("Tonight", me, now + timedelta(hours=1), {}), ("A month late", me, now - timedelta(days=30), {}),
                                   ("Not mine", other, now - timedelta(hours=1), {}), ("Closed", me, now - timedelta(hours=1), {"status": "completed", "completed_at": now})):
        await insert_row(db_session, "tasks", title=title, entity_type="contact", entity_id=contact, assigned_to_id=who, created_at=now, updated_at=now, due_at=due, **extra)


async def test_overdue_for_several_people_is_what_each_persons_own_day_counts(api, db_session):
    me, other, boss = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr"), await make_user(db_session, role="admin")
    await _day_for(db_session, me, other)
    batched = (await _get(api, boss, f"/api/v2/my-day/overdue?tz=UTC&person={me}&person={other}", "admin")).json()
    assert {row["person_id"]: row["overdue"] for row in batched} == {str(me): (await _get(api, boss, f"/api/v2/my-day?tz=UTC&person={me}", "admin")).json()["counts"]["overdue"], str(other): (await _get(api, boss, f"/api/v2/my-day?tz=UTC&person={other}", "admin")).json()["counts"]["overdue"]}
    assert {row["person_id"]: row["overdue"] for row in batched}[str(me)] >= 3


async def test_only_admins_ask_about_other_people_and_anyone_gets_their_own(api, db_session):
    me, other = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr")
    assert (await _get(api, me, f"/api/v2/my-day/overdue?tz=UTC&person={other}")).status_code == 403
    own = (await _get(api, me, "/api/v2/my-day/overdue?tz=UTC")).json()
    assert [row["person_id"] for row in own] == [str(me)]


async def _user(db_session, user_id) -> User:
    return await db_session.get(User, user_id)


async def test_a_lite_scorecard_has_the_same_numbers_as_the_full_one_for_the_metrics_it_carries(db_session):
    boss, rep = await make_user(db_session, role="admin"), await make_user(db_session, role="sdr")
    await _day_for(db_session, rep, boss)
    await db_session.execute(text("UPDATE users SET role = 'sdr' WHERE id = :id"), {"id": rep})
    admin, sdr = await _user(db_session, boss), await _user(db_session, rep)
    full = await performance.get_scorecard(db_session, admin, sdr.id, "week", None)
    lite = await performance.get_scorecards(db_session, admin, [sdr.id, sdr.id], "week", None, None)
    assert len(lite) == 1 and lite[0].rep_id == str(sdr.id)
    wanted = {m.key: m for m in [*full.activity.metrics, *full.outcomes.metrics]}
    assert [m.key for m in lite[0].metrics] == list(performance.LITE_DEFAULT)
    for metric in lite[0].metrics:
        assert (metric.value, metric.target, metric.attainment, metric.rag) == (wanted[metric.key].value, wanted[metric.key].target, wanted[metric.key].attainment, wanted[metric.key].rag)


async def test_a_lite_scorecard_for_someone_who_isnt_an_admin_is_their_own(db_session):
    first, second = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr")
    me = await _user(db_session, first)
    lite = await performance.get_scorecards(db_session, me, [second], "week", None, ["calls_made"])
    assert [row.rep_id for row in lite] == [str(first)] and [m.key for m in lite[0].metrics] == ["calls_made"]
