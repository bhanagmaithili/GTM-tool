"""Editing the marketing channels safely: renames applied together, fresh keys for new channels, and no lost updates."""
from __future__ import annotations

from sqlalchemy import text

from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

FIELD = "/api/v2/settings/fields/deal/marketing_source"


async def _token(db_session, role="admin"):
    return bearer(token_for(await make_user(db_session, role=role), role))


async def _field(api, headers):
    body = (await api.get("/api/v2/settings/fields", headers=headers)).json()
    return next(item for item in body if (item["entity"], item["field"]) == ("deal", "marketing_source"))


def _with_items(options, value, items):
    return [{**option, "items": items} if option["value"] == value else option for option in options]


async def _save(api, headers, options, renames=(), version=None):
    body = {"options": options, "renames": list(renames), **({"version": version} if version else {})}
    return await api.put(FIELD, json=body, headers=headers)


async def _source(db_session, deal):
    return await db_session.scalar(text("SELECT marketing_source FROM deals WHERE id = :id"), {"id": deal})


async def test_renames_apply_together_so_two_options_never_merge(api, db_session):
    admin = await _token(db_session)
    account = await make_account(db_session, lead_origin="marketing")
    was_a = await make_deal(db_session, account, is_marketing_lead=True, marketing_source="linkedin_ads:A")
    was_c = await make_deal(db_session, account, name="C", is_marketing_lead=True, marketing_source="linkedin_ads:C")
    legacy = await make_deal(db_session, account, name="Z", is_marketing_lead=True, marketing_source="linkedin_ads:Z")
    current = (await _field(api, admin))["options"]
    assert (await _save(api, admin, _with_items(current, "linkedin_ads", ["A", "C"]))).status_code == 200

    # A becomes B and C takes A's old name: applied one after another, C's records would end up merged into B's.
    swapped = await _save(api, admin, _with_items(current, "linkedin_ads", ["B", "A"]), [
        {"value": "linkedin_ads", "before": "A", "after": "B"},
        {"value": "linkedin_ads", "before": "C", "after": "A"},
        {"value": "linkedin_ads", "before": "Z", "after": "B"},  # never one of its saved options: ignored
    ])  # fmt: skip

    assert swapped.status_code == 200, swapped.text
    assert (await _source(db_session, was_a), await _source(db_session, was_c)) == ("linkedin_ads:B", "linkedin_ads:A")
    assert await _source(db_session, legacy) == "linkedin_ads:Z"
    twice = await _save(api, admin, _with_items(current, "linkedin_ads", ["B", "D"]), [
        {"value": "linkedin_ads", "before": "B", "after": "D"}, {"value": "linkedin_ads", "before": "B", "after": "D"},
    ])  # fmt: skip
    assert twice.status_code == 422 and "renamed twice" in twice.json()["detail"]


async def test_renaming_an_option_then_adding_its_old_name_keeps_them_apart(api, db_session):
    admin = await _token(db_session)
    account = await make_account(db_session, lead_origin="marketing")
    deal = await make_deal(db_session, account, is_marketing_lead=True, marketing_source="linkedin_ads:Q4")
    current = (await _field(api, admin))["options"]
    await _save(api, admin, _with_items(current, "linkedin_ads", ["Q4"]))

    saved = await _save(api, admin, _with_items(current, "linkedin_ads", ["Q4 2026", "Q4"]), [{"value": "linkedin_ads", "before": "Q4", "after": "Q4 2026"}])

    assert saved.status_code == 200 and await _source(db_session, deal) == "linkedin_ads:Q4 2026"


async def test_a_new_channel_gets_a_fresh_key_from_its_name(api, db_session):
    sdr = await _token(db_session, "sdr")
    current = (await _field(api, sdr))["options"]
    added = (await _save(api, sdr, [{"value": "", "label": "Webinars", "items": ["Spring"]}, *current])).json()["options"]
    assert added[0]["value"] == "webinars"
    account = await make_account(db_session, lead_origin="marketing", marketing_channel="webinars:Spring")
    await _save(api, sdr, added[1:])  # removed: hidden, so its records keep their label

    again = (await _save(api, sdr, [{"value": "", "label": "Webinars"}, {"value": "Bad Key:x", "label": "Podcast"}, *added[1:]])).json()["options"]

    # Classic would pick webinars_2 too: the old key stays the removed channel's. A value a client sends for a new option is ignored.
    assert [option["value"] for option in again[:2]] == ["webinars_2", "podcast"]
    stored = await db_session.scalar(text("SELECT channel_options FROM workspace_settings WHERE id = 1"))
    assert {"value": "webinars", "label": "Webinars", "color": "gray", "hint": None, "items": ["Spring"], "hidden": True} in stored
    assert await db_session.scalar(text("SELECT marketing_channel FROM companies WHERE id = :id"), {"id": account}) == "webinars:Spring"


async def test_a_save_from_an_editor_opened_before_someone_elses_save_is_refused(api, db_session):
    sdr, admin = await _token(db_session, "sdr"), await _token(db_session)
    opened = await _field(api, sdr)
    added = await _save(api, admin, _with_items(opened["options"], "linkedin_ads", ["Q1"]), version=opened["version"])
    assert added.status_code == 200 and added.json()["version"] != opened["version"]

    # The SDR's tab still shows the old list: saving an unrelated change would silently drop Q1.
    relabelled = [{**option, "label": "Google Ads (Search)"} if option["value"] == "google_ads" else option for option in opened["options"]]
    stale = await _save(api, sdr, relabelled, version=opened["version"])

    assert stale.status_code == 409 and "changed since you opened" in stale.json()["detail"]
    now = await _field(api, sdr)
    assert next(o for o in now["options"] if o["value"] == "linkedin_ads")["items"] == ["Q1"]
    assert now["version"] == added.json()["version"]
    fresh = _with_items(relabelled, "linkedin_ads", ["Q1"])
    assert (await _save(api, sdr, fresh, version=now["version"])).status_code == 200
