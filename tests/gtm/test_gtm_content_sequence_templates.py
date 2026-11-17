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


async def test_two_creates_in_flight_at_once_make_one_sequence_and_both_answer_with_it(api, db_session):
    import asyncio

    _, mine = await _marketer(db_session)
    body = {"channel": "YouTube", "start_date": "2026-11-30"}
    one, two = await asyncio.gather(api.post(f"{BASE}/youtube/create", headers=mine, json=body), api.post(f"{BASE}/youtube/create", headers=mine, json=body))
    assert one.status_code == two.status_code == 201
    assert one.json()["id"] == two.json()["id"]  # the second waited for the first's row (the advisory lock), then found it
    assert (await db_session.execute(text("SELECT count(*) FROM content_sequences WHERE channel = 'YouTube' AND start_date = '2026-11-30'"))).scalar() == 1


def test_the_create_takes_the_advisory_lock_before_it_looks_for_the_existing_draft():
    import inspect

    from gtm.modules.content_sequence_templates import api as templates_api

    source = inspect.getsource(templates_api.create_content_sequence_from_template)
    assert source.index("pg_advisory_xact_lock") < source.index("existing = await session.scalar")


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


PLAN_NAMES = ["Comparison pages (5 new)", "Pillar pages (5)", "Review sites (G2, Capterra, Gartner Peer Insights)"]  # the real plan channel names that prod refused


async def _plan_programs(session, items=PLAN_NAMES, program="Be found"):
    import json

    options = json.dumps([{"value": program, "label": program, "items": items}])
    await session.execute(text("INSERT INTO picklists (entity, field, options, updated_at) VALUES ('task', 'marketing_program', CAST(:o AS jsonb), now())"), {"o": options})
    await session.commit()


def test_the_loose_key_ignores_case_spacing_a_trailing_note_and_and():
    from gtm.modules.content_sequence_templates.plan_match import key_of

    assert key_of("Pillar pages (5)") == key_of("pillar  pages") == "pillar pages"
    assert key_of("Comparison pages (5 new)") == "comparison pages"
    assert key_of("Review sites (G2, Capterra, Gartner Peer Insights)") == key_of("Review sites") == "review sites"
    assert key_of("Q & A") == key_of("q and a")


async def test_the_three_templates_prod_refused_now_match_the_real_plan_channel_names(api, db_session):
    _, mine = await _marketer(db_session)
    await _plan_programs(db_session)
    listed = {t["key"]: t["plan_channels"] for t in (await api.get(BASE, headers=mine)).json()}
    assert listed["comparison_pages"] == ["Comparison pages (5 new)"] and listed["pillar_pages"] == ["Pillar pages (5)"]
    assert listed["review_sites"] == ["Review sites (G2, Capterra, Gartner Peer Insights)"] and listed["newsletter"] == []
    for key, template_channel, plan in (("comparison_pages", "Comparison pages", PLAN_NAMES[0]), ("pillar_pages", "Pillar pages", PLAN_NAMES[1]), ("review_sites", "Review sites", PLAN_NAMES[2])):
        for sent in (template_channel, plan):  # the template's own label and the plan's actual name both confirm it
            made = await api.post(f"{BASE}/{key}/create", headers=mine, json={"channel": sent, "program": "Be found", "start_date": "2026-11-23"})
            assert made.status_code == 201, made.text
            assert made.json()["channel"] == plan  # the sequence stores the PLAN channel's actual name


async def test_a_template_with_no_matching_plan_channel_is_refused_naming_the_plan_channels(api, db_session):
    _, mine = await _marketer(db_session)
    await _plan_programs(db_session)
    refused = await api.post(f"{BASE}/newsletter/create", headers=mine, json={"channel": "Newsletter", "start_date": "2026-11-23"})
    assert refused.status_code == 422 and "Pillar pages (5)" in refused.text


async def test_two_matching_plan_channels_are_listed_and_one_must_be_chosen(api, db_session):
    _, mine = await _marketer(db_session)
    await _plan_programs(db_session, ["Pillar pages (5)", "Pillar pages (partner)"])
    both = {t["key"]: t["plan_channels"] for t in (await api.get(BASE, headers=mine)).json()}["pillar_pages"]
    assert both == ["Pillar pages (5)", "Pillar pages (partner)"]
    unchosen = await api.post(f"{BASE}/pillar_pages/create", headers=mine, json={"channel": "Pillar pages", "start_date": "2026-11-23"})
    assert unchosen.status_code == 422 and "Pillar pages (partner)" in unchosen.text
    chosen = await api.post(f"{BASE}/pillar_pages/create", headers=mine, json={"channel": "Pillar pages (partner)", "start_date": "2026-11-23"})
    assert chosen.status_code == 201 and chosen.json()["channel"] == "Pillar pages (partner)"


async def test_the_sequence_and_its_steps_go_to_the_plan_channels_owner_else_the_creator(api, db_session):
    from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord

    creator, mine = await _marketer(db_session)
    channel_owner, _ = await _marketer(db_session)
    await _plan_programs(db_session)
    motion = MotionRecord(key="be-found", letter="A", name="Be found", program_value="be-found")
    db_session.add(motion)
    await db_session.flush()
    db_session.add(ChannelRecord(motion_id=motion.id, name="Pillar pages (5)", owner_user_id=channel_owner, state="on_track"))
    db_session.add(ChannelRecord(motion_id=motion.id, name="Comparison pages (5 new)", owner_user_id=None, state="on_track"))
    await db_session.commit()
    owned = (await api.post(f"{BASE}/pillar_pages/create", headers=mine, json={"channel": "Pillar pages (5)", "start_date": "2026-11-23"})).json()
    assert owned["owner"]["id"] == str(channel_owner)
    steps = (await db_session.execute(text("SELECT user_id FROM content_sequence_steps WHERE sequence_id = :s"), {"s": owned["id"]})).scalars().all()
    assert steps and all(str(who) == str(channel_owner) for who in steps)
    nobody = (await api.post(f"{BASE}/comparison_pages/create", headers=mine, json={"channel": "Comparison pages (5 new)", "start_date": "2026-11-23"})).json()
    assert nobody["owner"]["id"] == str(creator)  # the channel has no owner: whoever makes it
    explicit = (await api.post(f"{BASE}/review_sites/create", headers=mine, json={"channel": "Review sites (G2, Capterra, Gartner Peer Insights)", "owner_id": str(channel_owner), "start_date": "2026-11-23"})).json()
    assert explicit["owner"]["id"] == str(channel_owner)  # an explicit owner always wins
