"""Releases, What's new, progress and the admin report (spec 32.4 to 32.6)."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select, text

from gtm.modules.notifications import schedule
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.training import service
from gtm.modules.training.models import ReleaseRecord, TrainingProgressRecord
from gtm.modules.training.schemas import ProgressBody
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 2, 16, 0)  # Monday, 08:00 in Los Angeles.


async def rep(session, role: str = "ae", name: str = "Ada", email: str | None = None) -> Actor:
    address = email or f"{uuid.uuid4().hex[:6]}@beacon.li"
    user = await make_user(session, role=role, name=name, email=address)
    return Actor(user_id=user, email=address, name=name, role=role)


def body(simulation: str, *, completed: bool = True, **fields) -> ProgressBody:
    return ProgressBody(simulation_id=simulation, simulation_version="v2.4", mode="let_me_try", started_at=NOW - timedelta(minutes=4), completed=completed, **fields)


async def only_go_live(session) -> None:
    """These are about one release. The later ones have their own test."""
    await session.execute(text("DELETE FROM release WHERE version <> 'v2.4'"))


async def go_live(session) -> ReleaseRecord:
    return await session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v2.4"))


async def test_the_go_live_release_is_seeded_with_its_thirteen_simulations(db_session):
    release = await go_live(db_session)
    assert release.required is True and release.required_by == date(2026, 11, 2) and len(release.simulation_ids) == 13
    assert "annie-agency-review" not in release.simulation_ids  # Removed in v2.5.
    assert set(release.notes_by_persona) == {"annie", "ae", "sdr", "admin"}


async def test_the_accounts_release_says_what_changed_for_each_persona_and_isnt_required(db_session):
    release = await db_session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v3.7-accounts"))
    assert release.required is False and set(release.notes_by_persona) == {"ae", "sdr", "admin", "annie"}
    assert release.simulation_personas == {"accounts-home": ["ae", "sdr", "admin", "annie"], "accounts-review": ["admin", "annie"]}


async def test_the_deal_cycle_release_has_its_six_simulations_and_isnt_required(db_session):
    release = await db_session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v2.6"))
    assert set(release.simulation_ids) == {"deal-brief-and-intro", "deal-replies-reschedule", "deal-after-meeting", "deal-keep-moving", "deal-missing-notes", "admin-prompts"}
    assert release.required is False and "deal-after-meeting" in (await db_session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v3.0"))).simulation_ids


def test_who_is_which_persona():
    assert service.personas_of(role="ae", email="ada@beacon.li") == {"ae"}
    assert service.personas_of(role="sdr", email="sam@beacon.li") == {"sdr"}
    assert service.personas_of(role="admin", email="annie@beacon.li") == {"admin", "annie"}
    assert service.personas_of(role="marketing", email="m@beacon.li") == {"marketing"}  # Events (P1) gave the marketing roles their own persona, so a note can reach them
    assert service.personas_of(role="marketing_head", email="m@beacon.li") == {"marketing"}
    assert service.personas_of(role="agency", email="a@beacon.li") == set()
    # Persona (who a note is for) is not the capability (who sees the workspace): a personal Marketing grant adds the persona, an admin isn't Marketing by role.
    assert service.personas_of(role="ae", email="a@beacon.li", marketing=True) == {"ae", "marketing"}
    assert service.personas_of(role="admin", email="a@beacon.li") == {"admin"}
    # An admin who works in Partnerships (46.14) is both: the admin note and the partner simulations.
    assert service.personas_of(role="admin", email="shahruk@beacon.li", partner=True) == {"admin", "partner"}


async def test_someone_sees_whats_new_for_their_persona_and_only_their_simulations(db_session):
    await only_go_live(db_session)
    ae = await rep(db_session, "ae")
    view = await service.home(db_session, ae)
    assert view.personas == ["ae"] and view.has_new is True
    release = view.whats_new[0]
    assert release.version == "v2.4" and "rep-stage-change-note" in release.mine and "annie-sourcing-review" not in release.mine and "admin-settings" not in release.mine
    assert "rep-review-send" in view.required
    sdr = await service.home(db_session, await rep(db_session, "sdr"))
    assert "rep-stage-change-note" not in sdr.whats_new[0].mine and "rep-review-send" in sdr.whats_new[0].mine


async def test_later_comes_back_three_times_then_only_the_dot_stays(db_session):
    await only_go_live(db_session)
    ae = await rep(db_session, "ae")
    release = await go_live(db_session)
    for _ in range(3):
        assert (await service.home(db_session, ae)).whats_new
        await service.later(db_session, ae, release.id, NOW)
    view = await service.home(db_session, ae)
    assert view.whats_new == [] and view.has_new is True and view.required
    with pytest.raises(NotFound):
        await service.later(db_session, ae, uuid.uuid4(), NOW)


async def test_completing_every_simulation_clears_it(db_session):
    await only_go_live(db_session)
    sdr = await rep(db_session, "sdr")
    release = await go_live(db_session)
    mine = (await service.home(db_session, sdr)).whats_new[0].mine
    await service.record(db_session, sdr, body(mine[0]), NOW)
    view = await service.home(db_session, sdr)
    assert mine[0] not in view.required and view.has_new is True
    assert next(item for item in view.statuses if item.simulation_id == mine[0]).status == "completed"
    for simulation in mine[1:]:
        await service.record(db_session, sdr, body(simulation), NOW)
    view = await service.home(db_session, sdr)
    assert view.whats_new == [] and view.has_new is False and view.required == []
    assert release.id == view.releases[0].id or view.releases


async def test_a_run_left_part_way_is_in_progress_and_replaying_keeps_the_completion(db_session):
    ae = await rep(db_session, "ae")
    await service.record(db_session, ae, body("rep-review-send", completed=False, steps_completed=2), NOW)
    assert (await service.home(db_session, ae)).statuses[0].status == "in_progress"
    await service.record(db_session, ae, body("rep-review-send"), NOW)
    await service.record(db_session, ae, body("rep-review-send", completed=False), NOW + timedelta(days=1))
    status = (await service.home(db_session, ae)).statuses[0]
    assert status.status == "completed" and status.completed_at is not None


async def test_viewing_as_someone_doesnt_count_for_them(db_session):
    ae = await rep(db_session, "ae")
    viewing = Actor(user_id=ae.user_id, email=ae.email, name=ae.name, role="ae", impersonated_by=uuid.uuid4())
    with pytest.raises(Unprocessable):
        await service.record(db_session, viewing, body("rep-review-send"), NOW)


def test_a_mode_must_be_one_of_the_two():
    with pytest.raises(ValidationError):
        ProgressBody(simulation_id="x", simulation_version="v1", mode="watch", started_at=datetime.now(UTC))


async def test_the_report_shows_who_what_and_where_people_stumble(db_session):
    await only_go_live(db_session)
    admin = await rep(db_session, "admin", "Rakesh", "rakesh.report@beacon.li")
    done = await rep(db_session, "sdr", "Sam")
    behind = await rep(db_session, "sdr", "Bea")
    home = await service.home(db_session, done)
    for simulation in home.whats_new[0].mine:
        await service.record(db_session, done, body(simulation), NOW)
    await service.record(db_session, behind, body("rep-review-send", wrong_clicks={"s3": 4, "s1": 1}), NOW)
    await service.record(db_session, done, body("rep-replies", wrong_clicks={"s3": 2}), NOW)
    view = await service.report(db_session, admin)
    people = {row.name: row for row in view.users}
    assert people["Sam"].outstanding == [] and "rep-replies" in people["Bea"].outstanding and "rep-review-send" not in people["Bea"].outstanding
    assert next(row for row in view.simulations if row.simulation_id == "rep-review-send").completed == 2
    row = next(row for row in view.releases if row.version == "v2.4")
    assert row.required is True and row.people >= 2 and row.done >= 1
    assert (view.wrong_steps[0].simulation_id, view.wrong_steps[0].step, view.wrong_steps[0].wrong_clicks) == ("rep-review-send", "s3", 4)
    with pytest.raises(Forbidden):
        await service.report(db_session, done)


async def test_the_monday_digest_says_who_has_not_finished(db_session):
    await rep(db_session, "sdr", "Bea")
    await db_session.execute(text("UPDATE notification_settings SET paused = false"))
    settings = await notification_settings.load(db_session)
    fired = await schedule._training_outstanding(db_session, settings, NOW)
    assert fired >= 1
    sent = await db_session.scalar(select(NotificationSendRecord).where(NotificationSendRecord.event == "training.outstanding"))
    assert "rakesh@beacon.li" in sent.recipients and "Bea: " in sent.body and "rep-review-send" in sent.body
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "training_outstanding"))
    rule.last_run_on = None
    assert await schedule._training_outstanding(db_session, settings, NOW + timedelta(days=1)) == 0  # Not a Monday.


async def test_the_api_needs_a_session_and_the_report_is_for_admins(api, db_session):
    assert (await api.get("/api/v2/training")).status_code == 401
    user = await make_user(db_session, role="sdr")
    token = bearer(token_for(user, "sdr"))
    home = await api.get("/api/v2/training", headers=token)
    assert home.status_code == 200 and home.json()["personas"] == ["sdr"]
    saved = await api.post("/api/v2/training/progress", json={"simulation_id": "rep-replies", "simulation_version": "v2.4", "mode": "show_me", "started_at": "2026-11-01T10:00:00Z", "completed": True}, headers=token)
    assert saved.status_code == 204
    assert await db_session.scalar(select(TrainingProgressRecord.simulation_id).where(TrainingProgressRecord.user_id == user)) == "rep-replies"
    assert (await api.get("/api/v2/training/report", headers=token)).status_code == 403


async def test_the_analytics_release_says_what_changed_for_each_persona_and_isnt_required(db_session):
    release = await db_session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v4.1-analytics"))
    assert release.required is False and set(release.notes_by_persona) == {"ae", "sdr", "admin", "annie"}
    assert release.simulation_personas == {"analytics-home": ["admin", "annie"], "analytics-my-numbers": ["ae", "sdr"]}


async def test_the_2_nov_release_tells_each_role_what_changed(db_session):
    release = await db_session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v4.3-2-nov"))
    assert release.required is False and set(release.notes_by_persona) == {"ae", "sdr", "admin", "annie"}
    assert set(release.simulation_personas) == set(release.simulation_ids) and "rep-what-goes-out" in release.simulation_ids


async def test_the_open_link_release_has_a_note_for_admins_and_annie(db_session):
    notes = await db_session.scalar(text("SELECT notes_by_persona FROM release WHERE version = 'v4.38-open-link'"))
    assert {"ae", "sdr", "admin", "annie"} <= set(notes) and "Open link" in notes["admin"]


async def test_the_marketing_workspace_release_names_marketing_partner_and_admin(db_session):
    release = await db_session.scalar(select(ReleaseRecord).where(ReleaseRecord.version == "v5.20-mkt-ws"))
    assert release.title == "Your Marketing workspace" and release.required is False
    assert set(release.notes_by_persona) == {"marketing", "partner", "admin"}
    assert release.simulation_ids == ["marketing-workspace"] and release.simulation_personas == {"marketing-workspace": ["marketing"]}
