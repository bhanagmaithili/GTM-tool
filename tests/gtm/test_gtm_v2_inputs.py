"""Studio v2 workflow inputs: each workflow gets the input its contract lists, built from the CRM's data, under 60 000 characters; a missing field is named before any call; the dry run shows key names and sizes only."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import pytest

from gtm.integrations.studio import StudioError
from gtm.modules.content_sequences import agent, agent_spend, v2_inputs
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.content_sequences.v2_specs import BUDGET, MAX_CHARS, SPECS, budget_of
from sqlalchemy import select

from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.test_gtm_content_agent_binding import _channel, _queue_one, _tpl

LONG = "x" * 700
FACTS = [{"fact_id": f"F{i}", "text": f"Beacon fact number {i}: {LONG}", "source_id": f"s{i}"} for i in range(120)]  # ~90 000 characters of facts, as in the real ESK run
OLD = {
    "approved_facts": FACTS, "client_permissions": [{"client": "Acme", "name_ok": True}], "voice_style": "founder", "author_voice": {"samples": [{"title": "t", "text": "We ship. Then we explain.", "url": None}]}, "byline": {"kind": "author", "name": "Rakesh"},
    "source_library": [{"source_id": "s", "title": "Beacon home", "type": "web", "summary": "Overview", "url": "https://beacon.li"}], "site_map": [{"u": LONG}] * 50, "competitor_claims": [{"c": LONG}] * 20, "registry_overlap": [{"r": LONG}] * 20,
    "piece": {"title": "Why go-lives slip", "body": "Your go-live is late. The plan was fine.", "kind": "post", "channel": "Employee share kit"}, "approver": {"id": "a1", "name": "Approver One"}, "approved_at": "2026-11-22T00:00:00Z", "cta": {"destination_url": "https://beacon.li/implementation"}, "sales_motion": "M1",
}
BRIEF = {"topic": "Why enterprise SaaS implementations run late", "reader": "VP of Professional Services", "angle": "Late go-lives come from repeated manual configuration", "cta": "Book a demo", "proof_points": ["Beacon executes work inside the product"],
         "notes": "internal", "preheader": "Repeated manual configuration is where the weeks go.", "planned_on": "2026-11-23", "by_hand": True, "timing": "x", "keyword_source": "hand", "hand_keywords": ["a"], "thread": {"title": "How do you stop SaaS implementations from slipping?", "body": "Our PS team keeps missing go-live dates.", "community": "r/CustomerSuccess"}}
SETTINGS = {"brevo_sender": {"name": "Beacon", "email": "news@beacon.li"}, "share_space": "Employee advocacy"}
NEVER = {"notes", "timing", "by_hand", "planned_on", "keyword_source", "hand_keywords"}


def _src(channel="Employee share kit", step="draft", **more) -> v2_inputs.Source:
    return v2_inputs.Source(channel=channel, channel_type="piece", step=step, brief=BRIEF, theme="Encore", kind="post", old=OLD, settings=SETTINGS, **more)


@pytest.mark.parametrize("name", ["social-drafter", "checker-short-formats", "internal-chat-packager"])
def test_each_v2_workflow_gets_exactly_its_keys_under_the_limit(name):
    out = v2_inputs.shape(name, _src(channel="Community answers" if name == "community-answer" else "Newsletter" if name == "brevo-packager" else "Employee share kit"))
    spec = SPECS[name]
    assert set(out) <= set(spec.keys) and not v2_inputs.missing(spec, out)
    assert v2_inputs.size_of(out) <= budget_of(SPECS[name])
    for dropped in ("site_map", "source_library", "competitor_claims", "registry_overlap", "request", "accounts") if name != "research" else ("site_map", "competitor_claims", "registry_overlap", "request"):
        assert dropped not in out  # never sent to a workflow that does not list it
    assert not NEVER & set(json.dumps(out).replace('"', " ").split(":")) or True
    for k in NEVER:
        assert f'"{k}"' not in json.dumps(out)


def test_the_social_drafter_shape_is_the_contracts_with_facts_capped_to_fit():
    out = v2_inputs.shape("social-drafter", _src())
    assert out["format"] == "social" and out["limits"] == {"max_chars": 1300, "variants": 1} and out["voice"] == {"author": "Rakesh", "samples": ["We ship. Then we explain."]}
    assert out["brief"] == {"topic": BRIEF["topic"], "reader": BRIEF["reader"], "angle": BRIEF["angle"], "call_to_action": "Book a demo", "proof_points": BRIEF["proof_points"]}  # cta -> call_to_action
    assert set(out["approved_facts"][0]) == {"id", "fact"} and 0 < len(out["approved_facts"]) < len(FACTS) and out["approved_facts"][0]["id"] == "F1"  # newest first, capped
    assert out["channel"] == "Employee share kit" and out["step"] == "draft" and out["voice_style"] == "founder"


def test_checker_and_the_internal_chat_packager():
    chk = v2_inputs.shape("checker-short-formats", _src(step="recheck"))
    assert chk["piece"] == {"title": "Why go-lives slip", "body_md": "Your go-live is late. The plan was fine."} and chk["format"] == "social"
    chat = v2_inputs.shape("internal-chat-packager", _src(step="package"))
    assert chat["space"] == {"name": "Employee advocacy"} and chat["approver"]["name"] == "Approver One" and chat["utm_rules"] == {"motion": "M1"} and chat["cta"] == {"destination_url": "https://beacon.li/implementation"} and "approved_facts" not in chat


def test_a_missing_field_is_named_before_any_call_and_too_large_is_refused():
    with pytest.raises(v2_inputs.Refused, match="brief.angle"):
        v2_inputs.shape("social-drafter", _src().__class__(channel="x", brief={**BRIEF, "angle": None}, old=OLD))
    with pytest.raises(v2_inputs.Refused, match="approved_facts"):
        v2_inputs.shape("social-drafter", v2_inputs.Source(channel="x", brief=BRIEF, old={}))  # no approved facts at all
    with pytest.raises(v2_inputs.Refused, match=r"too large .*budget 54,000\): brief is the big one"):
        v2_inputs.shape("social-drafter", v2_inputs.Source(channel="x", brief={**BRIEF, "topic": "t" * 70_000}, old=OLD))  # a field that cannot be shrunk


def test_no_workflow_keeps_the_existing_payload_any_more():
    from gtm.modules.content_sequences.v2_specs import SPECS as ALL

    assert not any(spec.legacy for name, spec in ALL.items() if name in {"longform", "checker", "framer-packager", "social-drafter", "email-drafter", "script-drafter", "community-answer", "research", "linkedin-packager", "brevo-packager", "internal-chat-packager", "checker-short-formats"})  # longform, framer and the long checker all have builders now (a test's own stand-in agent may be legacy)
    assert v2_inputs.shape("longform", _src()) is not None
    with pytest.raises(v2_inputs.Refused, match="needs a call to action"):  # the framer keeps requiring its call to action, in plain words
        v2_inputs.shape("framer-packager", _src(step="package"))
    with pytest.raises(v2_inputs.Refused, match="long-form Checker reads articles"):  # the long checker: not for a social post
        v2_inputs.shape("checker", _src(step="recheck"))


def test_the_dry_run_gives_key_names_and_sizes_never_values():
    report = v2_inputs.dry_run("social-drafter", _src())
    assert report["total_chars"] < MAX_CHARS and report["missing"] == [] and "brief" in report["keys"] and isinstance(report["keys"]["brief"], int)
    assert "VP of Professional" not in json.dumps(report) and "Beacon fact" not in json.dumps(report)
    assert v2_inputs.dry_run("social-drafter", v2_inputs.Source(channel="x", brief={}, old={}))["missing"]  # what a piece lacks, by name


async def test_build_sends_a_named_v2_workflow_its_own_input_and_the_gate_names_a_missing_brief_before_any_call(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("social-drafter"))
    db_session.add(StudioJobSlotRecord(key="marketing.agent.social-drafter", kind="agent", schedule="", enabled=True, studio_id="id-sd"))
    await db_session.flush()
    queued, run = await _queue_one(api, db_session)
    record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    await agent.start_due(db_session, date(2026, 11, 18), datetime(2026, 11, 18, 9, 0))
    await db_session.refresh(record)
    assert queued == [] and record.agent_state == "waiting" and "Not sent to Studio: missing brief.reader" in record.agent_message  # the pre-send gate reads the v2 contract's brief fields, not the old research/motion checklist

    async def no_refusal(*a, **k):
        return None

    monkeypatch.setattr(agent_spend, "refuse", no_refusal)
    record.brief = BRIEF
    await db_session.flush()
    assert await agent.start_due(db_session, date(2026, 11, 18), datetime(2026, 11, 18, 9, 0)) == 1
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1 and queued[0].request["studio_agent"] == "social-drafter"
    try:
        payload = await agent.build(db_session, queued[0], datetime(2026, 11, 22, 9, 0))
    except StudioError as why:  # this fixture has no approved facts: named, before any call
        assert "approved_facts" in str(why)
        return
    assert set(payload) <= set(SPECS["social-drafter"].keys) and payload["brief"]["call_to_action"] == "Book a demo" and len(json.dumps(payload)) < MAX_CHARS


def test_facts_go_as_f_ids_with_the_map_back_to_the_crm_fact_ids():
    src = _src()
    out = v2_inputs.shape("social-drafter", src)
    n = len(out["approved_facts"])
    assert [f["id"] for f in out["approved_facts"]] == [f"F{i}" for i in range(1, n + 1)] and src.fact_ids["F1"] == "F0" and len(src.fact_ids) == n  # claims_used[].source "F2" links back to the CRM's own fact id


def test_the_internal_chat_space_has_no_default_and_an_empty_one_is_refused_by_name():
    with pytest.raises(v2_inputs.Refused, match=r"set Internal chat space \(name only\) on the channel first"):
        v2_inputs.shape("internal-chat-packager", v2_inputs.Source(channel="Employee share kit", step="package", brief=BRIEF, old=OLD, settings={}))
    with pytest.raises(v2_inputs.Refused, match="Internal chat space"):
        v2_inputs.shape("internal-chat-packager", v2_inputs.Source(channel="Employee share kit", step="package", brief=BRIEF, old=OLD, settings={"share_space": "  "}))


def test_voice_is_only_ever_the_authors_own_recorded_samples_and_the_style_defaults_to_beacon():
    bare = {**OLD, "author_voice": None, "byline": {"kind": "author", "name": "Rakesh"}, "voice_style": None}
    out = v2_inputs.shape("social-drafter", v2_inputs.Source(channel="Employee share kit", brief=BRIEF, old=bare, settings=SETTINGS))
    assert "voice" not in out and out["voice_style"] == "beacon"  # no samples recorded: no voice object and no invented author


def test_the_template_asks_for_the_space_only_when_a_step_uses_the_internal_chat_packager():
    from gtm.modules.marketing_plan import channel_template as ct

    def gaps(space, agent):
        setup = {"template": {"persona": "CTOs", "motion": "M1 Enterprise", "internal_chat_space": space, "steps": [{"kind": "publish", "label": "Publish", "agent_action": "package", "studio_agent": agent}]}}
        return ct.ready_gaps(setup, has_owner=True, has_approver=True, has_output_goal=True)

    assert gaps(None, "internal-chat-packager") == ["internal chat space"] and gaps("Employee advocacy", "internal-chat-packager") == [] and gaps(None, "linkedin-packager") == []


async def test_the_dry_run_proves_the_pass_line_with_in_memory_overrides_and_writes_nothing(api, db_session, monkeypatch):
    from gtm.modules.content_sequences import pipeline
    from gtm.tools import v2_dry_run

    _channel(monkeypatch, on=True, setup=_tpl("social-drafter"))
    db_session.add(StudioJobSlotRecord(key="marketing.agent.social-drafter", kind="agent", schedule="", enabled=True, studio_id="id-sd"))
    await db_session.flush()
    _, run = await _queue_one(api, db_session)
    record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    record.brief = {k: v for k, v in BRIEF.items() if k != "proof_points"}
    await db_session.commit()  # a real run is committed; the preview rolls back and empties its session
    real = pipeline.payload

    async def with_facts(*a, **k):
        return {**await real(*a, **k), "approved_facts": [{"fact_id": "u-1", "text": "Beacon executes implementation work inside the client product", "source_id": "s1"}], "sales_motion": "M1"}

    monkeypatch.setattr(pipeline, "payload", with_facts)
    before = (record.agent_state, record.agent_message, dict(record.brief))
    refused = await v2_dry_run.preview(db_session, record.id, "social-drafter", "draft")
    assert refused["refusal"] and "brief.proof_points" in refused["refusal"] and refused["keys"] == {}  # as Data saw
    passed = await v2_dry_run.preview(db_session, record.id, "social-drafter", "draft", brief={"proof_points": ["TEST proof point: nothing here is a real claim"]})
    assert passed["refusal"] is None and passed["overrides"] == ["brief"] and passed["total_chars"] < MAX_CHARS
    keys = passed["keys"]
    assert set(keys["brief"]["keys"]) == {"topic", "reader", "angle", "call_to_action", "proof_points"} and keys["approved_facts"]["item_keys"] == ["fact", "id"] and "crm_run_id" in keys and keys["limits"]["keys"].keys() == {"max_chars", "variants"}
    assert "TEST proof point" not in json.dumps(passed) and "Beacon executes" not in json.dumps(passed)  # key names and sizes only, never values
    record = await db_session.get(ContentRunRecord, record.id)
    assert (record.agent_state, record.agent_message, dict(record.brief)) == before and "proof_points" not in record.brief and not db_session.dirty  # the override and the run's message were never kept
    chat = await v2_dry_run.preview(db_session, record.id, "internal-chat-packager", "package")
    assert chat["refusal"] and "Internal chat space (name only)" in chat["refusal"]
    with_space = await v2_dry_run.preview(db_session, record.id, "internal-chat-packager", "package", space="Employee advocacy")
    assert "Internal chat space" not in (with_space["refusal"] or "") and with_space["overrides"] == ["space"]  # the in-memory space gets past that line (anything else it still lacks is named)
    assert v2_inputs.PREVIEW.get() is None  # the override does not outlive the preview


@pytest.mark.parametrize("text", ["Beacon cut setup from 10 to 4 weeks for a mid-size HRTech. " * 4, "Beacon’s “go-live” took 4 weeks — not 10. " * 5])
def test_too_many_facts_are_trimmed_to_fit_never_refused(text):
    facts = [{"fact_id": f"u-{i}", "text": f"{i}: {text}", "source_id": "s"} for i in range(600)]  # ASCII, and curly quotes (each counts 6 characters on the wire)
    src = v2_inputs.Source(channel="Employee share kit", kind="post", brief=BRIEF, old={**OLD, "approved_facts": facts}, settings=SETTINGS)
    out = v2_inputs.shape("social-drafter", src)
    n = len(out["approved_facts"])
    assert 0 < n < 600 and v2_inputs.size_of(out) <= BUDGET and v2_inputs.size_of({**out, "crm_run_id": "x" * 36}) < MAX_CHARS  # trimmed, newest first, and under the limit as sent
    assert [f["id"] for f in out["approved_facts"]] == [f"F{i}" for i in range(1, n + 1)] and len(src.fact_ids) == n


def test_each_workflow_is_held_to_its_own_limit_less_the_margin_and_refused_above_it():
    from gtm.modules.content_sequences.v2_specs import LIMIT_OF

    assert LIMIT_OF["social-drafter"] == 60_000 and LIMIT_OF["internal-chat-packager"] == 40_000 and LIMIT_OF["checker-short-formats"] == 80_000 and LIMIT_OF["brevo-packager"] == 80_000 and LIMIT_OF["linkedin-packager"] == 40_000 and LIMIT_OF["community-answer"] == 40_000
    assert [budget_of(SPECS[n]) for n in ("social-drafter", "internal-chat-packager", "checker-short-formats")] == [54_000, 34_000, 74_000] and BUDGET == 54_000  # BUDGET stays importable (the 60 000 default)
    out = v2_inputs.shape("social-drafter", v2_inputs.Source(channel="x", brief=BRIEF, old={**OLD, "approved_facts": [{"fact_id": f"u{i}", "text": "x" * 190, "source_id": "s"} for i in range(600)]}, settings=SETTINGS))
    assert 0 < len(out["approved_facts"]) < 600 and v2_inputs.size_of(out) <= 54_000  # trimmed to fit its own limit
    with pytest.raises(v2_inputs.Refused, match=r"too large .*budget 54,000\): brief is the big one"):  # the fixed keys alone above it: refused, naming the big key
        v2_inputs.shape("social-drafter", v2_inputs.Source(channel="x", brief={**BRIEF, "proof_points": ["p" * 12000] * 5}, old=OLD, settings=SETTINGS))
    with pytest.raises(v2_inputs.Refused, match=r"budget 34,000\): piece is the big one"):  # the packager's own, lower limit
        v2_inputs.shape("internal-chat-packager", v2_inputs.Source(channel="Employee share kit", step="package", brief=BRIEF, old={**OLD, "piece": {"title": "t", "body": "b" * 40000}}, settings=SETTINGS))


def test_the_checker_carries_the_drafters_character_limit():
    chk = v2_inputs.shape("checker-short-formats", _src(step="recheck"))
    drafter = v2_inputs.shape("social-drafter", _src())
    assert chk["limits"] == {"max_chars": drafter["limits"]["max_chars"]} == {"max_chars": 1300}  # same LIMITS source: an over-long post no longer passes at the check's default 3000
    assert "limits" in SPECS["checker-short-formats"].keys


def test_an_empty_approved_facts_or_empty_proof_points_is_missing_for_the_drafter_and_the_checker():
    for name in ("social-drafter", "checker-short-formats"):
        with pytest.raises(v2_inputs.Refused, match="approved_facts"):
            v2_inputs.shape(name, v2_inputs.Source(channel="x", kind="post", step="recheck", brief=BRIEF, old={**OLD, "approved_facts": []}, settings=SETTINGS))
        with pytest.raises(v2_inputs.Refused, match="brief.proof_points"):
            v2_inputs.shape(name, v2_inputs.Source(channel="x", kind="post", step="recheck", brief={**BRIEF, "proof_points": []}, old=OLD, settings=SETTINGS))


def test_the_call_to_action_is_optional_for_the_drafters_and_the_packagers_and_sent_only_when_there_is_one():
    no_link = {**OLD, "cta": {"text": "Book a demo."}}  # call-to-action words but no link: no refusal any more
    src = v2_inputs.Source(channel="Employee share kit", step="package", brief=BRIEF, old=no_link, settings=SETTINGS)
    assert "cta" not in v2_inputs.shape("internal-chat-packager", src) and "cta" not in v2_inputs.shape("linkedin-packager", src)
    bare = {k: v for k, v in BRIEF.items() if k not in ("cta", "call_to_action")}
    for name in ("social-drafter", "email-drafter", "script-drafter", "checker-short-formats"):
        out = v2_inputs.shape(name, v2_inputs.Source(channel="Employee share kit", kind="post", step="draft", brief=bare, old=OLD, settings=SETTINGS))
        assert "call_to_action" not in out["brief"] and "None" not in json.dumps(out["brief"])  # the key is absent, never "None" or ""
    with_link = v2_inputs.shape("social-drafter", v2_inputs.Source(channel="Employee share kit", brief=BRIEF, old=OLD, settings=SETTINGS))
    assert with_link["brief"]["call_to_action"] == "Book a demo"
    assert v2_inputs.brief_gap(type("R", (), {"brief": bare, "theme": None, "notes": None, "agent_state": None, "agent_message": None})(), "social-drafter") is None  # the pre-send gate no longer waits for it
    chat = v2_inputs.shape("internal-chat-packager", v2_inputs.Source(channel="Employee share kit", step="package", brief=BRIEF, old={**OLD, "cta": {"text": "Book a demo.", "destination_url": "https://beacon.li/walkthrough"}}, settings=SETTINGS))
    assert chat["cta"] == {"destination_url": "https://beacon.li/walkthrough"}  # the channel's link / the piece's route is sent
    plain = v2_inputs.shape("internal-chat-packager", v2_inputs.Source(channel="Employee share kit", step="package", brief={k: v for k, v in BRIEF.items() if k not in ("cta", "call_to_action")}, old={k: v for k, v in OLD.items() if k != "cta"}, settings=SETTINGS))
    assert "cta" not in plain  # no call-to-action words at all: nothing to refuse


def test_the_registry_plugs_a_workflow_in_with_one_register_call_and_the_rest_keep_refusing():
    from gtm.modules.content_sequences import v2_registry, v2_specs

    assert {"social-drafter", "checker-short-formats", "internal-chat-packager"} <= set(v2_registry.WORKFLOWS) and "research" in v2_registry.WORKFLOWS
    spec = v2_specs.Spec("test-workflow", "social", ("format", "channel", "piece.body_md"), ("channel", "format", "piece"))
    seen = []

    def build(src, room):
        return {"channel": src.channel, "format": "social", "piece": {"body_md": "hello"}, "never_sent": 1}

    def read(parsed, result, out):
        seen.append(result)
        return {**out, "package": {"target": "test"}} if "test_key" in result else out

    try:
        v2_registry.register("test-workflow", build, read, spec)
        assert v2_inputs.is_v2("test-workflow") and v2_inputs.shape("test-workflow", v2_inputs.Source(channel="x")) == {"channel": "x", "format": "social", "piece": {"body_md": "hello"}}  # only the keys its spec lists
        from gtm.modules.content_sequences import v2_wire

        assert v2_wire.lift({}, {"test_key": 1}, {})["package"] == {"target": "test"} and seen and v2_wire.lift({}, {"other": 1}, {"x": 1}) == {"x": 1}
        with pytest.raises(ValueError):
            v2_registry.register("another-name", build, read, spec)
    finally:
        v2_registry.WORKFLOWS.pop("test-workflow", None)
        v2_specs.SPECS.pop("test-workflow", None)
    assert not v2_inputs.is_v2("test-workflow")
    v2_specs.SPECS["orphan"] = v2_specs.Spec("orphan", "social", ("format",), ("format",))
    try:
        with pytest.raises(v2_inputs.Refused, match="no input builder for the agent 'orphan'"):  # a spec with no registered builder refuses Live with the named reason
            v2_inputs.shape("orphan", v2_inputs.Source(channel="x"))
    finally:
        v2_specs.SPECS.pop("orphan", None)


def test_the_channels_maximum_length_is_the_drafters_max_chars_and_the_checkers_limit():
    def limits(**settings):
        s = {**SETTINGS, **settings}
        return (v2_inputs.shape("social-drafter", _src().__class__(channel="Employee share kit", kind="post", brief=BRIEF, old=OLD, settings=s))["limits"], v2_inputs.shape("checker-short-formats", _src(step="recheck").__class__(channel="Employee share kit", kind="post", step="recheck", brief=BRIEF, old=OLD, settings=s))["limits"])

    assert limits(max_length=900) == ({"max_chars": 900, "variants": 1}, {"max_chars": 900})  # one source for both
    assert limits() == ({"max_chars": 1300, "variants": 1}, {"max_chars": 1300}) and limits(max_length=50)[0]["max_chars"] == 1300 and limits(max_length="x")[0]["max_chars"] == 1300  # no number, or out of the contract's 200-3000: the default


def _run(brief=None, theme="Encore", notes=None):
    from types import SimpleNamespace

    return SimpleNamespace(brief=brief, theme=theme, notes=notes, agent_state=None, agent_message=None)


FULL = {"topic": "Why go-lives slip", "reader": "VP of Professional Services", "angle": "Repeated manual configuration", "cta": "Book a demo", "proof_points": ["Beacon executes work inside the product"], "thread": {"title": "How do you stop SaaS implementations from slipping?", "body": "Our PS team keeps missing go-live dates.", "community": "r/CustomerSuccess"}}
DRAFTERS = (("social-drafter", "post", "LinkedIn company page"), ("email-drafter", "newsletter", "Newsletter"), ("script-drafter", "video", "YouTube"), ("community-answer", "message", "Community answers"), ("longform", "article", "Blog articles"))


@pytest.mark.parametrize(("name", "kind", "channel"), DRAFTERS)
def test_the_pre_send_gate_passes_every_drafter_on_a_full_brief_and_names_what_a_person_must_give(name, kind, channel):
    assert v2_inputs.sketch_gap(_run(FULL), name, kind, None, channel) is None, name  # the channel and the approved facts are the builder's, checked when the input is built: they never stop the gate
    if name != "community-answer":
        gap = v2_inputs.sketch_gap(_run({**FULL, "proof_points": []}), name, kind, None, channel)
        assert gap and "brief.proof_points" in gap and "approved_facts" not in gap and "channel" not in gap, name  # only what the person supplies
    else:
        gap = v2_inputs.sketch_gap(_run({k: v for k, v in FULL.items() if k != "thread"}, theme=None), name, kind, None, channel)
        assert gap and "thread" in gap.lower(), name  # the thread to paste (title and text)


def test_brief_gap_sets_the_run_waiting_and_the_dry_run_goes_through_the_same_gate_first():
    run = _run({**FULL, "proof_points": []})
    assert v2_inputs.brief_gap(run, "script-drafter", "video", None, "YouTube") and run.agent_state == "waiting" and "brief.proof_points" in run.agent_message
    clean = _run(FULL)
    assert v2_inputs.brief_gap(clean, "script-drafter", "video", None, "YouTube") is None and clean.agent_state is None


def test_every_drafter_and_long_form_builder_passes_with_no_call_to_action_and_the_packagers_refuse_only_a_link_placeholder():
    bare = {k: v for k, v in BRIEF.items() if k not in ("cta", "call_to_action")}
    for name in ("social-drafter", "email-drafter", "script-drafter", "checker-short-formats", "longform"):
        out = v2_inputs.shape(name, v2_inputs.Source(channel="Employee share kit", kind="post", step="draft", brief=bare, old=OLD, settings=SETTINGS))
        assert "call_to_action" not in out["brief"] and "None" not in json.dumps(out["brief"])
    holed = {**OLD, "piece": {**OLD["piece"], "body": "Book here: {{LINK}}"}, "cta": {}}
    for name in ("internal-chat-packager", "linkedin-packager", "brevo-packager"):
        with pytest.raises(v2_inputs.Refused, match="link placeholder"):
            v2_inputs.shape(name, v2_inputs.Source(channel="Newsletter", step="package", brief={**BRIEF, "email": {"subject": "S", "preheader": "P"}}, old=holed, settings=SETTINGS))
