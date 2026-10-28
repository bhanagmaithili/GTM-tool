"""Fields & options: admins edit the options a field offers, within what the classic app still checks."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for


async def _admin(db_session):
    return token_for(await make_user(db_session, role="admin", name="Ada Admin"), "admin")


def _field(body, entity, field):
    return next(item for item in body if (item["entity"], item["field"]) == (entity, field))


async def test_every_field_is_listed_with_what_an_admin_may_change(api, db_session):
    rep = token_for(await make_user(db_session, role="sdr"), "sdr")

    body = (await api.get("/api/v2/settings/fields", headers=bearer(rep))).json()

    source = _field(body, "deal", "source")
    assert (source["title"], source["fixed"], source["customized"]) == ("Deal sources", False, False)
    assert source["options"] == source["defaults"]
    disposition = _field(body, "prospect", "call_disposition")
    assert disposition["fixed"] and [g["title"] for g in disposition["groups"]][:2] == ["Shown under", "Suggests the call outcome"]
    assert _field(body, "deal", "stage_rules")["section"] == "pipeline"


async def test_only_admins_change_fields(api, db_session):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    body = {"options": [{"value": "inbound", "label": "Inbound"}]}

    assert (await api.put("/api/v2/settings/fields/deal/source", json=body, headers=bearer(rep))).status_code == 403


async def test_an_admin_renames_reorders_and_adds_options_and_the_deal_pages_see_it(api, db_session):
    admin = await _admin(db_session)
    current = _field((await api.get("/api/v2/settings/fields", headers=bearer(admin))).json(), "deal", "source")["options"]
    renamed = [{**current[1], "label": "Outbound (SDR)"}, current[0], *current[2:], {"value": "", "label": "Trade show", "color": "teal"}]

    saved = (await api.put("/api/v2/settings/fields/deal/source", json={"options": renamed}, headers=bearer(admin))).json()

    assert [o["value"] for o in saved["options"]][:2] == ["outbound", "inbound"]
    assert saved["options"][-1] == {"value": "trade_show", "label": "Trade show", "color": "teal", "hint": None, "flags": {}, "items": None}
    assert saved["customized"] and saved["updated_by"]["name"] == "Ada Admin"
    deal_sources = (await api.get("/api/v2/deals/options", headers=bearer(admin))).json()["sources"]
    assert deal_sources[0]["label"] == "Outbound (SDR)" and deal_sources[-1]["value"] == "trade_show"

    reset = (await api.delete("/api/v2/settings/fields/deal/source", headers=bearer(admin))).json()
    assert not reset["customized"] and reset["options"] == reset["defaults"]


async def test_fields_the_classic_app_checks_keep_their_values(api, db_session):
    admin = await _admin(db_session)
    reasons = _field((await api.get("/api/v2/settings/fields", headers=bearer(admin))).json(), "deal", "close_reason")["options"]

    added = await api.put("/api/v2/settings/fields/deal/close_reason", json={"options": [*reasons, {"value": "", "label": "Merger"}]}, headers=bearer(admin))
    removed = await api.put("/api/v2/settings/fields/deal/close_reason", json={"options": reasons[1:]}, headers=bearer(admin))
    relabelled = await api.put("/api/v2/settings/fields/deal/close_reason", json={"options": [{**reasons[0], "label": "No budget"}, *reasons[1:]]}, headers=bearer(admin))

    assert (added.status_code, removed.status_code) == (422, 422)
    assert relabelled.status_code == 200 and relabelled.json()["options"][0]["label"] == "No budget"


async def test_flags_follow_their_groups_and_unlisted_flags_stay_put(api, db_session):
    admin = await _admin(db_session)
    listed = (await api.get("/api/v2/settings/fields", headers=bearer(admin))).json()
    dispositions = _field(listed, "prospect", "call_disposition")["options"]
    statuses = _field(listed, "account", "status")["options"]
    outcomes = _field(listed, "call", "outcome")["options"]

    both = [{**dispositions[0], "flags": {"positive": True, "negative": True}}, *dispositions[1:]]
    clash = await api.put("/api/v2/settings/fields/prospect/call_disposition", json={"options": both}, headers=bearer(admin))
    # Parks and needs-a-reason are the classic app's rules for account statuses: no group offers them.
    stripped = [{**status, "flags": {}} for status in statuses]
    kept = await api.put("/api/v2/settings/fields/account/status", json={"options": stripped}, headers=bearer(admin))
    two_defaults = [{**outcome, "flags": {"default": True}} for outcome in outcomes]
    defaults = await api.put("/api/v2/settings/fields/call/outcome", json={"options": two_defaults}, headers=bearer(admin))

    assert clash.status_code == 422 and "Shown under" in clash.json()["detail"]
    not_a_fit = next(option for option in kept.json()["options"] if option["value"] == "not_a_fit")
    assert not_a_fit["flags"] == {"parks": True, "requires_reason": True}
    assert defaults.status_code == 422
