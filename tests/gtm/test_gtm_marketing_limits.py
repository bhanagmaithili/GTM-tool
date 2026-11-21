"""The admin Limits block (Channel types screen): the three content length limits, read and saved in the one settings key. Marketing admins only; a bad pair is a plain 422; nothing blocks, sends or spends."""
from __future__ import annotations

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.sourcing.settings import load as load_settings
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/marketing/workflows/limits"
DEFAULTS = {"piece": (200, 120_000), "ai_answers": (200, 60_000), "community_answer": (20, 6_000)}


def _by(rows):
    return {r["type_key"]: r for r in rows}


async def test_the_limits_read_as_the_defaults_until_an_admin_changes_one(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    for who in (ceo, raghav):
        rows = (await api.get(BASE, headers=who)).json()
        assert [r["type_key"] for r in rows] == ["piece", "ai_answers", "community_answer"]
        assert [r["label"] for r in rows] == ["Piece", "AI answers", "Community answer"]
        for r in rows:
            assert (r["min"], r["max"]) == DEFAULTS[r["type_key"]] == (r["default_min"], r["default_max"]) and r["overridden"] is False


async def test_a_saved_limit_is_what_the_reader_uses_and_reset_brings_the_default_back(api, db_session):
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    done = await api.put(f"{BASE}/community_answer", json={"min": 50, "max": 9000}, headers=raghav)
    assert done.status_code == 200
    rows = _by(done.json())
    assert (rows["community_answer"]["min"], rows["community_answer"]["max"], rows["community_answer"]["overridden"]) == (50, 9000, True)
    assert rows["piece"]["overridden"] is False and (rows["piece"]["min"], rows["piece"]["max"]) == DEFAULTS["piece"]
    stored = (await load_settings(db_session)).event_sweeps[contract.LIMITS_KEY]
    assert stored == {"community_answer": {"min": 50, "max": 9000}}  # the one key, the shape the reader takes
    assert contract.parse_limits(stored)["community_answer"] == (50, 9000)  # the reader sees exactly what the screen saved
    assert _by((await api.get(BASE, headers=raghav)).json())["community_answer"]["max"] == 9000
    reset = await api.delete(f"{BASE}/community_answer", headers=raghav)
    assert reset.status_code == 200
    assert (_by(reset.json())["community_answer"]["min"], _by(reset.json())["community_answer"]["max"], _by(reset.json())["community_answer"]["overridden"]) == (20, 6000, False)
    assert (await load_settings(db_session)).event_sweeps[contract.LIMITS_KEY] == {}


async def test_a_bad_pair_is_refused_with_the_reason_and_nothing_is_stored(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    cases = [({"min": 500, "max": 500}, "smaller than the maximum"), ({"min": 900, "max": 100}, "smaller than the maximum"), ({"min": -1, "max": 100}, "below 0"), ({"min": 10, "max": 1_000_001}, "above 1,000,000")]
    for body, why in cases:
        response = await api.put(f"{BASE}/piece", json=body, headers=ceo)
        assert response.status_code == 422 and why in response.text, (body, response.text)
    assert (await api.put(f"{BASE}/piece", json={"min": "a", "max": 100}, headers=ceo)).status_code == 422  # not a number
    assert (await api.put(f"{BASE}/piece", json={"min": 1.5, "max": 100}, headers=ceo)).status_code == 422  # not a whole number
    assert (await api.put(f"{BASE}/listing", json={"min": 1, "max": 2}, headers=ceo)).status_code == 404  # only the three editable content types
    assert (await api.delete(f"{BASE}/listing", headers=ceo)).status_code == 404
    row = await load_settings(db_session)
    assert contract.LIMITS_KEY not in (row.event_sweeps or {})
    assert _by((await api.get(BASE, headers=ceo)).json())["piece"]["overridden"] is False


def test_the_route_and_the_reader_share_one_check():
    assert contract.limit_problem(0, 1) is None and contract.limit_problem(5, 6) is None
    assert contract.limit_problem(True, 10) and contract.limit_problem(1, 1_000_001) and contract.limit_problem(-1, 5) and contract.limit_problem(10, 10) and contract.limit_problem(None, 10)
    assert contract.parse_limits({"piece": {"min": 10, "max": 1_000_001}, "ai_answers": {"min": 1, "max": 2}}) == {**contract.DEFAULT_LIMITS, "ai_answers": (1, 2)}  # an invalid entry keeps its default


async def test_everyone_who_is_not_a_marketing_admin_gets_a_403_on_every_limits_route(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing")
    _, plain_head = await _person(db_session, "marketing_head")  # a marketing head without the personal grant
    roles = {}
    for role in ("ae", "sdr", "admin", "viewer", "partnerships"):
        roles[role] = {**bearer(token_for(await make_user(db_session, role=role), role)), "X-Workspace": "marketing"}
    partner_ceo = {**bearer(token_for(await make_user(db_session, role="ceo"), "ceo")), "X-Workspace": "partner"}
    for who in (harika, plain_head, partner_ceo, *roles.values()):
        assert (await api.get(BASE, headers=who)).status_code == 403
        assert (await api.put(f"{BASE}/piece", json={"min": 1, "max": 2}, headers=who)).status_code == 403
        assert (await api.delete(f"{BASE}/piece", headers=who)).status_code == 403
    assert (await api.get(BASE)).status_code in (401, 403)  # no sign-in at all
    row = await load_settings(db_session)
    assert contract.LIMITS_KEY not in (row.event_sweeps or {})  # a refused call stored nothing
    assert (await api.put(f"{BASE}/piece", json={"min": 1, "max": 2}, headers=ceo)).status_code == 200


async def test_a_length_outside_the_saved_limits_is_a_warning_and_still_never_blocks(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    await api.put(f"{BASE}/community_answer", json={"min": 100, "max": 300}, headers=ceo)
    limits = contract.parse_limits((await load_settings(db_session)).event_sweeps[contract.LIMITS_KEY])
    rule = contract.contract_for("draft", "community_answer")
    assert contract.length_warning(rule, "x" * 400, limits) == "Length 400 is above the 300 limit for Community answer"
    assert contract.length_warning(rule, "x" * 50, limits) == "Length 50 is below the 100 minimum for Community answer"
    assert contract.length_warning(rule, "x" * 200, limits) is None
