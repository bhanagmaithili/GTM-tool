"""Marketing channels: one list with each channel's own options, kept in the column the legacy app checks new leads against."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.deals.filters import marketing_parts
from gtm.modules.intake.service import serialize_channel
from gtm.platform.picklists import PicklistOption
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for

FIELD = "/api/v2/settings/fields/deal/marketing_source"


async def _admin(db_session):
    user = await make_user(db_session, role="admin", name="Ada Admin")
    return user, token_for(user, "admin")


async def _channels(api, token):
    body = (await api.get("/api/v2/settings/fields", headers=bearer(token))).json()
    return next(item for item in body if (item["entity"], item["field"]) == ("deal", "marketing_source"))


def _with_items(options, value, items):
    return [{**option, "items": items} if option["value"] == value else option for option in options]


async def test_the_built_in_channels_offer_options_except_events_and_other(api, db_session):
    rep = token_for(await make_user(db_session, role="sdr"), "sdr")

    field = await _channels(api, rep)

    assert (field["title"], field["items"], field["locked"], field["customized"]) == ("Marketing channels", "Options", ["other", "events"], False)
    items = {option["value"]: option["items"] for option in field["options"]}
    assert items["linkedin_ads"] == [] and items["events"] is None and items["other"] is None


async def test_an_admin_gives_channels_options_and_the_legacy_checks_agree(api, db_session):
    _, admin = await _admin(db_session)
    current = (await _channels(api, admin))["options"]
    edited = [option for option in _with_items(current, "linkedin_ads", ["Q4 Lead Gen", "  Webinar   retargeting "]) if option["value"] != "bing_ads"]
    edited.insert(0, {"value": "", "label": "Podcast", "items": ["Episode 12"]})

    saved = await api.put(FIELD, json={"options": edited}, headers=bearer(admin))

    assert saved.status_code == 200, saved.text
    options = saved.json()["options"]
    assert options[0] == {"value": "podcast", "label": "Podcast", "color": "gray", "hint": None, "flags": {}, "items": ["Episode 12"]}
    assert next(o for o in options if o["value"] == "linkedin_ads")["items"] == ["Q4 Lead Gen", "Webinar retargeting"]
    assert saved.json()["customized"] and "bing_ads" not in {o["value"] for o in options}
    # The deal pages and the lead inbox offer the same list.
    deal_sources = (await api.get("/api/v2/deals/options", headers=bearer(admin))).json()["marketing_sources"]
    assert deal_sources == options == (await api.get("/api/v2/intake/sources", headers=bearer(admin))).json()

    stored = await db_session.scalar(text("SELECT channel_options FROM workspace_settings WHERE id = 1"))
    assert {"value": "bing_ads", "label": "Bing Ads", "color": "gray", "hint": None, "items": [], "hidden": True} in stored
    from app.services.marketing_origin import channel_label, current_channel_options, is_complete_channel, label_map

    legacy = await current_channel_options(db_session)
    assert is_complete_channel("linkedin_ads", legacy) is False  # it has options now: pick one
    assert is_complete_channel("linkedin_ads:Q4 Lead Gen", legacy) and is_complete_channel("podcast:Episode 12", legacy)
    assert is_complete_channel("google_ads", legacy)  # no options yet: the channel is enough
    assert channel_label("podcast:Episode 12", label_map(legacy)) == "Podcast — Episode 12"
    assert channel_label("bing_ads", label_map(legacy)) == "Bing Ads"  # removed, but older records still read right


async def test_renaming_an_option_moves_every_record_that_uses_it(api, db_session):
    admin_id, admin = await _admin(db_session)
    account = await make_account(db_session, lead_origin="marketing", marketing_channel="linkedin_ads:Q4 Lead Gen")
    person = await make_prospect(db_session, account, lead_origin="marketing", marketing_channel="linkedin_ads:Q4 Lead Gen")
    deal = await make_deal(db_session, account, is_marketing_lead=True, marketing_source="linkedin_ads:Q4 Lead Gen")
    untouched = await make_deal(db_session, account, name="Other", is_marketing_lead=True, marketing_source="linkedin_ads:Webinar")
    current = (await _channels(api, admin))["options"]
    await api.put(FIELD, json={"options": _with_items(current, "linkedin_ads", ["Q4 Lead Gen", "Webinar"])}, headers=bearer(admin))

    renamed = _with_items(current, "linkedin_ads", ["Q4 2026 Lead Gen", "Webinar"])
    rename = {"value": "linkedin_ads", "before": "Q4 Lead Gen", "after": "Q4 2026 Lead Gen"}
    saved = await api.put(FIELD, json={"options": renamed, "renames": [rename]}, headers=bearer(admin))

    assert saved.status_code == 200, saved.text

    async def value(sql, row):
        return await db_session.scalar(text(sql), {"id": row})

    assert await value("SELECT marketing_channel FROM companies WHERE id = :id", account) == "linkedin_ads:Q4 2026 Lead Gen"
    assert await value("SELECT marketing_channel FROM contacts WHERE id = :id", person) == "linkedin_ads:Q4 2026 Lead Gen"
    assert await value("SELECT marketing_source FROM deals WHERE id = :id", deal) == "linkedin_ads:Q4 2026 Lead Gen"
    assert await value("SELECT marketing_source FROM deals WHERE id = :id", untouched) == "linkedin_ads:Webinar"
    actor = await value("SELECT actor_id FROM audit_log WHERE table_name = 'deals' AND row_id = :id AND action = 'update' ORDER BY id DESC LIMIT 1", deal)
    assert actor == admin_id
    # Filtering the board by the channel still finds the deal, whichever option it carries.
    board = (await api.get(f"/api/v2/deals?tz=UTC&account_id={account}&marketing=linkedin_ads", headers=bearer(admin))).json()
    assert {item["id"] for item in board["items"]} == {str(deal), str(untouched)}


async def test_events_and_other_stay_take_no_options_and_choices_are_checked(api, db_session):
    _, admin = await _admin(db_session)
    current = (await _channels(api, admin))["options"]

    without_events = await api.put(FIELD, json={"options": [o for o in current if o["value"] != "events"]}, headers=bearer(admin))
    twice = await api.put(FIELD, json={"options": _with_items(current, "meta_ads", ["Retargeting", "retargeting"])}, headers=bearer(admin))
    on_other = await api.put(FIELD, json={"options": _with_items(_with_items(current, "other", ["Nope"]), "g2_ads", ["Category page"])}, headers=bearer(admin))
    # A client that doesn't send choices leaves them as they are.
    left_out = await api.put(FIELD, json={"options": [{k: v for k, v in o.items() if k != "items"} for o in on_other.json()["options"]]}, headers=bearer(admin))

    assert without_events.status_code == 422 and "Events" in without_events.json()["detail"]
    assert twice.status_code == 422 and "twice" in twice.json()["detail"]
    other = next(o for o in on_other.json()["options"] if o["value"] == "other")
    assert other["items"] is None and other["flags"] == {"needs_detail": True}
    assert next(o for o in left_out.json()["options"] if o["value"] == "g2_ads")["items"] == ["Category page"]

    reset = (await api.delete(FIELD, headers=bearer(admin))).json()
    assert not reset["customized"] and reset["options"] == reset["defaults"]
    assert await db_session.scalar(text("SELECT channel_options IS NULL FROM workspace_settings WHERE id = 1"))


async def test_a_list_the_legacy_app_saved_reads_the_same_here(api, db_session):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    legacy = [
        {"value": "podcast", "label": "Podcast", "items": ["Episode 12"]},
        {"value": "google_ads", "label": "Google Ads (Paid)", "items": []},
        {"value": "other", "label": "Other"},
        {"value": "events", "label": "Events"},
        {"value": "reddit_ads", "label": "Reddit Ads", "items": [], "hidden": True},
    ]
    await db_session.execute(text("UPDATE workspace_settings SET channel_options = CAST(:v AS json) WHERE id = 1"), {"v": json.dumps(legacy)})
    account = await make_account(db_session, name="Pod Co", lead_origin="marketing", marketing_channel="podcast:Episode 12")
    await make_account(db_session, name="Old Co", lead_origin="marketing", marketing_channel="reddit_ads")

    sources = (await api.get("/api/v2/deals/options", headers=bearer(rep))).json()["marketing_sources"]
    summary = (await api.get("/api/v2/marketing/summary", params={"days": 0}, headers=bearer(rep))).json()

    assert [(o["value"], o["label"], o["items"]) for o in sources] == [
        ("podcast", "Podcast", ["Episode 12"]), ("google_ads", "Google Ads (Paid)", []), ("other", "Other", None), ("events", "Events", None),
    ]  # fmt: skip
    labels = {row["value"]: row["label"] for row in summary["channels"]}
    assert labels["podcast:Episode 12"] == "Podcast · Episode 12" and labels["reddit_ads"] == "Reddit Ads"
    assert account


def test_a_channel_and_its_option_are_read_and_written_the_same_everywhere():
    options = [
        PicklistOption(value="linkedin_ads", label="LinkedIn Ads", items=["Q4 Lead Gen"]),
        PicklistOption(value="google_ads", label="Google Ads", items=[]),
        PicklistOption(value="other", label="Other", flags={"needs_detail": True}),
        PicklistOption(value="events", label="Events", flags={"needs_event": True}),
    ]

    assert marketing_parts("linkedin_ads:Q4 Lead Gen") == ("linkedin_ads", "Q4 Lead Gen")
    assert marketing_parts("events:CS Summit, London") == ("events", "CS Summit, London")
    assert marketing_parts("Partner: Acme") == ("Partner: Acme", "")  # older free text stays whole
    assert serialize_channel("LinkedIn Ads: q4 lead gen", options) == "linkedin_ads:Q4 Lead Gen"
    assert serialize_channel("linkedin_ads", options) is None  # it has options: a lead needs one
    assert serialize_channel("linkedin_ads:Spring", options) is None
    assert serialize_channel("Google Ads", options) == "google_ads"
    assert serialize_channel("events:CS Summit", options) == "events:CS Summit"


async def test_a_sender_key_needs_the_option_of_a_channel_that_has_some(api, db_session):
    _, admin = await _admin(db_session)
    current = (await _channels(api, admin))["options"]
    await api.put(FIELD, json={"options": _with_items(current, "linkedin_ads", ["Lead Gen Form"])}, headers=bearer(admin))

    bare = await api.post("/api/v2/intake/keys", json={"name": "LinkedIn", "channel": "linkedin_ads"}, headers=bearer(admin))
    full = await api.post("/api/v2/intake/keys", json={"name": "LinkedIn", "channel": "linkedin_ads:Lead Gen Form"}, headers=bearer(admin))

    assert bare.status_code == 422 and "option" in bare.json()["detail"]
    assert full.status_code == 201 and (full.json()["channel"], full.json()["channel_label"]) == ("linkedin_ads:Lead Gen Form", "LinkedIn Ads · Lead Gen Form")


async def test_anyone_signed_in_edits_the_channels_but_only_admins_reset_them(api, db_session):
    """As in main's shared channel list: whoever adds a marketing lead can add its campaign."""
    sdr = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    listed = {(f["entity"], f["field"]): f for f in (await api.get("/api/v2/settings/fields", headers=sdr)).json()}
    channels = listed[("deal", "marketing_source")]
    assert channels["anyone_edits"] is True and listed[("deal", "close_reason")]["anyone_edits"] is False
    options = [{**o, "items": ["Q4 Lead Gen"] if o["value"] == "linkedin_ads" else o["items"]} for o in channels["options"]]
    saved = await api.put("/api/v2/settings/fields/deal/marketing_source", json={"options": options}, headers=sdr)
    assert saved.status_code == 200, saved.text
    assert next(o for o in saved.json()["options"] if o["value"] == "linkedin_ads")["items"] == ["Q4 Lead Gen"]
    assert (await api.delete("/api/v2/settings/fields/deal/marketing_source", headers=sdr)).status_code == 403
    close = listed[("deal", "close_reason")]["options"]
    assert (await api.put("/api/v2/settings/fields/deal/close_reason", json={"options": close}, headers=sdr)).status_code == 403
