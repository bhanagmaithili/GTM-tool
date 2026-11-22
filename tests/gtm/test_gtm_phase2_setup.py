"""Phase 2 pilot, hand A: the AI-answers tracking and Audit setup sections (only working fields), read-only values, the audit's owner / output-goal rules, preflight and the two templates."""
from __future__ import annotations

from gtm.modules.marketing_plan import channel_ready, channel_template, setup_spec, workflows_phase2
from gtm.modules.marketing_plan.models import ChannelRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_workflows import BASE, _channel, _loaded


def _fields(detail, section):
    return {f["key"]: f for s in detail["sections"] if s["name"] == section for f in s["fields"]}


async def test_the_audit_section_shows_only_working_fields_and_the_tracking_section_only_its_five(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    audit = (await api.get(f"{BASE}/channels/{(await _channel(db_session, 'Technical SEO')).id}", headers=ceo)).json()
    assert list(_fields(audit, "Audit")) == ["property", "run", "min_severity", "fix_owner"]
    assert [o["value"] for o in _fields(audit, "Audit")["run"]["options"]] == ["weekly", "monthly"]
    tracking = (await api.get(f"{BASE}/channels/{(await _channel(db_session, 'AI answers')).id}", headers=ceo)).json()
    assert list(_fields(tracking, "AI-answers tracking")) == ["prompts_watched", "read_every", "engines", "competitors", "gap_is"]
    engines = {o["value"]: o["disabled"] for o in _fields(tracking, "AI-answers tracking")["engines"]["options"]}
    assert engines["Perplexity"] and engines["Gemini"] and not engines["ChatGPT"]
    track = _fields(tracking, "AI-answers tracking")
    assert [o["reason"] for o in track["engines"]["options"] if o["value"] == "Gemini"] == ["Perplexity and Gemini are not in BeaconTrack today."]
    assert track["prompts_watched"]["read_only"] and track["prompts_watched"]["source"] == "BeaconTrack" and not track["competitors"]["read_only"]
    assert _fields(audit, "Audit")["property"]["source"] == "Connections"
    assert "Notifications" not in [s["name"] for s in audit["sections"]]  # nothing in it works for an audit: not shown
    assert {r["section"] for r in tracking["preflight"]} == {"AI-answers tracking"} and {r["section"] for r in audit["preflight"]} == {"Audit"}


async def test_a_read_only_field_shows_its_computed_value_and_refuses_a_write(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "AI answers")
    url = f"{BASE}/channels/{channel.id}/setup"
    refused = await api.put(url, json={"sections": {"AI-answers tracking": {"prompts_watched": "9"}}}, headers=ceo)
    assert refused.status_code == 422 and "is read from BeaconTrack" in refused.text
    values = next(s for s in (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()["sections"] if s["name"] == "AI-answers tracking")["values"]
    assert values["prompts_watched"] == ""  # not connected: blank, never invented
    ok = await api.put(url, json={"sections": {"AI-answers tracking": {"competitors": "Acme, Globex", "engines": ["ChatGPT", "Claude"]}}}, headers=ceo)
    assert ok.status_code == 200
    bad = await api.put(url, json={"sections": {"AI-answers tracking": {"engines": ["Gemini"]}}}, headers=ceo)
    assert bad.status_code == 422


async def test_the_audit_saves_its_fix_owner_as_its_owner_needs_no_output_goal_and_waits_for_preflight(api, db_session, monkeypatch):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    anita, _ = await _person(db_session, "marketing", name="Anita")
    channel = await _channel(db_session, "Technical SEO")
    url = f"{BASE}/channels/{channel.id}/setup"
    _absent(monkeypatch, "audits_preflight")
    done = await api.put(url, json={"sections": {"Audit": {"run": "monthly", "min_severity": "high", "fix_owner": str(anita)}}}, headers=ceo)
    assert done.status_code == 200 and done.json()["channel"]["owner"]["name"] == "Anita"
    assert (await api.put(url, json={"sections": {"Audit": {"run": "daily"}}}, headers=ceo)).status_code == 422
    row = await db_session.get(ChannelRecord, channel.id)
    await db_session.refresh(row)
    gaps = channel_ready.all_gaps(row)
    assert "output goal" not in gaps and "owner" not in gaps
    detail = done.json()
    assert [r["state"] for r in detail["preflight"]] == ["to_build"] * 4  # the dry-run module is absent (stubbed so: whatever this build contains): never "ready" on a guess
    assert "audit inputs (preflight must pass)" in detail["channel"]["template_gaps"] and detail["channel"]["template_ready"] is False


def test_the_two_templates_have_the_pilot_steps_and_the_automatic_ones_are_not_a_persons():
    ai = channel_template.defaults_for("ai_answers").steps
    assert [s.label for s in ai] == ["Gap analysis", "Topic and brief", "Draft", "Author review", "Approval", "Publish", "Track results"]
    assert [(s.who, s.agent_action) for s in ai if s.label in ("Gap analysis", "Draft", "Track results")] == [("agent", "gap"), ("agent", "draft"), ("agent", "none")]
    audit = channel_template.defaults_for("audit").steps
    assert [s.label for s in audit] == ["Run the audit", "Triage findings", "Fix", "Re-check"]
    assert [s.who for s in audit] == ["agent", "person", "person", "agent"]
    assert [o[0] for o in setup_spec.AUDIT[2].options] == ["low", "medium", "high"]


def _absent(monkeypatch, name):
    """The builder's module does not exist, whatever this build contains: importing it raises ImportError."""
    import sys

    monkeypatch.setitem(sys.modules, workflows_phase2.PREFIX + name, None)


def _stand_in(monkeypatch, name, **funcs):
    import sys
    import types

    module = types.ModuleType(name)
    for k, v in funcs.items():
        setattr(module, k, v)
    monkeypatch.setitem(sys.modules, workflows_phase2.PREFIX + name, module)


async def test_the_audit_rows_follow_hand_cs_dry_run_and_the_approval_waits_for_them(api, db_session, monkeypatch):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    anita, _ = await _person(db_session, "marketing", name="Anita")
    channel = await _channel(db_session, "Technical SEO")
    url = f"{BASE}/channels/{channel.id}"
    await api.put(url + "/setup", json={"sections": {"Audit": {"fix_owner": str(anita)}}}, headers=ceo)
    answer = {"would_run": False, "refusal": {"code": "needs_input", "text": "Needs input: naming rules were not provided.", "what_to_do": ""}, "warnings": [], "total_chars": 900, "missing": ["naming_rules"],
              "keys": {"pages": 400, "site_default_meta": 120, "approved_facts": 2, "known_urls": 300, "max_link_checks": 2}}

    async def dry_run(session, kind):
        assert kind == "site"
        return answer

    _stand_in(monkeypatch, "audits_preflight", dry_run=dry_run)
    rows = {r["key"]: r for r in (await api.get(url, headers=ceo)).json()["preflight"]}
    assert rows["pages"]["state"] == "ready" and rows["max_link_checks"]["state"] == "ready"
    assert rows["naming_rules"]["state"] == "missing" and "was not provided" in rows["naming_rules"]["detail"] and "naming rules" in rows["naming_rules"]["detail"].lower()  # only the row the missing list names says so; the others say nothing about it
    assert rows["pages"]["detail"] != rows["naming_rules"]["detail"] and "not provided" not in rows["pages"]["detail"]
    assert rows["known_urls"]["state"] == "missing"  # approved_facts was sent as [] (size 2): nothing to send
    template = (await api.get(url + "/template", headers=ceo)).json()["template"]
    template.update(persona="Head of SEO", motion="M1 Enterprise", owner_id=str(anita), approver_ids=[str(anita)], new_flow=True)
    assert (await api.put(url + "/template", json=template, headers=ceo)).status_code == 200
    refused = await api.put(url + "/template/approval", json={"approved": True}, headers=ceo)
    assert refused.status_code == 422 and "audit inputs (preflight must pass)" in refused.text  # never approved while a row is not ready
    answer.update(missing=[], refusal=None, keys={"pages": 400, "site_default_meta": 120, "naming_rules": 80, "approved_facts": 90, "known_urls": 300, "max_link_checks": 2})
    again = (await api.get(url, headers=ceo)).json()
    assert {r["state"] for r in again["preflight"]} == {"ready"} and "audit inputs (preflight must pass)" not in again["channel"]["template_gaps"]
    assert (await api.put(url + "/template/approval", json={"approved": True}, headers=ceo)).status_code == 200


async def test_the_ai_answers_rows_follow_hand_bs_dry_run_and_a_failing_hook_never_breaks_the_page(api, db_session, monkeypatch):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    url = f"{BASE}/channels/{(await _channel(db_session, 'AI answers')).id}"

    async def not_connected(session):
        return {"audit": "ai_answers", "keys": {}, "total_chars": 0, "refusal": "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent.", "notes": []}

    _absent(monkeypatch, "audits_in_ai_answers")
    assert {r["state"] for r in (await api.get(url, headers=ceo)).json()["preflight"]} == {"to_build"}  # no module: not built, never ready
    _stand_in(monkeypatch, "audits_in_ai_answers", dry_run=not_connected)
    rows = (await api.get(url, headers=ceo)).json()["preflight"]
    assert [r["key"] for r in rows] == ["run_date", "items", "beacon_domains", "tracked_vendors"]
    by = {r["key"]: r for r in rows}
    assert by["run_date"]["state"] == by["items"]["state"] == "missing" and "BeaconTrack is not connected" in by["items"]["detail"]  # the refusal names these two
    assert {by[k]["state"] for k in ("tracked_vendors", "beacon_domains")} == {"to_build"} and by["beacon_domains"]["detail"] == "Not checked yet: connect BeaconTrack."

    async def working(session):
        return {"audit": "ai_answers", "keys": {"run_date": 12, "items": 5000, "beacon_domains": 40, "approved_facts": 90, "tracked_vendors": 30}, "refusal": None, "notes": []}

    _stand_in(monkeypatch, "audits_in_ai_answers", dry_run=working)
    assert {r["state"] for r in (await api.get(url, headers=ceo)).json()["preflight"]} == {"ready"}

    async def broken(session):
        raise RuntimeError("boom")

    _stand_in(monkeypatch, "audits_in_ai_answers", dry_run=broken)
    page = await api.get(url, headers=ceo)
    assert page.status_code == 200 and {r["state"] for r in page.json()["preflight"]} == {"to_build"}


def test_the_preflight_row_is_a_typed_model_with_the_three_states_only():
    from pydantic import ValidationError

    from gtm.modules.marketing_plan.workflows_schemas import PreflightRow

    row = PreflightRow(section="Audit", key="pages", input="Pages", source="Site map", state="ready")
    assert row.detail == "" and set(PreflightRow.model_json_schema()["properties"]) == {"section", "key", "input", "source", "state", "detail"}
    try:
        PreflightRow(section="Audit", key="pages", input="Pages", source="Site map", state="maybe")
    except ValidationError:
        return
    raise AssertionError("a fourth state was accepted")


async def test_an_audits_fix_owner_shows_the_channel_owner_until_another_is_saved_and_the_summary_says_fix_owner_only_without_one(api, db_session, monkeypatch):
    await _loaded(db_session)
    _absent(monkeypatch, "audits_preflight")
    _, ceo = await _person(db_session, "ceo")
    vinay, _ = await _person(db_session, "marketing", name="Vinay")
    other, _ = await _person(db_session, "marketing", name="Other")
    channel = await _channel(db_session, "Technical SEO")
    url = f"{BASE}/channels/{channel.id}"
    bare = (await api.get(url, headers=ceo)).json()
    assert "fix owner" in bare["channel"]["template_gaps"] and "owner" not in bare["channel"]["template_gaps"]  # no owner: needed to approve, in the Summary's word
    assert _values(bare, "Audit").get("fix_owner") in (None, "")
    owned = (await api.put(url + "/setup", json={"owner_user_id": str(vinay)}, headers=ceo)).json()
    assert _values(owned, "Audit")["fix_owner"] == str(vinay)  # shown, not stored
    assert "fix owner" not in owned["channel"]["template_gaps"] and "Audit: Fix owner" not in owned["recommended_gaps"] + owned["missing_required"]
    row = await db_session.get(ChannelRecord, channel.id)
    await db_session.refresh(row)
    assert "fix_owner" not in ((row.setup or {}).get("sections") or {}).get("Audit", {})
    chosen = (await api.put(url + "/setup", json={"sections": {"Audit": {"fix_owner": str(other)}}}, headers=ceo)).json()
    assert _values(chosen, "Audit")["fix_owner"] == str(other)  # a saved one wins


def test_the_automatic_steps_are_stored_as_agent_steps_that_nobody_chooses_an_agent_for():
    steps = {s.label: s for s in channel_template.defaults_for("audit").steps + channel_template.defaults_for("ai_answers").steps}
    for label in ("Run the audit", "Re-check", "Gap analysis", "Track results"):
        assert steps[label].kind == "agent" and steps[label].who == "agent" and steps[label].agent_action in ("audit", "gap", "none") and steps[label].person_id is None, label
    assert steps["Triage findings"].who == "person" and steps["Fix"].who == "person" and steps["Fix"].person_id is None  # a person step with no person is the channel owner
    assert steps["Draft"].who == "agent" and steps["Draft"].agent_action == "draft"


def _values(detail, section):
    return next(s for s in detail["sections"] if s["name"] == section)["values"]


async def test_the_audit_needs_exactly_its_inputs_a_step_a_fix_owner_and_an_approver_and_ai_answers_still_asks_for_a_persona_and_motion(api, db_session, monkeypatch):
    await _loaded(db_session)
    _absent(monkeypatch, "audits_preflight")
    _, ceo = await _person(db_session, "ceo")
    vinay, _ = await _person(db_session, "marketing", name="Vinay")
    audit = f"{BASE}/channels/{(await _channel(db_session, 'Technical SEO')).id}"
    gaps = lambda: api.get(audit, headers=ceo)  # noqa: E731
    assert (await gaps()).json()["channel"]["template_gaps"] == ["fix owner", "approver", "audit inputs (preflight must pass)"]  # no persona, no motion, no output goal; the default steps count without a save
    await api.put(audit + "/setup", json={"owner_user_id": str(vinay), "sections": {"People": {"approvers": [str(vinay)]}}}, headers=ceo)
    assert (await gaps()).json()["channel"]["template_gaps"] == ["audit inputs (preflight must pass)"]
    template = (await api.get(audit + "/template", headers=ceo)).json()["template"]
    assert (await api.put(audit + "/template", json=template, headers=ceo)).status_code == 200
    assert (await gaps()).json()["channel"]["template_gaps"] == ["audit inputs (preflight must pass)"]
    answers = (await api.get(f"{BASE}/channels/{(await _channel(db_session, 'AI answers')).id}", headers=ceo)).json()["channel"]["template_gaps"]
    assert "persona" in answers and "motion" in answers


async def test_a_refusal_is_attributed_only_to_the_rows_it_names_and_the_others_say_what_to_fix_first(api, db_session, monkeypatch):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    url = f"{BASE}/channels/{(await _channel(db_session, 'AI answers')).id}"
    said = {"refusal": ""}

    async def stopped(session):
        return {"audit": "ai_answers", "keys": {}, "total_chars": 0, "refusal": said["refusal"], "notes": []}

    async def rows():
        return {r["key"]: r for r in (await api.get(url, headers=ceo)).json()["preflight"]}

    _stand_in(monkeypatch, "audits_in_ai_answers", dry_run=stopped)
    said["refusal"] = "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking."
    got = await rows()
    assert got["tracked_vendors"]["state"] == "missing" and got["tracked_vendors"]["detail"] == said["refusal"]
    assert [got[k]["detail"] for k in ("run_date", "items", "beacon_domains")] == ["Not checked yet: add competitors under AI-answers tracking."] * 3
    assert {got[k]["state"] for k in ("run_date", "items", "beacon_domains")} == {"to_build"}  # never the same refusal five times, never red for what was not checked
    said["refusal"] = "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made."
    got = await rows()
    assert got["items"]["state"] == "missing" and got["items"]["detail"] == said["refusal"] and got["tracked_vendors"]["state"] == "ready"
    assert got["beacon_domains"]["state"] == "to_build" and "Not checked yet" in got["beacon_domains"]["detail"]


async def test_an_audit_that_stopped_before_building_names_only_the_pages_row_for_no_pages_and_checks_nothing_else(api, db_session, monkeypatch):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    url = f"{BASE}/channels/{(await _channel(db_session, 'Technical SEO')).id}"

    async def no_pages(session, kind):
        return {"would_run": False, "refusal": {"code": "no_pages", "text": "Audit not run: the site map has no pages. Nothing was sent to Studio and nothing was spent.", "what_to_do": "Load the site map (Connections)."}, "warnings": [], "keys": {}, "total_chars": 0, "missing": []}

    _stand_in(monkeypatch, "audits_preflight", dry_run=no_pages)
    got = {r["key"]: r for r in (await api.get(url, headers=ceo)).json()["preflight"]}
    assert got["pages"]["state"] == "missing" and "site map has no pages" in got["pages"]["detail"]
    assert {got[k]["state"] for k in ("naming_rules", "known_urls", "max_link_checks")} == {"to_build"} and got["known_urls"]["detail"] == "Not checked yet: Load the site map (Connections)."

    async def off(session, kind):
        return {"would_run": False, "refusal": {"code": "off", "text": "Audit not run: audits are switched off.", "what_to_do": "A marketing admin switches audits on."}, "warnings": [], "keys": {}, "total_chars": 0, "missing": []}

    _stand_in(monkeypatch, "audits_preflight", dry_run=off)
    got = (await api.get(url, headers=ceo)).json()["preflight"]
    assert {r["state"] for r in got} == {"to_build"} and {r["detail"] for r in got} == {"Not checked yet: A marketing admin switches audits on."}


async def test_a_fresh_audit_counts_its_default_steps_and_approving_saves_them_without_inventing_a_change(api, db_session, monkeypatch):
    await _loaded(db_session)
    _stand_in_ready_audit(monkeypatch)
    _, ceo = await _person(db_session, "ceo")
    vinay, _ = await _person(db_session, "marketing", name="Vinay")
    channel = await _channel(db_session, "Technical SEO")
    url = f"{BASE}/channels/{channel.id}"
    await api.put(url + "/setup", json={"owner_user_id": str(vinay), "sections": {"People": {"approvers": [str(vinay)]}}}, headers=ceo)
    detail = (await api.get(url, headers=ceo)).json()
    assert detail["channel"]["template_gaps"] == [] and detail["channel"]["template_ready"] is True  # no template was ever saved: the default steps count
    assert (await api.get(url + "/template", headers=ceo)).json()["saved"] is False
    assert (await api.put(url + "/template/approval", json={"approved": True}, headers=ceo)).status_code == 200  # one click
    view = (await api.get(url + "/template", headers=ceo)).json()
    assert view["saved"] is True and [s["label"] for s in view["template"]["steps"]] == ["Run the audit", "Triage findings", "Fix", "Re-check"] and view["approval"]["status"] == "approved"
    other = f"{BASE}/channels/{(await _channel(db_session, 'AI answers')).id}"
    assert "at least one step" in (await api.get(other, headers=ceo)).json()["channel"]["template_gaps"]  # AI answers is unchanged: its steps still need a save
    assert (await api.put(other + "/template/approval", json={"approved": True}, headers=ceo)).status_code == 422


def _stand_in_ready_audit(monkeypatch):
    async def ready(session, kind):
        keys = {"pages": 400, "site_default_meta": 120, "naming_rules": 80, "approved_facts": 90, "known_urls": 300, "max_link_checks": 2}
        return {"would_run": True, "refusal": None, "warnings": [], "keys": keys, "total_chars": 990, "missing": []}

    _stand_in(monkeypatch, "audits_preflight", dry_run=ready)


def test_the_ai_answers_defaults_name_the_drafter_the_short_checker_and_no_packager_so_no_stage_says_refused():
    from gtm.modules.content_sequences import agent_binding

    template = channel_template.defaults_for("ai_answers")
    steps = {s.label: s for s in template.steps}
    assert steps["Draft"].studio_agent == "ai-answer" and steps["Author review"].agent_action == "checker" and steps["Author review"].studio_agent == "checker-short-formats"
    assert steps["Publish"].agent_action == "none" and steps["Publish"].studio_agent is None and steps["Track results"].studio_agent is None and steps["Gap analysis"].studio_agent is None
    rows = {r["stage"]: r for r in agent_binding.preflight(template)}
    assert rows["draft"]["agent"] == "ai-answer" and rows["recheck"]["agent"] == "checker-short-formats" and "package" not in rows  # published by hand: nothing to run, so nothing "would be refused"
    assert all(r["kind"] != "none" for r in rows.values())


async def test_the_new_flow_can_be_switched_on_for_the_audit_and_for_ai_answers(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    for prefix in ("Technical SEO", "AI answers"):
        url = f"{BASE}/channels/{(await _channel(db_session, prefix)).id}"
        on = await api.put(url + "/new-flow", json={"on": True}, headers=ceo)
        assert on.status_code == 200 and on.json()["channel"]["new_flow"] is True, (prefix, on.text)
        assert "unbound" not in on.text and "Pick the agent" not in on.text
        assert (await api.put(url + "/new-flow", json={"on": False}, headers=ceo)).status_code == 200


def test_going_live_gives_the_ai_answers_steps_their_agents_and_leaves_the_automatic_steps_alone():
    from gtm.modules.marketing_plan import agent_defaults

    plan = agent_defaults.Plan(research=None, draft="ai-answer", checker="checker-short-formats", package=None)
    live = {s.label: s for s in agent_defaults.go_live(channel_template.defaults_for("ai_answers").steps, plan)}
    assert live["Draft"].studio_agent == "ai-answer" and live["Track results"].studio_agent is None and live["Author review"].studio_agent == "checker-short-formats"
    back = {s.label: s for s in agent_defaults.go_test(list(live.values()))}
    assert back["Draft"].studio_agent == agent_defaults.STUB and back["Track results"].studio_agent is None


async def test_a_channel_with_four_competitors_and_three_engines_shows_every_input_ready_and_the_first_call_of_n(api, db_session, monkeypatch):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "AI answers")
    url = f"{BASE}/channels/{channel.id}"
    await api.put(url + "/setup", json={"sections": {"AI-answers tracking": {"competitors": "Acme, Globex, Initech, Umbrella", "engines": ["ChatGPT", "Claude", "Google AI Overviews"]}}}, headers=ceo)

    async def dry_run(session):  # the agent's real keys (hand B's contract): no engines, the competitors travel as tracked_vendors
        keys = {"crm_run_id": 36, "run_date": 12, "items": 1500, "beacon_domains": 40, "approved_facts": 600, "tracked_vendors": 52}
        return {"audit": "ai_answers", "keys": keys, "total_chars": 2200, "items": 106, "calls": 53, "refusal": None, "notes": []}

    _stand_in(monkeypatch, "audits_in_ai_answers", dry_run=dry_run)
    rows = {r["key"]: r for r in (await api.get(url, headers=ceo)).json()["preflight"]}
    assert list(rows) == ["run_date", "items", "beacon_domains", "tracked_vendors"] and {r["state"] for r in rows.values()} == {"ready"}
    assert rows["tracked_vendors"]["input"] == "Competitors tracked" and "engines" not in rows
    assert rows["items"]["detail"].startswith("The first call of 53:") and "106 answers read in all, at most 2 per call" in rows["items"]["detail"]
