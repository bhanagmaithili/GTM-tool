"""Phase 1 slice 1: the channel template (what a sequence stores) kept in the channel's setup JSON. Typed, checked, beside the older setup keys, and only Raghav and the CEO edit it. Starts nothing."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text

from gtm.modules.marketing_plan import channel_template
from gtm.modules.marketing_plan.models import ChannelRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_workflows import BASE, _channel, _loaded

STEPS = [{"kind": "theme_request", "label": "Topic"}, {"kind": "agent", "label": "Draft", "offset_days": 1}, {"kind": "review", "offset_days": 3}, {"kind": "approve", "offset_days": 4}, {"kind": "publish", "offset_days": 5}]


def test_the_defaults_of_a_type_come_from_the_registry_default_steps():
    d = channel_template.defaults_for("piece")
    assert [s.label for s in d.steps] == ["Research", "Topic and brief", "Draft", "Author review", "Approval", "Publish"]
    assert [s.kind for s in d.steps] == ["agent", "theme_request", "agent", "review", "approve", "publish"]
    assert d.rhythm == "weekly" and d.piece_kind == "post"
    assert channel_template.defaults_for("signal_feed").steps == []
    assert channel_template.template_of(None) is None and channel_template.template_of({"template": {"rhythm": "nonsense"}}) is None  # a stored shape that no longer fits reads as nothing


async def test_the_template_is_saved_beside_the_older_setup_and_read_back_typed(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}"
    await api.put(f"{url}/setup", json={"sections": {"Identity": {"what_for": "Articles"}}}, headers=ceo)
    first = (await api.get(f"{url}/template", headers=raghav)).json()
    assert first["saved"] is False and first["new_flow"] is False and first["editable"] is True
    assert [s["kind"] for s in first["template"]["steps"]] == [s["kind"] for s in first["defaults"]["steps"]]
    assert [o["value"] for o in first["options"]["studio_agents"]] == ["stub (test)"] and {o["value"] for o in first["options"]["rhythms"]} == {"weekly", "monthly", "custom", "once"}
    body = {"owner_id": str(raghav_id), "approver_ids": [str(raghav_id)], "persona": " VP Engineering ", "motion": "M3 SI Partner Suite", "piece_kind": "article", "rhythm": "custom", "interval_days": 10, "theme_request": "Which topic?",
            "steps": [*STEPS[:3], {"kind": "approve", "approver_id": str(raghav_id), "offset_days": 4}, STEPS[4]]}
    done = await api.put(f"{url}/template", json=body, headers=raghav)
    assert done.status_code == 200, done.text
    saved = done.json()
    assert saved["saved"] is True and saved["template"]["persona"] == "VP Engineering" and saved["template"]["rhythm"] == "custom" and saved["template"]["steps"][3]["approver_id"] == str(raghav_id)
    row = (await db_session.execute(select(ChannelRecord.setup).where(ChannelRecord.id == channel.id))).scalar_one()
    assert row["sections"]["Identity"]["what_for"] == "Articles"  # what was already saved is untouched
    assert channel_template.template_of(row).piece_kind == "article"  # the reader side's call
    assert (await api.get(f"{url}", headers=raghav)).status_code == 200  # the channel's own setup page still reads
    log = (await db_session.execute(text("SELECT text FROM mp_log WHERE text LIKE '%sequence template%'"))).scalars().all()
    assert len(log) == 1 and "Nothing was started" in log[0]
    assert await db_session.scalar(text("SELECT count(*) FROM content_sequences")) == 0 and await db_session.scalar(text("SELECT count(*) FROM content_sequence_runs")) == 0


async def test_a_template_is_checked_and_only_marketing_admins_may_open_or_change_it(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing")
    _, head = await _person(db_session, "marketing_head")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/template"
    ok = {"steps": STEPS}
    assert (await api.put(url, json=ok, headers=ceo)).status_code == 200
    for who in (harika, head):
        assert (await api.get(url, headers=who)).status_code == 403
        assert (await api.put(url, json=ok, headers=who)).status_code == 403
    bad = [
        {"steps": []},  # no steps
        {"steps": [{"kind": "agent", "approver_id": str(uuid.uuid4())}]},  # an approver on a step that is not an approve step
        {"steps": [{"kind": "review", "studio_agent": "anything"}]},  # a Studio agent on a step that is not an agent step
        {"steps": [{"kind": "agent", "studio_agent": "not-in-the-list"}]},  # not one of the listed agents (the list is the stub only today)
        {"steps": [{"kind": "sending"}]},  # not a step kind
        {"steps": STEPS, "rhythm": "custom"},  # custom needs days
        {"steps": STEPS, "rhythm": "weekly", "interval_days": 5},
        {"steps": STEPS, "approver_ids": [str(uuid.uuid4())] * 2},  # the same person twice
        {"steps": STEPS, "persona": "x" * 301},
        {"steps": [{"kind": "agent"}] * 21},
    ]
    for body in bad:
        assert (await api.put(url, json=body, headers=ceo)).status_code == 422, body
    assert (await api.put(url, json={"steps": STEPS, "owner_id": str(uuid.uuid4())}, headers=ceo)).status_code == 404  # not a person in the CRM
    other = await _channel(db_session, "LinkedIn ads")
    refused = await api.put(f"{BASE}/channels/{other.id}/template", json=ok, headers=ceo)  # a type whose module is not built
    assert refused.status_code == 422 and "Phase 2/3" in refused.text
    view = (await api.get(f"{BASE}/channels/{other.id}/template", headers=ceo)).json()
    assert view["editable"] is False and view["saved"] is False


async def test_the_template_approval_records_who_and_when_and_resets_when_the_template_changes(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    _, harika = await _person(db_session, "marketing")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/template"
    assert (await api.put(f"{url}/approval", json={"approved": True}, headers=raghav)).status_code == 422  # nothing saved yet
    await api.put(url, json={"steps": STEPS}, headers=raghav)
    assert (await api.put(f"{url}/approval", json={"approved": True}, headers=harika)).status_code == 403
    refused = await api.put(f"{url}/approval", json={"approved": True}, headers=raghav)  # saved with only steps: no direct call can approve an incomplete template
    assert refused.status_code == 422 and "Still to fill in" in refused.text and "persona" in refused.text
    channel.target_count, channel.target_per = 4, "month"  # the output goal lives on the channel
    await db_session.commit()
    complete = {"steps": STEPS, "owner_id": str(raghav_id), "approver_ids": [str(raghav_id)], "persona": "Heads of delivery", "motion": "M1 Enterprise"}
    assert (await api.put(url, json=complete, headers=raghav)).status_code == 200
    done = (await api.put(f"{url}/approval", json={"approved": True}, headers=raghav)).json()["approval"]
    assert done["status"] == "approved" and done["approved_by"]["id"] == str(raghav_id) and done["approved_at"] and done["changed_since"] is False
    again = (await api.put(url, json={**complete, "persona": "Someone new"}, headers=ceo)).json()["approval"]
    assert again["status"] == "not_approved" and again["changed_since"] is True
    assert (await api.put(f"{url}/approval", json={"approved": False}, headers=ceo)).json()["approval"]["status"] == "not_approved"

    trail_rows = (await db_session.execute(text("SELECT text FROM mp_log WHERE text LIKE '%setup of Blog%'"))).scalars().all()
    assert any(t.startswith("Approved the setup of Blog") and "Nothing was sent or started" in t for t in trail_rows)
    assert await db_session.scalar(text("SELECT count(*) FROM mp_trail WHERE field = 'setup approval'")) >= 2  # approved, then reset by the edit


async def test_the_spec_step_fields_are_optional_checked_and_kept(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    raghav_id, _ = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/template"
    assert (await api.put(url, json={"steps": STEPS}, headers=ceo)).status_code == 200  # a template saved the old way stays valid
    full = [{"kind": "agent", "label": "Research", "who": "agent_person", "agent_action": "research", "starts": "slot", "due": "10", "enabled": False},
            {"kind": "review", "label": "Review", "who": "person", "starts": "previous", "due": "3", "tell_ids": [str(raghav_id)]},
            {"kind": "approve", "label": "Approval", "who": "person", "due": "1", "send_back_to": 2, "rounds": "3", "resubmitted": "back", "comment_required": True}]
    done = (await api.put(url, json={"steps": full}, headers=ceo)).json()["template"]["steps"]
    assert done[0]["enabled"] is False and done[0]["agent_action"] == "research" and done[1]["tell_ids"] == [str(raghav_id)] and done[2]["send_back_to"] == 2 and done[2]["comment_required"] is True
    for bad in ([{"kind": "agent", "who": "nobody"}], [{"kind": "agent", "due": "4"}], [{"kind": "review", "send_back_to": 1}], [{"kind": "review", "rounds": "2"}],
                [{"kind": "agent"}, {"kind": "approve", "send_back_to": 2}], [{"kind": "agent"}, {"kind": "approve", "send_back_to": 5}], [{"kind": "agent", "tell_ids": [str(raghav_id)] * 2}]):
        assert (await api.put(url, json={"steps": bad}, headers=ceo)).status_code == 422, bad
    assert (await api.put(url, json={"steps": [{"kind": "agent", "tell_ids": [str(uuid.uuid4())]}]}, headers=ceo)).status_code == 404  # not a person in the CRM


async def test_template_ready_is_computed_by_the_server_from_owner_approver_persona_motion_steps_and_an_output_goal(api, db_session):
    await _loaded(db_session)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}"

    async def row():
        listed = (await api.get(f"{BASE}/channels", headers=raghav)).json()["channels"]
        return next(c for c in listed if c["id"] == str(channel.id))

    first = await row()
    assert first["template_ready"] is False and set(first["template_gaps"]) == {"owner", "approver", "persona", "motion", "at least one step", "output goal"}
    await api.put(f"{url}/template", json={"owner_id": str(raghav_id), "approver_ids": [str(raghav_id)], "persona": "CTOs", "motion": "M1 Enterprise", "steps": STEPS}, headers=raghav)
    partial = await row()
    assert partial["template_ready"] is False and partial["template_gaps"] == ["output goal"]
    await api.put(f"{url}/setup", json={"sections": {"Output goal and schedule": {"units": "2", "period": "week"}}}, headers=raghav)
    done = await row()
    assert done["template_ready"] is True and done["template_gaps"] == []
    await api.put(f"{url}/template", json={"owner_id": str(raghav_id), "approver_ids": [str(raghav_id)], "persona": "CTOs", "motion": "M1 Enterprise", "steps": [{"kind": "agent", "enabled": False}]}, headers=raghav)
    assert (await row())["template_gaps"] == ["at least one step"]  # a switched-off step does not count
    other = await _channel(db_session, "LinkedIn ads")
    listed = (await api.get(f"{BASE}/channels", headers=raghav)).json()["channels"]
    assert next(c for c in listed if c["id"] == str(other.id))["template_ready"] is False  # a type whose module is not built is never ready


async def test_a_project_channel_runs_the_template_with_people_steps_only_and_a_one_time_goal(api, db_session):
    await _loaded(db_session)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "ROI calculator")
    url = f"{BASE}/channels/{channel.id}"
    view = (await api.get(f"{url}/template", headers=raghav)).json()
    assert view["editable"] is True and view["allow_agent"] is False and view["saved"] is False
    d = view["defaults"]
    assert [s["label"] for s in d["steps"]] == ["Specify", "Build", "Test", "Approval", "Launch"]
    assert [s["kind"] for s in d["steps"]] == ["theme_request", "review", "review", "approve", "publish"] and all(s["who"] == "person" for s in d["steps"])
    assert d["rhythm"] == "once" and any(o["value"] == "once" for o in view["options"]["rhythms"])
    agent = {"steps": [{"kind": "agent", "label": "Build"}], "rhythm": "once"}
    refused = await api.put(f"{url}/template", json=agent, headers=raghav)
    assert refused.status_code == 422 and "people only" in refused.text
    assert (await api.put(f"{url}/template", json={"steps": [{"kind": "review", "agent_action": "draft"}], "rhythm": "once"}, headers=raghav)).status_code == 422
    body = {"owner_id": str(raghav_id), "approver_ids": [str(raghav_id)], "persona": "Buyers sizing the cost", "motion": "M1 Enterprise", "rhythm": "once", "steps": d["steps"]}
    assert (await api.put(f"{url}/template", json=body, headers=raghav)).status_code == 200
    detail = await api.put(f"{url}/setup", json={"sections": {"Output goal and schedule": {"period": "once", "starts_on": "2026-12-15"}}}, headers=raghav)
    assert detail.status_code == 200, detail.text
    row = next(c for c in (await api.get(f"{BASE}/channels", headers=raghav)).json()["channels"] if c["id"] == str(channel.id))
    assert row["target_label"] == "Once" and row["template_ready"] is True and row["template_gaps"] == []  # the one-off goal counts as an output goal
    assert (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": True}, headers=raghav)).status_code == 403  # still the CEO's act


def test_the_default_step_timing_follows_the_spec_and_start_days_belongs_to_a_fixed_start():
    piece = {s.label: (s.starts, s.due) for s in channel_template.defaults_for("piece").steps}
    assert piece == {"Research": ("slot", "10"), "Topic and brief": ("previous", "7"), "Draft": ("previous", "5"), "Author review": ("previous", "3"), "Approval": ("previous", "2"), "Publish": ("previous", "0")}
    community = {s.label: (s.starts, s.due) for s in channel_template.defaults_for("community_answer").steps}
    assert community == {"Find threads": ("slot", "3"), "Draft": ("previous", "2"), "Approval": ("previous", "1"), "Post by hand": ("previous", "0")}
    assert all(s.starts is None and s.due is None for s in channel_template.defaults_for("project").steps)  # a project keeps what was built
    ok = channel_template.TemplateStep(kind="agent", starts="fixed", start_days=7)
    assert ok.start_days == 7
    for bad in ({"kind": "agent", "starts": "slot", "start_days": 3}, {"kind": "agent", "start_days": 3}, {"kind": "agent", "starts": "fixed", "start_days": 31}):
        try:
            channel_template.TemplateStep(**bad)
        except ValueError:
            continue
        raise AssertionError(bad)


async def test_the_unsaved_template_shows_raghav_as_the_default_approver_only_when_he_is_the_one_match(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/template"
    assert (await api.get(url, headers=ceo)).json()["template"]["approver_ids"] == []  # nobody named Raghav: nobody is guessed
    raghav_id, _ = await _person(db_session, "marketing_head", grant=True, name="Raghav Kumar")
    first = (await api.get(url, headers=ceo)).json()
    assert first["template"]["approver_ids"] == [str(raghav_id)] and first["saved"] is False
    body = {"steps": STEPS, "approver_ids": []}
    await api.put(url, json=body, headers=ceo)
    assert (await api.get(url, headers=ceo)).json()["template"]["approver_ids"] == []  # a saved template is never overridden by the default


async def test_a_projects_output_goal_is_once_preselected_with_only_the_start_date_to_choose(api, db_session):
    await _loaded(db_session)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "ROI calculator")
    url = f"{BASE}/channels/{channel.id}"
    before = (await api.get(url, headers=raghav)).json()
    out = next(s for s in before["sections"] if s["name"] == "Output goal and schedule")
    fields = {f["key"]: f for f in out["fields"]}
    assert set(fields) == {"units", "period", "starts_on", "skip_holidays"}  # slots ahead, publish days and ends are hidden
    assert fields["units"]["default"] == "1" and fields["period"]["default"] == "once" and fields["starts_on"]["required"] is True
    gaps = " ".join(before["missing_required"])
    assert "Units per period" not in gaps and "Period" not in gaps and "Starts on" in gaps  # Once counts as filled in
    row = next(c for c in (await api.get(f"{BASE}/channels", headers=raghav)).json()["channels"] if c["id"] == str(channel.id))
    assert "output goal" not in row["template_gaps"]
    saved = (await api.put(f"{url}/setup", json={"sections": {"Output goal and schedule": {"starts_on": "2026-12-15"}}}, headers=raghav)).json()
    assert saved["channel"]["target_label"] == "Once"  # saving stored the preselected one-off goal as the channel's output goal
    assert next(s for s in saved["sections"] if s["name"] == "Output goal and schedule")["values"]["period"] == "once"


async def test_the_motion_is_one_of_the_five_sales_motions_and_a_marketing_motion_counts_as_a_gap(api, db_session):
    await _loaded(db_session)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/template"
    view = (await api.get(url, headers=raghav)).json()
    assert [o["value"] for o in view["options"]["motions"]] == ["M1 Enterprise", "M2 Mid-market/SMB", "M3 SI Partner Suite", "M4 Outcome-priced support", "M5 Agent Studio via SIs"]
    assert channel_template.sales_motion_of("M3 - SI partner leads") == "M3" and channel_template.sales_motion_of("Be there") is None and channel_template.sales_motion_of("B - SI partner leads") is None
    refused = await api.put(url, json={"steps": STEPS, "motion": "Be there"}, headers=raghav)
    assert refused.status_code == 422 and "M1 to M5" in refused.text  # never the registry name or a marketing motion
    assert (await api.put(url, json={"steps": STEPS, "motion": "M2 Mid-market/SMB", "persona": "CFOs", "owner_id": str(raghav_id), "approver_ids": [str(raghav_id)]}, headers=raghav)).status_code == 200
    listed = (await api.get(f"{BASE}/channels", headers=raghav)).json()["channels"]
    assert "motion" not in next(c for c in listed if c["id"] == str(channel.id))["template_gaps"]
    stored = (await db_session.execute(select(ChannelRecord.setup).where(ChannelRecord.id == channel.id))).scalar_one()
    stored["template"] = {**stored["template"], "motion": "Be there"}  # a value saved before this rule (or by a data load)
    channel.setup = {**stored}
    await db_session.flush()
    listed = (await api.get(f"{BASE}/channels", headers=raghav)).json()["channels"]
    assert "motion" not in next(c for c in listed if c["id"] == str(channel.id))["template_gaps"]  # it counts as the default M1: no surprise "not ready"
    shown = (await api.get(url, headers=raghav)).json()
    assert shown["template"]["motion"] == "M1 Enterprise" and shown["motion_defaulted"] is True  # the dropdown shows M1 with the note
    assert (await db_session.execute(select(ChannelRecord.setup).where(ChannelRecord.id == channel.id))).scalar_one()["template"]["motion"] == "Be there"  # the stored text is untouched until a Save
    from gtm.modules.content_plan import channel_flow

    settings = await channel_flow.settings_of(db_session, channel.name)
    assert settings is not None and settings.motion == "M1 Enterprise"  # the Brief agent's input carries an M token
    assert channel_template.effective_motion("Be there") == "M1 Enterprise" and channel_template.effective_motion("") is None and channel_template.effective_motion("M4 Outcome-priced support") == "M4 Outcome-priced support"
    unchanged = {"steps": STEPS, "motion": "Be there", "persona": "CFOs", "owner_id": str(raghav_id), "approver_ids": [str(raghav_id)]}
    assert (await api.put(url, json=unchanged, headers=raghav)).status_code == 200  # an unchanged older text is never refused
    assert (await api.put(url, json={**unchanged, "motion": "Something else"}, headers=raghav)).status_code == 422  # a changed value must be a sales motion
    saved = (await api.put(url, json={**unchanged, "motion": shown["template"]["motion"]}, headers=raghav)).json()
    assert saved["template"]["motion"] == "M1 Enterprise" and saved["motion_defaulted"] is False  # the next Save stores the default
