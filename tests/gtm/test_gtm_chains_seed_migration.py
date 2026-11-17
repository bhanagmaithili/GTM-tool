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

PEOPLE = {n: [str(uuid.uuid4())] for n in ("Avinash", "John", "Rakesh", "Vaisakh", "Raghav", "Harika", "Harrsha", "Vinay", "Abhinav")}
PRODUCTION = {**PEOPLE, "Harrsha": []}  # no user yet
FINAL = {
    "hunt_list": ("Avinash", "John", "Rakesh"), "ad_copy": ("Vaisakh", "Raghav"), "review_ask": ("Harika", "Harrsha", "Raghav"), "advocacy_ask": ("Harika", "Harrsha", "Raghav"),
    "community_answer": ("Harika",), "listing": ("Vinay", "Raghav"), "invite": ("Abhinav", "John", "Raghav"),
}  # Rakesh's final approvers, in order; Raghav has no extra non-blocking step anywhere


def test_every_chain_gets_its_final_approvers_in_order_and_nothing_extra():
    out = migration.plan({}, PEOPLE)
    assert set(out) == set(FINAL)
    for kind, names in FINAL.items():
        assert [s["approver_id"] for s in out[kind]] == [PEOPLE[n][0] for n in names], kind
        assert all(s["role"] is None and not s["optional"] for s in out[kind]), kind  # no account-owner step, no non-blocking step


def test_with_no_user_for_harrsha_that_step_waits_and_no_one_is_guessed():
    out = migration.plan({}, PRODUCTION)
    for kind in ("review_ask", "advocacy_ask"):
        assert [s["role"] for s in out[kind]] == [None, "named_answerer", None] and out[kind][1]["label"].endswith("Harrsha (nobody named yet)")
    assert [s["approver_id"] for s in out["invite"]] == [PEOPLE[n][0] for n in ("Abhinav", "John", "Raghav")]


def test_a_name_with_no_user_or_two_users_is_an_unfilled_step_not_a_guess_and_existing_chains_stay():
    people = {**PEOPLE, "John": [], "Raghav": [str(uuid.uuid4()), str(uuid.uuid4())]}
    mine = [{"label": "Mine", "approver_id": PEOPLE["Rakesh"][0], "role": None, "optional": False, "stage": 1}]
    out = migration.plan({"listing": mine}, people)
    assert out["listing"] == mine  # a kind that has steps is left as it is
    assert [s["role"] for s in out["hunt_list"]] == [None, "named_answerer", None] and out["hunt_list"][1]["label"] == "Hunt list: John (nobody named yet)"
    assert [s["approver_id"] for s in out["ad_copy"]] == [PEOPLE["Vaisakh"][0], None]  # two Raghavs: not a guess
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
    assert any("Hunt list: Avinash (nobody named yet)" in t for t in waiting) and any("Listing: Vinay (nobody named yet)" in t for t in waiting)


async def test_the_upgrade_finds_harrsha_by_email_though_his_first_name_is_spelled_differently(db_session):
    from alembic.migration import MigrationContext  # noqa: PLC0415
    from alembic.operations import Operations  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    from tests.gtm.factories import make_user  # noqa: PLC0415

    harrsha = await make_user(db_session, role="", name="Harrsha Chaittanya", email="harrsha@beacon.li")
    harika = await make_user(db_session, role="marketing", name="Harika Test", email="harika-seed-test@beacon.li")
    settings = await load(db_session)
    settings.event_sweeps = {}
    flag_modified(settings, "event_sweeps")
    await db_session.commit()

    def run(sync_session):
        with Operations.context(MigrationContext.configure(sync_session.connection())):
            migration.upgrade()

    await db_session.run_sync(run)
    db_session.expire_all()
    stored = dict((await load(db_session)).event_sweeps)[chains.CHAINS_KEY]
    steps = stored["review_ask"]
    assert steps[0]["approver_id"] == str(harika) and steps[1]["approver_id"] == str(harrsha) and steps[1]["role"] is None and len(steps) == 3  # matched by email: a step for a user with no role
    assert stored["community_answer"][0]["approver_id"] == str(harika)
    assert migration.CHAINS["review_ask"][1] == ["Harika", "Harrsha", "Raghav"]
    assert (await db_session.execute(text("SELECT count(*) FROM users WHERE is_active AND lower(name) LIKE 'harrsha%'"))).scalar() == 1
