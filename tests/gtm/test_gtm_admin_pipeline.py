"""Pipeline settings: stages and what's keyed by them, read and saved together."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text

from gtm.modules.admin.pipeline import HEX
from gtm.modules.deals.stages import tag_color
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


async def _admin(db_session):
    return token_for(await make_user(db_session, role="admin", name="Ada Admin"), "admin")


def _stage(body, stage_id):
    return next(stage for stage in body["stages"] if stage["id"] == stage_id)


def test_every_colour_an_admin_picks_shows_as_that_colour():
    assert {name: tag_color(shade) for name, shade in HEX.items()} == {name: name for name in HEX}


async def test_stages_come_with_their_funnel_step_limits_odds_rules_and_deals(api, db_session):
    rep = token_for(await make_user(db_session, role="sdr"), "sdr")
    account = await make_account(db_session)
    await make_deal(db_session, account, stage="poc_wip")

    body = (await api.get("/api/v2/settings/pipeline", headers=bearer(rep))).json()

    poc = _stage(body, "poc_wip")
    assert (poc["funnel"], poc["stall_days"], poc["probability"], poc["deals"]) == ("mofu", 14, 0.3, 1)
    assert poc["rules"] == {"shows_close_date": True, "requires_value": True, "gate_champion_validated": True, "gate_economic_buyer_validated": True, "gate_decision_criteria_validated": True}
    assert _stage(body, "backlog")["built_in"] and _stage(body, "closed_lost")["stall_days"] is None
    assert "MEDDPICC: Economic Buyer" in [group["title"] for group in body["rule_groups"]]


async def test_only_admins_change_the_pipeline(api, db_session):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    stages = (await api.get("/api/v2/settings/pipeline", headers=bearer(rep))).json()["stages"]

    assert (await api.put("/api/v2/settings/pipeline", json={"stages": stages}, headers=bearer(rep))).status_code == 403


async def test_an_admin_adds_a_stage_with_everything_it_needs_in_one_save(api, db_session):
    admin = await _admin(db_session)
    stages = (await api.get("/api/v2/settings/pipeline", headers=bearer(admin))).json()["stages"]
    at = next(i for i, stage in enumerate(stages) if stage["id"] == "poc_done") + 1
    new = {"id": None, "label": "Security review", "group": "active", "color": "teal", "funnel": "mofu", "stall_days": 9, "probability": 0.4,
           "rules": {"shows_close_date": True, "gate_paper_process": True}}  # fmt: skip
    renamed = [{**stage, "label": "Discovery done"} if stage["id"] == "demo_done" else stage for stage in stages]

    saved = (await api.put("/api/v2/settings/pipeline", json={"stages": [*renamed[:at], new, *renamed[at:]]}, headers=bearer(admin))).json()

    added = _stage(saved, "security_review")
    assert [stage["id"] for stage in saved["stages"]][at] == "security_review"
    assert (added["color"], added["funnel"], added["stall_days"], added["probability"]) == ("teal", "mofu", 9, 0.4)
    assert added["rules"] == {"shows_close_date": True, "gate_paper_process": True}
    assert _stage(saved, "demo_done")["label"] == "Discovery done"
    options = (await api.get("/api/v2/deals/options", headers=bearer(admin))).json()
    assert {"id": "security_review", "probability": 0.4, "stall_days": 9}.items() <= next(s for s in options["stages"] if s["id"] == "security_review").items()
    assert {"value": "security_review", "flags": {"shows_close_date": True, "gate_paper_process": True}}.items() <= next(
        rule for rule in options["stage_rules"] if rule["value"] == "security_review"
    ).items()
    row = (await db_session.execute(text("SELECT deal_stage_settings, deal_funnel_config FROM workspace_settings WHERE id = 1"))).one()
    assert {"id": "security_review", "label": "Security review", "group": "active", "color": HEX["teal"]} in row.deal_stage_settings
    assert "security_review" in row.deal_funnel_config["active"] and "security_review" not in row.deal_funnel_config["inactive"]


async def test_a_stage_holding_deals_cannot_be_removed_even_from_trash(api, db_session):
    admin = await _admin(db_session)
    account = await make_account(db_session)
    await make_deal(db_session, account, stage="cold", deleted_at=datetime.now(timezone.utc).replace(tzinfo=None))
    stages = (await api.get("/api/v2/settings/pipeline", headers=bearer(admin))).json()["stages"]

    refused = await api.put("/api/v2/settings/pipeline", json={"stages": [s for s in stages if s["id"] != "cold"]}, headers=bearer(admin))
    backlog = await api.put("/api/v2/settings/pipeline", json={"stages": [s for s in stages if s["id"] != "backlog"]}, headers=bearer(admin))
    emptied = await api.put("/api/v2/settings/pipeline", json={"stages": [s for s in stages if s["id"] != "nurture"]}, headers=bearer(admin))

    assert refused.status_code == 409 and "1 in Trash" in refused.json()["detail"]
    assert backlog.status_code == 422
    assert emptied.status_code == 200 and "nurture" not in [stage["id"] for stage in emptied.json()["stages"]]


async def test_rules_follow_the_rule_groups(api, db_session):
    admin = await _admin(db_session)
    stages = (await api.get("/api/v2/settings/pipeline", headers=bearer(admin))).json()["stages"]
    both = [{**stage, "rules": {"requires_close_reason": True, "asks_close_reason": True}} if stage["id"] == "churned" else stage for stage in stages]
    twice = [{**stage, "rules": {**stage["rules"], "starts_converted_prospects": True}} if stage["id"] == "demo_done" else stage for stage in stages]

    assert (await api.put("/api/v2/settings/pipeline", json={"stages": both}, headers=bearer(admin))).status_code == 422
    assert (await api.put("/api/v2/settings/pipeline", json={"stages": twice}, headers=bearer(admin))).status_code == 422
