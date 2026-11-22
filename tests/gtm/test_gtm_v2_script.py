"""Script Drafter (YouTube, Prebuilt demo videos): the input from the contract, the answer read as a draft, refusals before any call. Pure: no database, no network, nothing sent."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import v2_inputs, v2_script, v2_wire
from gtm.modules.content_sequences.v2_specs import MAX_CHARS, SPECS

BRIEF = {"topic": "Why enterprise SaaS implementations run late", "reader": "VP of Professional Services", "angle": "Late go-lives come from repeated manual configuration", "cta": "See how Beacon executes configuration work", "proof_points": ["Beacon executes work inside the product"],
         "notes": "internal", "planned_on": "2026-11-23", "timing": "x", "by_hand": True}
FACTS = [{"fact_id": f"u{i}", "text": f"Beacon fact {i}: " + "x" * 700, "source_id": "s"} for i in range(120)]
OLD = {"approved_facts": FACTS, "client_permissions": [], "voice_style": "founder", "site_map": [{"u": "x" * 700}] * 50, "source_library": [{"url": "https://beacon.li", "title": "t", "summary": "s"}],
       "author_voice": {"samples": [{"text": "We ship. Then we explain."}]}, "byline": {"kind": "author", "name": "Rakesh"}}

# the contract's real Script Drafter answer (strings cut as in the hand-off doc, every key kept)
REAL = {"workflow": "Mkt v2 Script Drafter", "crm_run_id": "real-script-1", "status": "succeeded", "errors": [], "contract_version": "1.0", "usage": {"agent_calls": 1},
        "result": {"title": "Why enterprise SaaS implementations run late", "hook": "Your go-live slipped again. The plan was fine.",
                   "scenes": [{"n": 1, "spoken": "Your go-live slipped again. The plan was fine.", "on_screen": "The plan was fine.", "visual_note": "Founder to camera.", "seconds": 8},
                              {"n": 2, "spoken": "The configuration work repeats on every project.", "on_screen": "", "visual_note": "Timeline", "seconds": 30}],
                   "cta": "See how Beacon executes configuration work inside your product.", "total_seconds": 38, "spoken_word_count": 17,
                   "claims_used": [{"claim": "Beacon is an AI implementation platform", "source": "F1"}], "open_questions": ["Is the founder on camera?"], "markers_left": False, "truncated": False}}


def _src(**more) -> v2_inputs.Source:
    return v2_inputs.Source(channel="YouTube", channel_type="script", step="draft", brief=BRIEF, theme="T", kind="video", old=OLD, **more)


def test_input_is_the_contracts_script_shape_under_the_limit():
    out = v2_script.build(_src())
    spec = SPECS["script-drafter"]
    assert set(out) <= set(spec.keys) and not v2_inputs.missing(spec, out)
    assert out["format"] == "script" and out["limits"] == {"max_seconds": 120} and out["channel"] == "YouTube"
    assert out["brief"]["call_to_action"] == "See how Beacon executes configuration work" and set(out["approved_facts"][0]) == {"id", "fact"}
    assert out["voice"] == {"author": "Rakesh", "samples": ["We ship. Then we explain."]} and "voice_style" not in out
    assert v2_inputs.size_of(out) < MAX_CHARS
    for dropped in ("site_map", "source_library", "notes", "timing", "planned_on", "by_hand"):
        assert dropped not in json.dumps(out)


def test_no_recorded_samples_means_no_voice_and_no_invented_author():
    old = {**OLD, "author_voice": {}}
    assert "voice" not in v2_script.build(v2_inputs.Source(channel="Prebuilt demo videos", step="draft", brief=BRIEF, kind="video", old=old))


@pytest.mark.parametrize("seconds,expected", [(None, 120), ("", 120), (90, 90), ("45", 45), (20, 20), (600, 600)])
def test_the_length_limit(seconds, expected):
    assert v2_script.build(_src(settings={"max_seconds": seconds}))["limits"] == {"max_seconds": expected}


@pytest.mark.parametrize("seconds", [5, 19, 601, 9999, "long", -3])
def test_a_length_outside_20_to_600_is_refused_before_any_call(seconds):
    with pytest.raises(v2_inputs.Refused, match="between 20 and 600"):
        v2_script.build(_src(settings={"max_seconds": seconds}))


@pytest.mark.parametrize("gone", ["topic", "reader", "angle", "cta", "proof_points"])
def test_a_missing_brief_field_is_named(gone):
    brief = {k: v for k, v in BRIEF.items() if k != gone}
    brief["notes"] = ""
    src = v2_inputs.Source(channel="YouTube", step="draft", brief=brief, theme=None, kind="video", old=OLD)
    with pytest.raises(v2_inputs.Refused, match="brief\\."):
        v2_script.build(src)


def test_proof_points_that_are_blank_count_as_missing():
    src = v2_inputs.Source(channel="YouTube", step="draft", brief={**BRIEF, "proof_points": ["", "  "]}, kind="video", old=OLD)
    with pytest.raises(v2_inputs.Refused, match="brief.proof_points"):
        v2_script.build(src)


def test_no_approved_facts_is_refused_and_oversize_facts_are_trimmed_not_refused():
    with pytest.raises(v2_inputs.Refused, match="approved_facts"):
        v2_script.build(v2_inputs.Source(channel="YouTube", step="draft", brief=BRIEF, kind="video", old={**OLD, "approved_facts": []}))
    assert len(v2_script.build(_src())["approved_facts"]) < len(FACTS)  # ~90 000 characters of facts, newest first, capped to fit


def test_the_real_answer_becomes_a_draft_laid_out_scene_by_scene():
    draft = v2_script.read(REAL["result"])
    assert draft is not None and draft.title == "Why enterprise SaaS implementations run late" and not draft.truncated and draft.markers_left == []
    assert draft.body.startswith("# Why enterprise SaaS implementations run late") and "**Scene 1** (8 s)" in draft.body and "On screen: The plan was fine." in draft.body
    assert "Visual: Timeline" in draft.body and "On screen: \n" not in draft.body and "**Call to action:** See how Beacon" in draft.body and draft.body.endswith("Total: about 38 seconds")
    assert "Claims used: Beacon is an AI implementation platform" in draft.history and "Open questions: Is the founder on camera?" in draft.history and "Warning" not in draft.history


def test_it_goes_through_the_existing_wire_unchanged():
    out = v2_wire.lift({"status": "succeeded", "errors": []}, REAL["result"], {})
    assert out["draft"]["body"] and out["draft"]["title"]  # the registry calls v2_script.read for this workflow (the social lift finds no posts[])
    assert v2_script.read(REAL["result"]).body


def test_over_the_limit_and_mismatched_totals_warn_but_still_draft():
    result = {**REAL["result"], "total_seconds": 150}
    draft = v2_script.read(result, max_seconds=120)
    assert draft is not None and "runs 30 seconds over the 120 second limit" in draft.history and "add up to 38 seconds but the total says 150" in draft.history


def test_truncated_and_leftover_markers_are_flagged():
    assert v2_script.read({**REAL["result"], "truncated": True}).truncated is True
    assert v2_script.read({**REAL["result"], "markers_left": True}).markers_left == ["Placeholders are still in the script"]
    marked = v2_script.read({**REAL["result"], "markers_left": ["[to confirm] number"]})
    assert marked.markers_left == ["[to confirm] number"] and "Markers left in the script" in marked.history


@pytest.mark.parametrize("result", [None, {}, [], "x", {"scenes": []}, {"scenes": "none"}, {"scenes": [{"n": 1, "spoken": "  "}]}, {"scenes": [None, 3]}, {"title": "T", "hook": "H"}])
def test_an_empty_or_odd_answer_is_no_script_never_an_error(result):
    assert v2_script.read(result) is None and v2_script.spoken_text(result) == ""


def test_title_falls_back_to_hook_then_topic_and_total_to_the_scene_sum():
    scenes = [{"n": 1, "spoken": "Hello.", "seconds": 5}, {"n": 2, "spoken": "Bye.", "seconds": 7}]
    assert v2_script.read({"scenes": scenes, "hook": "A hook"}).title == "A hook"
    draft = v2_script.read({"scenes": scenes}, topic="Topic")
    assert draft.title == "Topic" and "Total: about 12 seconds" in draft.body and "Length: 12 seconds" in draft.history


def test_spoken_text_is_only_what_is_said():
    assert v2_script.spoken_text(REAL["result"]) == "Your go-live slipped again. The plan was fine.\nThe configuration work repeats on every project."
