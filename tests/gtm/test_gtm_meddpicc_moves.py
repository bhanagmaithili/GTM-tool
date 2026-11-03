"""MEDDPICC levels for moving deals (MEDDPICC levels and stage rules, 2 Nov 2026): what each stage asks, the check on every
move, asking the Head of Sales, and Beacon AI's read of the notes, which never sets a level."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select, text

from app.api.v1.endpoints import deals as classic
from app.core.exceptions import ValidationError
from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.vocabulary import STAGE_RULES
from gtm.modules.meddpicc import readiness
from gtm.modules.meddpicc.models import StageRequestRecord
from gtm.platform.picklists import registered
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

NOW = utc_now_naive()
GATES = readiness.Gates(
    rules={option.value: option.flags for option in STAGE_RULES},
    order=["reprospect", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review"],
    closed=frozenset({"closed_won", "closed_lost", "cold", "nurture"}),
    labels={"demo_done": "Demo Done", "qualified_lead": "Qualified Lead", "poc_agreed": "POC Agreed", "poc_wip": "POC WIP", "cold": "Cold"},
)


def stamp(**delta: float) -> str:
    return (NOW - timedelta(**delta)).isoformat()


def written(levels: dict[str, int], *, read: dict[str, int] | None = None, read_ago: float = 1, noted_ago: float = 5) -> dict[str, Any]:
    """A deal's qualification: the AE's levels and notes, and Beacon AI's read (hours ago) saying what the notes back."""
    out: dict[str, Any] = {"meddpicc": levels, "meddpicc_details": {key: {"notes": f"What shows {key}", "updated_at": stamp(hours=noted_ago)} for key in levels}}
    if read is not None:
        out["meddpicc_evidence"] = {"read_at": stamp(hours=read_ago), "key": "k", "items": {key: {"supports": level, "why": f"The call shows {key}", "sources": ["Call, 2026-10-30"]} for key, level in read.items()}}
    return out


# ── What a stage asks ────────────────────────────────────────────────────────


def test_stages_add_up_each_item_at_the_highest_level_any_of_them_asks():
    assert readiness.needs(GATES, "demo_done") == {"identify_pain": 1}
    assert readiness.needs(GATES, "poc_wip") == {
        "metrics": 2, "economic_buyer": 2, "decision_criteria": 2, "identify_pain": 2, "champion": 2, "competition": 1, "compelling_event": 3, "budget": 2,
    }  # fmt: skip
    assert readiness.needs(GATES, "commercial_negotiation")["economic_buyer"] == 3 and readiness.needs(GATES, "poc_done")["budget"] == 3


def test_moving_back_into_a_closed_stage_or_nowhere_asks_nothing():
    assert readiness.exempt(GATES, "poc_wip", "qualified_lead") and readiness.exempt(GATES, "poc_wip", "cold") and readiness.exempt(GATES, "poc_wip", "poc_wip")
    assert not readiness.exempt(GATES, "demo_done", "qualified_lead") and not readiness.exempt(GATES, "cold", "qualified_lead")
    assert readiness.shortfalls({}, GATES, "poc_wip", "cold") == []


def test_a_partner_deal_is_never_held_by_the_sales_meddpicc_levels():
    """Partnerships (46) has its own stages; the sales levels ask nothing of a move between them, or of a deal sitting in one."""
    assert not any(flag.startswith("gate_") for rule in partner_stages.STAGE_RULES for flag in rule["flags"])  # type: ignore[attr-defined]
    stages = [row["id"] for row in partner_stages.DEFAULT_STAGES] + [str(rule["value"]) for rule in partner_stages.STAGE_RULES]
    for to_stage in stages:
        assert readiness.shortfalls({}, GATES, partner_stages.FIRST_STAGE, to_stage) == []
        assert readiness.pending({}, GATES, to_stage) == []


