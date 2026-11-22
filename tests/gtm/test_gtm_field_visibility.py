"""A field shows only when it applies (Rakesh 22 Nov, Pillar Pages): the spec carries the conditions as data. Allowed profiles only for a LinkedIn destination, Live address pattern only for Framer, Preferred time and Time zone never on the page (hidden until scheduling exists, saved values kept), the publish modes each destination supports, Research inputs only with a Research step. Nothing is sent or scheduled."""
from __future__ import annotations

from gtm.modules.marketing_plan import setup_spec
from tests.gtm.test_gtm_marketing_workflows import BASE, _channel, _loaded, _person

DEST = "Destination and publishing"


async def _detail(api, db_session, prefix="Pillar"):
    await _loaded(db_session)
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, prefix)
    body = (await api.get(f"{BASE}/channels/{channel.id}", headers=raghav)).json()
    return body, {s["name"]: {f["key"]: f for f in s["fields"]} for s in body["sections"]}, raghav, channel


async def test_the_destination_section_sends_conditions_not_every_field_and_never_preferred_time_or_time_zone(api, db_session):
    _, fields, _, _ = await _detail(api, db_session)
    dest = fields[DEST]
    assert "preferred_time" not in dest and "time_zone" not in dest  # hidden until scheduling exists: not on the page at all
    assert (dest["profiles"]["when"], dest["profiles"]["when_in"]) == ("destination", ["LinkedIn profile", "LinkedIn company page"])  # LinkedIn only
    assert (dest["live_pattern"]["when"], dest["live_pattern"]["when_in"]) == ("destination", ["Framer"])
    assert "Brevo" not in dest["marked_posted"]["when_in"] and "Framer" in dest["marked_posted"]["when_in"]  # Brevo stages a draft: nobody marks a post
    mode = dest["publish_mode"]
    assert mode["options_by"] == "destination" and mode["options_map"]["Framer"] == ["draft"] and mode["options_map"]["LinkedIn company page"] == ["hand_off"] and mode["options_map"]["Brevo"] == ["draft"]
    assert {o["value"] for o in mode["options"] if o["disabled"]} == {"schedule", "auto"}  # the two automatic modes stay greyed, with their reason


async def test_a_byline_is_for_a_social_post_only_and_research_inputs_needs_a_research_step(api, db_session):
    body, fields, _, _ = await _detail(api, db_session)
    assert (fields["Content template"]["byline"]["when"], fields["Content template"]["byline"]["when_in"]) == ("piece_type", ["social_post"])
    needs = {s["name"]: s["needs_step"] for s in body["sections"]}
    assert all(v == ("research" if k == "Research inputs" else None) for k, v in needs.items())  # only the Research inputs section waits for a Research step


async def test_every_spec_condition_points_at_a_field_of_its_own_section_and_hidden_fields_keep_their_saved_value(api, db_session):
    for name, section in setup_spec.SECTIONS.items():
        keys = {f.key for f in section}
        for f in section:
            assert f.when is None or f.when in keys, (name, f.key)
            assert f.options_by is None or f.options_by in keys, (name, f.key)
    body, _, raghav, channel = await _detail(api, db_session)
    saved = await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {DEST: {"destination": "Framer", "time_zone": "America/New_York"}}}, headers=raghav)
    assert saved.status_code == 200, saved.text  # a hidden field can still be sent by an older page and is kept, not refused
    values = next(s for s in saved.json()["sections"] if s["name"] == DEST)["values"]
    assert values["destination"] == "Framer" and values["time_zone"] == "America/New_York"


async def test_fields_not_built_yet_are_not_on_the_page_and_a_section_left_empty_is_not_listed(api, db_session):
    body, fields, raghav, channel = await _detail(api, db_session)
    assert not {"backup", "escalate_after", "escalate_to"} & set(fields["People"])  # no escalation yet: the overdue ladder is the only one
    assert "Notifications" not in fields and "AI-answers tracking" not in fields  # every field hidden: the section is not listed
    assert all(n not in {s["name"] for s in body["sections"]} for n in ("Notifications", "AI-answers tracking"))
    assert "researcher" in fields["People"] and "approvers" in fields["People"]
    saved = await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"People": {"backup": None}}}, headers=raghav)
    assert saved.status_code == 200, saved.text  # a hidden field an older page still sends is accepted, not refused
    assert setup_spec.shown("Notifications", setup_spec.NOTIFICATIONS[0]) is False and setup_spec.shown("Content template", setup_spec.CONTENT[0]) is True


async def test_the_checker_is_not_a_content_template_setting_and_a_stored_value_stays(api, db_session):
    _, fields, raghav, channel = await _detail(api, db_session)
    assert "checker" not in fields["Content template"]  # the page derives it from the Review step's agent
    saved = await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"Content template": {"checker": "long"}}}, headers=raghav)
    assert saved.status_code == 200, saved.text  # an older page that still sends it is accepted and the value is kept
    assert next(s for s in saved.json()["sections"] if s["name"] == "Content template")["values"]["checker"] == "long"
