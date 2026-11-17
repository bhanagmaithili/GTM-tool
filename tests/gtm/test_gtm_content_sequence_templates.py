"""X-5: a content sequence made from a standard template is a DRAFT with its channel set on purpose; nothing runs, no task is made, nothing is sent."""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from gtm.modules.content_sequence_templates import templates
from gtm.modules.content_sequences import runner
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_editor import _programs

MARKETING = {workspace.HEADER: "marketing"}
BASE = "/api/v2/content-sequence-templates"
SEQUENCES = "/api/v2/content-sequences"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


def test_every_template_is_valid_and_uses_a_kind_the_suggested_chains_know():
    assert templates.problems() == []
    assert {t.channel for t in templates.ALL} >= {"Pillar pages", "Blog articles", "Newsletter", "LinkedIn founder and leader posts"}


async def test_the_list_is_for_the_marketing_team_and_says_whether_the_head_seat_is_filled(api, db_session):
    _, mine = await _marketer(db_session)
    outsider = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    assert (await api.get(BASE, headers=outsider)).status_code == 403
    found = (await api.get(BASE, headers=mine)).json()
    assert len(found) == len(templates.ALL) and all(t["approver_ready"] is False for t in found)  # nobody filled the seat in this test


async def test_a_template_makes_a_draft_with_the_channel_set_and_starts_nothing(api, db_session):
    owner, mine = await _marketer(db_session)
    made = await api.post(f"{BASE}/blog_articles/create", headers=mine, json={"channel": "Blog articles", "start_date": "2026-11-23"})
    assert made.status_code == 201, made.text
    seq = made.json()
    assert seq["status"] == "draft" and seq["channel"] == "Blog articles" and seq["piece_kind"] == "article" and seq["rhythm"] == "weekly"
    assert [s["kind"] for s in seq["step_list"]] == ["theme_request", "agent", "review", "approve", "publish"] and all(s["agent"] is None for s in seq["step_list"])
    assert seq["approver"] is None and seq["owner"]["id"] == str(owner)  # the seat is a setting: nobody is named in code
    assert (await db_session.execute(text("SELECT count(*) FROM content_sequence_runs"))).scalar() == 0
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'content_sequence'"))).scalar() == 0


async def test_the_channel_must_be_repeated_and_match_the_template(api, db_session):
    _, mine = await _marketer(db_session)
    wrong = await api.post(f"{BASE}/newsletter/create", headers=mine, json={"channel": "Blog articles", "start_date": "2026-11-23"})
    assert wrong.status_code == 422 and "Newsletter" in wrong.text
    assert (await api.post(f"{BASE}/newsletter/create", headers=mine, json={"start_date": "2026-11-23"})).status_code == 422  # no confirmation at all
    assert (await api.post(f"{BASE}/nope/create", headers=mine, json={"channel": "x", "start_date": "2026-11-23"})).status_code == 422


async def test_a_channel_that_is_not_one_of_the_programs_is_refused_with_the_reason(api, db_session):
    _, mine = await _marketer(db_session)
    await _programs(db_session)  # the programs list: "Be found" has Blog articles; "Be there" does not
    await db_session.commit()
    ok = await api.post(f"{BASE}/blog_articles/create", headers=mine, json={"channel": "Blog articles", "program": "Be found", "start_date": "2026-11-23"})
    assert ok.status_code == 201 and ok.json()["program"] == "Be found"
    refused = await api.post(f"{BASE}/blog_articles/create", headers=mine, json={"channel": "Blog articles", "program": "Be there", "start_date": "2026-11-30"})
    assert refused.status_code == 422 and "channel" in refused.text.lower()


async def test_the_same_template_on_the_same_start_date_is_the_draft_that_is_already_there(api, db_session):
    _, mine = await _marketer(db_session)
    first = (await api.post(f"{BASE}/youtube/create", headers=mine, json={"channel": "YouTube", "start_date": "2026-11-23"})).json()
    second = await api.post(f"{BASE}/youtube/create", headers=mine, json={"channel": "YouTube", "start_date": "2026-11-23"})
    assert second.json()["id"] == first["id"]
    assert (await db_session.execute(text("SELECT count(*) FROM content_sequences WHERE channel = 'YouTube'"))).scalar() == 1
    other = (await api.post(f"{BASE}/youtube/create", headers=mine, json={"channel": "YouTube", "start_date": "2026-12-07"})).json()
    assert other["id"] != first["id"]


async def test_the_head_seat_is_whoever_an_admin_put_on_the_chains_and_the_owner_cannot_approve_alone(api, db_session):
    from gtm.modules.content import chains
    from gtm.modules.sourcing.settings import load as load_settings

    owner, mine = await _marketer(db_session)
    head, theirs = await _marketer(db_session, "marketing_head")
    settings = await load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), chains.CHAINS_KEY: {"page": [{"label": "Head approval", "approver_id": str(head), "role": None, "optional": False, "stage": 1}]}}
    await db_session.commit()
    seq = (await api.post(f"{BASE}/pillar_pages/create", headers=mine, json={"channel": "Pillar pages", "start_date": "2026-11-23"})).json()
    assert seq["approver"]["id"] == str(head)
    assert (await api.post(f"{SEQUENCES}/{seq['id']}/submit", headers=mine)).status_code == 200
    assert (await api.post(f"{SEQUENCES}/{seq['id']}/approve", headers=mine)).status_code in (403, 409)  # not its owner
    assert (await api.post(f"{SEQUENCES}/{seq['id']}/approve", headers=theirs)).status_code == 200


async def test_a_sweep_makes_nothing_for_a_draft_even_with_the_runner_on(db_session):
    _, _ = await _marketer(db_session)
    assert await runner.sweep(db_session, date(2026, 11, 30)) == 0