def test_an_item_passes_only_when_the_aes_level_and_the_notes_both_reach_it():
    wanted = {"identify_pain": 2, "competition": 1}
    [pain, competition] = readiness.check(written({"identify_pain": 1, "competition": 1}, read={"identify_pain": 2, "competition": 1}), wanted)
    assert (pain.state, competition.state) == ("level", "ok") and pain.problem() == "Identified Pain: Validated needed, you have Identified"
    [pain, _] = readiness.check(written({"identify_pain": 2, "competition": 1}, read={"identify_pain": 1, "competition": 1}), wanted)
    assert pain.state == "notes" and pain.problem() == "Identified Pain: Validated needed, the notes back Identified"
    assert all(item.ok for item in readiness.check(written({"identify_pain": 3, "competition": 1}, read={"identify_pain": 2, "competition": 2}), wanted))
    # Nobody's read the notes yet, or the AE wrote more since the read: they're read again before it counts.
    assert {item.state for item in readiness.check(written({"identify_pain": 2, "competition": 1}), wanted)} == {"unread"}
    after = readiness.check(written({"identify_pain": 2, "competition": 1}, read={"identify_pain": 2, "competition": 1}, read_ago=6, noted_ago=2), wanted)
    assert {item.state for item in after} == {"unread"}


def test_only_open_deals_after_demo_scheduled_are_pending():
    assert readiness.pending({}, GATES, "demo_scheduled") == [] and readiness.pending({}, GATES, "closed_won") == [] and readiness.pending({}, GATES, "reprospect") == []
    assert [item.key for item in readiness.pending({}, GATES, "demo_done")] == ["identify_pain"]


def test_settings_offer_a_level_per_item_where_the_old_ticks_were():
    groups = {group.title: group for group in registered()[("deal", "stage_rules")].groups}
    assert "MEDDPICC evidence to enter" not in groups
    champion = groups["MEDDPICC: Champion"]
    assert champion.single and champion.none == "Not asked" and list(champion.flags.values()) == ["Identified", "Validated", "Confirmed"]
    assert {"MEDDPICC: Compelling Event", "MEDDPICC: Budget"} <= set(groups)
    # The old tick is Identified, so a workspace's saved rules keep their meaning.
    assert readiness.level_asked({"gate_champion": True}, "champion") == 1 and readiness.level_asked({"gate_champion_confirmed": True}, "champion") == 3


# ── The move ─────────────────────────────────────────────────────────────────


async def move(session, user_id, deal_id, role: str = "ae", **fields: Any):
    user = SimpleNamespace(id=user_id, name="Ada", email="ada@beacon.li", role=role, is_admin=role in ("admin", "sales_head", "ceo"))
    return await classic.move_stage(deal_id, classic.DealStageMoveRequest(**fields), session, user, MagicMock())


async def fresh(session, deal_id) -> DealRecord:
    return await session.get(DealRecord, deal_id, populate_existing=True)


async def scene(session, *, stage: str = "demo_done", qualification: dict[str, Any] | None = None, domain: str = "acme.example"):
    ae, head = await make_user(session, role="ae", name="Ada"), await make_user(session, role="sales_head", name="John")
    account = await make_account(session, name="Acme", domain=domain, assigned_to_id=ae)
    deal = await make_deal(session, account, stage=stage, assigned_to_id=ae, stage_entered_at=NOW - timedelta(days=9), qualification=qualification or {})
    return ae, head, deal


async def bells(session, user_id, kind: str) -> list[Any]:
    return list((await session.execute(text("SELECT title, body, action_payload, dismissed_at FROM notifications WHERE user_id = :u AND type = :k ORDER BY created_at"), {"u": user_id, "k": kind})).all())


async def test_a_move_short_of_what_its_stage_asks_is_refused_and_says_what_is_missing(db_session):
    ae, _, deal = await scene(db_session, qualification=written({"identify_pain": 1}, read={"identify_pain": 2}))
    with pytest.raises(ValidationError) as refused:
        await move(db_session, ae, deal, stage="qualified_lead")
    assert str(refused.value.message) == (
        "QUALIFIED LEAD needs more MEDDPICC first: Identified Pain: Validated needed, you have Identified; Competition: Identified needed, you have Not started. Update it, or ask the Head of Sales."
    )
    assert (await fresh(db_session, deal)).stage == "demo_done"


async def test_it_moves_once_the_levels_and_the_notes_get_there_and_backward_or_closed_moves_never_ask(db_session):
    ae, _, deal = await scene(db_session, qualification=written({"identify_pain": 2, "competition": 1}, read={"identify_pain": 2, "competition": 1}))
    await move(db_session, ae, deal, stage="qualified_lead")
    assert (await fresh(db_session, deal)).stage == "qualified_lead"
    await move(db_session, ae, deal, stage="demo_done")
    _, _, short = await scene(db_session, stage="poc_wip", domain="initech.example")
    await move(db_session, ae, short, stage="closed_lost", reason="timing", stage_note={"note": "They went with a rival after the pricing call.", "reason_category": "timing", "keep_watching": "no"})
    assert (await fresh(db_session, deal)).stage == "demo_done" and (await fresh(db_session, short)).stage == "closed_lost"


