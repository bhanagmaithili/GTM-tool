"""The approval-chains seed migration seeds the Marketing approval chains into the existing store: two with their people, five as one step nobody holds yet; a kind that has steps is never touched."""
from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

from sqlalchemy.orm.attributes import flag_modified

from gtm.modules.content import chains, needs_person
from gtm.modules.sourcing.settings import load

# Build renumbers the migration (its revision and file name), so find it by the marker it writes, never by its number.
_PATH = next(p for p in sorted((Path(__file__).resolve().parents[2] / "alembic" / "versions").glob("*.py")) if 'KEY, MARK = "content_approval_chains"' in p.read_text())
_SPEC = importlib.util.spec_from_file_location("migration_seed_approval_chains", _PATH)
migration = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migration)

PEOPLE = {n: [str(uuid.uuid4())] for n in ("Avinash", "John", "Rakesh", "Vaisakh", "Raghav")}


def test_the_named_chains_get_their_people_in_order_and_the_rest_one_empty_step():
    out = migration.plan({}, PEOPLE)
    assert [s["approver_id"] for s in out["hunt_list"]] == [PEOPLE[n][0] for n in ("Avinash", "John", "Rakesh")]
    assert [s["approver_id"] for s in out["ad_copy"]] == [PEOPLE[n][0] for n in ("Vaisakh", "Avinash", "Raghav")]
    for kind in ("review_ask", "community_answer", "listing", "advocacy_ask", "invite"):
        [step] = out[kind]
        assert step["approver_id"] is None and step["role"] == "named_answerer" and "nobody named yet" in step["label"]


def test_a_name_with_no_user_or_two_users_is_an_unfilled_step_not_a_guess_and_existing_chains_stay():
    people = {**PEOPLE, "John": [], "Raghav": [str(uuid.uuid4()), str(uuid.uuid4())]}
    mine = [{"label": "Mine", "approver_id": PEOPLE["Rakesh"][0], "role": None, "optional": False, "stage": 1}]
    out = migration.plan({"listing": mine}, people)
    assert out["listing"] == mine  # a kind that has steps is left as it is
    assert [s["role"] for s in out["hunt_list"]] == [None, "named_answerer", None] and out["hunt_list"][1]["label"] == "Hunt list: John (nobody named yet)"
    assert out["ad_copy"][2]["approver_id"] is None
    assert migration.plan(out, people) == out  # a second run changes nothing


def test_the_downgrade_removes_only_what_the_seed_wrote():
    mine = [{"label": "Mine", "approver_id": PEOPLE["Rakesh"][0], "role": None, "optional": False, "stage": 1}]
    seeded = migration.plan({"listing": mine}, PEOPLE)
    assert migration.unseed(seeded) == {"listing": mine}


async def test_the_settings_screen_and_needs_a_person_read_the_seeded_chains(db_session):
    settings = await load(db_session)
    stored = dict(settings.event_sweeps or {})
    stored[chains.CHAINS_KEY] = migration.plan({}, {n: [] for n in PEOPLE})  # nobody found: every step waits
    settings.event_sweeps = stored
    flag_modified(settings, "event_sweeps")
    await db_session.commit()
    shown = await chains.view(db_session)
    assert set(shown) == set(migration.CHAINS) and shown["hunt_list"][0].approver is None and shown["hunt_list"][0].role == "named_answerer"
    waiting = {r.title for r in await needs_person.rows(db_session)}
    assert any("Hunt list: Avinash (nobody named yet)" in t for t in waiting) and any("Listing approval" in t for t in waiting)