async def test_a_bulk_move_stops_when_one_deal_is_short_and_names_it(db_session):
    ae, _, ready = await scene(db_session, qualification=written({"identify_pain": 2, "competition": 1}, read={"identify_pain": 2, "competition": 1}))
    account = await make_account(db_session, name="Globex", domain="globex.example")
    behind = await make_deal(db_session, account, name="Globex - Beacon", stage="demo_done", assigned_to_id=ae)
    user = SimpleNamespace(id=ae, name="Ada", email="ada@beacon.li", role="ae", is_admin=False)
    with pytest.raises(ValidationError) as refused:
        await classic.bulk_update_deals(classic.BulkDealUpdate(deal_ids=[ready, behind], stage="qualified_lead"), db_session, user, MagicMock())
    assert "1 of these" in str(refused.value.message) and "Globex - Beacon" in str(refused.value.message)
    assert (await fresh(db_session, ready)).stage == "demo_done"


async def test_the_qualified_decision_is_held_to_the_same_rule(api, db_session):
    ae, _, deal = await scene(db_session)
    response = await api.post(f"/api/v2/deal-cycle/deals/{deal}/qualified", json={"qualified": True}, headers=bearer(token_for(ae, "ae")))
    assert response.status_code == 422 and "needs more MEDDPICC first: Identified Pain: Validated needed" in response.json()["detail"]


async def test_accepting_a_suggested_move_is_held_to_the_same_rule(db_session):
    from app.services.tasks import _meddpicc_allows

    _, _, deal_id = await scene(db_session)
    deal = await fresh(db_session, deal_id)
    with pytest.raises(ValidationError, match="needs more MEDDPICC first: Identified Pain: Validated needed"):
        await _meddpicc_allows(db_session, deal, "qualified_lead")
    await _meddpicc_allows(db_session, deal, "closed_lost")  # closing asks nothing


# ── Asking the Head of Sales ─────────────────────────────────────────────────


async def test_an_ae_asks_the_head_of_sales_who_approves_and_the_deal_moves_with_who_let_it(api, db_session):
    ae, head, deal = await scene(db_session, qualification=written({"identify_pain": 1}, read={"identify_pain": 1}))
    readiness_view = (await api.get(f"/api/v2/deals/{deal}/readiness", params={"stage": "qualified_lead"}, headers=bearer(token_for(ae, "ae")))).json()
    assert readiness_view["ready"] is False and readiness_view["can_ask"] is True and readiness_view["can_move_anyway"] is False
    assert [(item["key"], item["state"]) for item in readiness_view["items"]] == [("identify_pain", "level"), ("competition", "level")]

    asked = await api.post(f"/api/v2/deals/{deal}/stage-requests", json={"to_stage": "qualified_lead", "reason": "Their CFO joins Friday to talk budget."}, headers=bearer(token_for(ae, "ae")))
    assert asked.status_code == 200 and asked.json()["status"] == "waiting" and asked.json()["missing"][0].startswith("Identified Pain")
    [told] = await bells(db_session, head, "meddpicc_request")
    assert told.title == "Ada asks to move Acme - Beacon to QUALIFIED LEAD" and "Their CFO joins Friday" in told.body
    again = await api.post(f"/api/v2/deals/{deal}/stage-requests", json={"to_stage": "qualified_lead", "reason": "Asking a second time, just in case."}, headers=bearer(token_for(ae, "ae")))
    assert again.status_code == 422

    view = (await api.get(f"/api/v2/deals/{deal}/readiness", headers=bearer(token_for(head, "sales_head")))).json()
    assert view["request"]["reason"] == "Their CFO joins Friday to talk budget." and view["can_approve"] is True
    with pytest.raises(ValidationError):  # an AE can't let their own move through
        await move(db_session, ae, deal, stage="qualified_lead", meddpicc_request_id=asked.json()["id"])
    await move(db_session, head, deal, role="sales_head", stage="qualified_lead", meddpicc_request_id=asked.json()["id"], meddpicc_note="Fine, get the CFO's numbers.")
    assert (await fresh(db_session, deal)).stage == "qualified_lead"
    row = await db_session.get(StageRequestRecord, asked.json()["id"], populate_existing=True)
    assert (row.status, row.decided_by_id, row.decision_note) == ("approved", head, "Fine, get the CFO's numbers.")
    [answer] = await bells(db_session, ae, "meddpicc_request_answered")
    assert answer.title == "John approved moving Acme - Beacon to QUALIFIED LEAD" and "Still to catch up" in answer.body
    assert (await bells(db_session, head, "meddpicc_request"))[0].dismissed_at is not None
    # The gap is still there, so the deal is still pending.
    assert readiness.pending((await fresh(db_session, deal)).qualification, await readiness.load(db_session), "qualified_lead")


async def test_the_head_of_sales_declines_with_what_to_do_first_and_the_ae_can_withdraw(api, db_session):
    ae, head, deal = await scene(db_session)
    asked = (await api.post(f"/api/v2/deals/{deal}/stage-requests", json={"to_stage": "qualified_lead", "reason": "The demo went really well with them."}, headers=bearer(token_for(ae, "ae")))).json()
    assert (await api.post(f"/api/v2/stage-requests/{asked['id']}/decline", json={"note": "Not yet, sorry."}, headers=bearer(token_for(ae, "ae")))).status_code == 403
    declined = await api.post(f"/api/v2/stage-requests/{asked['id']}/decline", json={"note": "Get the pain in their words first."}, headers=bearer(token_for(head, "sales_head")))
    assert declined.json()["status"] == "declined" and (await fresh(db_session, deal)).stage == "demo_done"
    [answer] = await bells(db_session, ae, "meddpicc_request_answered")
    assert answer.title == "John declined moving Acme - Beacon to QUALIFIED LEAD" and answer.body.startswith("Get the pain in their words first.")

    someone_else = await make_user(db_session, role="ae", name="Bea")
    assert (await api.post(f"/api/v2/deals/{deal}/stage-requests", json={"to_stage": "qualified_lead", "reason": "Asking for a deal that isn't mine."}, headers=bearer(token_for(someone_else, "ae")))).status_code == 403
    second = (await api.post(f"/api/v2/deals/{deal}/stage-requests", json={"to_stage": "qualified_lead", "reason": "Their VP described the pain on Monday."}, headers=bearer(token_for(ae, "ae")))).json()
    assert (await api.post(f"/api/v2/stage-requests/{second['id']}/withdraw", headers=bearer(token_for(ae, "ae")))).json()["status"] == "withdrawn"


async def test_the_head_of_sales_and_admins_move_anyway_with_a_reason_and_dont_ask_themselves(api, db_session):
    _, head, deal = await scene(db_session)
    assert (await api.post(f"/api/v2/deals/{deal}/stage-requests", json={"to_stage": "qualified_lead", "reason": "Asking myself for some reason."}, headers=bearer(token_for(head, "sales_head")))).status_code == 422
    with pytest.raises(ValidationError):
        await move(db_session, head, deal, role="sales_head", stage="qualified_lead", move_anyway_reason="short")
    await move(db_session, head, deal, role="sales_head", stage="qualified_lead", move_anyway_reason="Signed off with their CFO on today's call.")
    [row] = (await db_session.scalars(select(StageRequestRecord).where(StageRequestRecord.deal_id == deal))).all()
    assert (row.status, row.requested_by_id, row.reason) == ("moved_anyway", head, "Signed off with their CFO on today's call.") and (await fresh(db_session, deal)).stage == "qualified_lead"
    ae, _, other = await scene(db_session, domain="initech.example")
    with pytest.raises(ValidationError):
        await move(db_session, ae, other, stage="qualified_lead", move_anyway_reason="An AE trying to skip the rule.")


# ── The board ────────────────────────────────────────────────────────────────


async def test_pipeline_filters_pending_deals_and_ones_waiting_on_the_head_of_sales(api, db_session):
    ae, _, behind = await scene(db_session)
    account = await make_account(db_session, name="Globex", domain="globex.example")
    caught_up = await make_deal(db_session, account, name="Globex - Beacon", stage="demo_done", assigned_to_id=ae, qualification=written({"identify_pain": 1}, read={"identify_pain": 1}))
    await api.post(f"/api/v2/deals/{behind}/stage-requests", json={"to_stage": "qualified_lead", "reason": "Their CFO joins Friday to talk budget."}, headers=bearer(token_for(ae, "ae")))
    headers = bearer(token_for(ae, "ae"))
    pending = (await api.get("/api/v2/deals", params={"meddpicc_pending": "true"}, headers=headers)).json()["items"]
    assert [item["id"] for item in pending] == [str(behind)] and pending[0]["meddpicc_pending"] == ["Identified Pain: Identified needed, you have Not started"]
    waiting = (await api.get("/api/v2/deals", params={"waiting_on_head_of_sales": "true"}, headers=headers)).json()["items"]
    assert [item["id"] for item in waiting] == [str(behind)] and waiting[0]["waiting_on_head_of_sales"] is True
    everything = {item["id"]: item for item in (await api.get("/api/v2/deals", headers=headers)).json()["items"]}
    assert everything[str(caught_up)]["meddpicc_pending"] == []


async def test_the_deal_shows_compelling_event_and_budget_outside_the_score_with_the_notes_read(api, db_session):
    ae, _, deal = await scene(db_session, stage="poc_agreed", qualification=written({"budget": 2, "metrics": 2}, read={"budget": 1, "metrics": 2}))
    body = (await api.get(f"/api/v2/deals/{deal}", headers=bearer(token_for(ae, "ae")))).json()
    dimensions = {d["key"]: d for d in body["meddpicc"]["dimensions"]}
    assert list(dimensions)[-2:] == ["compelling_event", "budget"] and dimensions["budget"]["scored"] is False and dimensions["metrics"]["scored"] is True
    assert (dimensions["budget"]["supports"], dimensions["budget"]["supports_sources"]) == (1, ["Call, 2026-10-30"])
    # The score is still out of the eight, with Budget's level left out.
    assert body["meddpicc"]["score"] == round(2 / 24 * 100)
    options = (await api.get("/api/v2/deals/options", headers=bearer(token_for(ae, "ae")))).json()
    meaning = {o["value"]: o["hint"] for o in options["meddpicc_definitions"]}
    assert meaning["metrics:1"].endswith("No specific numbers provided.") and len(meaning) == 30


def _migration_236():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "236_meddpicc_levels.py"
    spec = importlib.util.spec_from_file_location("migration_236", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


async def test_the_migration_gives_saved_rules_the_approved_levels_and_leaves_everything_else(db_session):
    import json

    migration = _migration_236()
    saved = [
        {"value": "demo_done", "label": "DEMO DONE", "flags": {}},
        {"value": "poc_wip", "label": "POC WIP", "flags": {"gate_economic_buyer": True, "gate_decision_criteria": True, "requires_value": True, "shows_close_date": True}},
        {"value": "new_stage_18", "label": "Marketing Lead (MQL)", "flags": {}},
        {"value": "closed_lost", "label": "CLOSED LOST", "flags": {"needs_note": True, "requires_close_reason": True}},
    ]
    await db_session.execute(text("DELETE FROM picklists WHERE entity = 'deal' AND field = 'stage_rules'"))
    await db_session.execute(text("INSERT INTO picklists (entity, field, options, updated_at) VALUES ('deal', 'stage_rules', CAST(:o AS jsonb), now())"), {"o": json.dumps(saved)})

    async def rules() -> dict[str, dict[str, bool]]:
        stored = await db_session.scalar(text("SELECT options FROM picklists WHERE entity = 'deal' AND field = 'stage_rules'"))
        return {option["value"]: option["flags"] for option in stored}

    up = lambda stage: {f"gate_{item}{migration._SUFFIX[level]}": True for item, level in migration._LEVELS[stage].items()}  # noqa: E731
    await db_session.run_sync(lambda sync: migration._set_rules(sync.connection(), up))
    after = await rules()
    assert after["poc_wip"] == {"gate_champion_validated": True, "gate_economic_buyer_validated": True, "gate_decision_criteria_validated": True, "requires_value": True, "shows_close_date": True}
    assert after["demo_done"] == {"gate_identify_pain": True} and after["new_stage_18"] == {} and after["closed_lost"] == saved[3]["flags"]
    gates = await readiness.load(db_session)
    assert {key: level for key, level in readiness.needs(gates, "poc_wip").items() if key in ("champion", "economic_buyer", "identify_pain")} == {"champion": 2, "economic_buyer": 2, "identify_pain": 1}

    down = lambda stage: {f"gate_{item}": True for item in migration._BEFORE.get(stage, ())}  # noqa: E731
    await db_session.run_sync(lambda sync: migration._set_rules(sync.connection(), down))
    assert (await rules())["poc_wip"] == saved[1]["flags"] and (await rules())["demo_done"] == {}
