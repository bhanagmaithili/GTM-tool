"""The long-form Checker's input and answer (hand H5c, 22 Nov 2026): Blog, Comparison, Pillar and Case studies get the lean input, not the old 42-key pipeline payload; a missing field is named before any call; a case study carries its
customer, that customer's facts and permissions, and never the name of a customer who may not be named. Pure: no database, no Studio call."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import v2_casestudy, v2_checker, v2_inputs
from gtm.modules.content_sequences.v2_inputs import Refused, Source
from gtm.modules.content_sequences.v2_specs import SPECS

LONG = "x" * 700
BODY = "Enterprise SaaS implementations run late because teams repeat the same manual configuration.\n\n## Why\n\nHandoffs take time."
FACTS = [{"fact_id": f"id-{i}", "text": f"Beacon fact number {i}.", "source_id": f"s{i}"} for i in range(1, 7)]
AUDIT = {"facts": [{"fact_id": "id-5", "display_name": "Acme Corp"}, {"fact_id": "id-2", "display_name": "Acme Corp"}, {"fact_id": "id-1", "display_name": "Beacon"}, {"fact_id": "id-3", "display_name": "Other Co"}]}
PERMISSIONS = [{"client": "Acme Corp", "name_ok": True, "quote_ok": True, "numbers_ok": True, "logo_ok": False, "notes": "Logo not agreed"}, {"client": "Other Co", "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}]
BRIEF = {"topic": "Why enterprise SaaS implementations run late", "reader": "VP of Professional Services", "angle": "Late go-lives come from repeated manual configuration", "cta": "Book a walkthrough",
         "proof_points": ["Beacon executes work inside the product"], "notes": "internal only", "planned_on": "2026-11-23", "hand_keywords": ["a"]}  # fmt: skip
# The real answer from the Marketing agent's contract extract (MKT-V2-INPUT-CONTRACT-22NOV.md), every key kept.
ANSWER = {"workflow": "Mkt v2 Checker", "crm_run_id": "fx-chk-real-1", "status": "succeeded", "errors": [], "contract_version": "1.0", "usage": {"agent_calls": 1}, "result": {
    "verdict": "fail",
    "checks": [{"id": "shape", "result": "fail", "detail": "Leftover markers remain in the body: '[to confirm]' in 'We do not have...", "fix": "Remove or resolve every bracketed marker"}, {"id": "length", "result": "pass", "detail": "2,140 words"},
               {"id": "structure", "result": "pass", "detail": "ok"}, {"id": "links", "result": "pass", "detail": "ok"}, {"id": "voice", "result": "warn", "detail": "Two sentences read as marketing copy", "fix": "Cut them."}, {"id": "facts", "result": "pass", "detail": "ok"}],
    "claims": [{"claim": "Beacon.li is an implementation automation platform for enterprise SaaS", "supported": True, "source": "approved_facts[0]"}, {"claim": "Automation reduces manual configuration steps", "supported": False, "source": None}],
    "open_questions": ["Can the proof point 'Automation reduces manual configuration steps' be backed by an approved fact?"]}}  # fmt: skip


def _old(kind="article", **more) -> dict:
    return {"approved_facts": FACTS, "client_permissions": PERMISSIONS, "claims_audit_inputs": AUDIT, "accounts": [], "site_map": [{"u": LONG}] * 50, "source_library": [{"url": LONG}] * 20, "competitor_claims": [{"c": LONG}] * 20,
            "registry_overlap": [{"r": LONG}] * 20, "request": {"theme": "x"}, "piece": {"title": "Why go-lives slip", "body": BODY, "kind": kind, "channel": "Blog"}, **more}  # fmt: skip


def _src(kind="article", channel="Blog", brief=BRIEF, **old) -> Source:
    return Source(channel=channel, channel_type="article", step="recheck", brief=brief, theme="Encore", kind=kind, old=_old(kind, **old))


def test_before_this_hand_the_long_checker_had_no_builder_and_kept_the_old_payload():
    assert v2_inputs.shape("checker", _src()) is not None and not SPECS["checker"].legacy  # integrated: the registry builds it (before: no builder, the 42-key payload went)
    assert v2_checker.SPEC.name == v2_checker.NAME == "checker" and not v2_checker.SPEC.legacy


def test_the_checker_gets_exactly_its_keys_and_nothing_of_the_old_payload():
    src = _src()
    out = v2_checker.build(src)
    assert set(out) == {"channel", "channel_type", "step", "format", "piece", "brief", "approved_facts", "client_permissions", "limits"} and set(out) <= set(v2_checker.SPEC.keys)
    assert out["piece"] == {"title": "Why go-lives slip", "body_md": BODY} and (out["format"], out["step"], out["channel"]) == ("article", "check", "Blog")  # the contract's step word, not the CRM's stage name
    assert out["brief"] == {"topic": BRIEF["topic"], "reader": BRIEF["reader"], "angle": BRIEF["angle"], "call_to_action": "Book a walkthrough", "proof_points": BRIEF["proof_points"]}  # cta -> call_to_action; the CRM's own keys never go
    assert out["approved_facts"][0] == "Beacon fact number 1." and len(out["approved_facts"]) == 6 and src.fact_ids["approved_facts[0]"] == "id-1"  # plain strings, as the real sample; a claim's source "approved_facts[0]" links back
    assert out["client_permissions"] == PERMISSIONS and out["limits"] == {"max_words": 3000}
    text = json.dumps(out)
    assert not any(f'"{gone}"' in text for gone in ("site_map", "source_library", "competitor_claims", "registry_overlap", "request", "accounts", "claims_audit_inputs", "notes\": \"internal", "planned_on", "hand_keywords"))
    assert v2_inputs.size_of(out) < 20_000 and not v2_checker.missing(out)  # an ordinary piece is small; the Checker's own limit is 80,000


@pytest.mark.parametrize("kind,fmt", [("article", "article"), ("page", "page"), ("listing", "page"), ("comparison_page", "comparison")])
def test_each_long_form_kind_goes_under_studios_own_format_word(kind, fmt):
    out = v2_checker.build(_src(kind))
    assert out["format"] == fmt and set(out["piece"]) == {"title", "body_md"} and v2_checker.handles(kind)


def test_the_one_switch_sends_the_facts_as_id_and_fact_objects_instead(monkeypatch):
    monkeypatch.setattr(v2_checker, "FACTS_AS", "objects")
    src = _src()
    out = v2_checker.build(src)
    assert out["approved_facts"][0] == {"id": "F1", "fact": "Beacon fact number 1."} and src.fact_ids == {f"F{i}": f"id-{i}" for i in range(1, 7)}


def test_the_voice_and_the_checkers_own_brief_note_go_only_when_the_crm_has_them():
    assert "voice" not in v2_checker.build(_src()) and "notes" not in v2_checker.build(_src())["brief"]  # nothing invented; the slot's own notes ("internal only") never go
    src = _src("comparison_page", voice_style="founder", voice_style_label="Founder voice")
    src.settings["brief_notes"] = "A rival's fact that is not in approved_facts must read 'Not stated publicly'."
    out = v2_checker.build(src)
    assert out["voice"] == {"tone": "Founder voice"} and out["brief"]["notes"] == src.settings["brief_notes"] and "internal only" not in json.dumps(out)
    src.settings["voice"] = {"tone": "plain, direct, no hype", "person": "we", "other": "x"}
    assert v2_checker.build(src)["voice"] == {"tone": "plain, direct, no hype", "person": "we"}


def test_a_short_format_piece_is_not_this_checkers():
    assert not v2_checker.handles("post") and not v2_checker.handles(None)
    with pytest.raises(Refused, match="reads articles, pages, comparison pages and case studies, not a 'post'"):
        v2_checker.build(_src("post"))


@pytest.mark.parametrize("change,named", [
    ({"approved_facts": []}, "missing approved_facts"), ({"piece": {"title": "T", "body": "  ", "kind": "article"}}, "missing piece.body_md"), ({"piece": {"title": "", "body": BODY, "kind": "article"}}, "missing piece.title"),
])  # fmt: skip
def test_an_empty_required_input_is_refused_by_name_before_any_call(change, named):
    with pytest.raises(Refused, match=named) as refused:
        v2_checker.build(_src(**change))
    assert str(refused.value).startswith("Not sent to Studio:") and "Nothing was spent" in str(refused.value)


def test_an_empty_proof_points_list_or_a_brief_with_nothing_in_it_is_refused_by_name():
    with pytest.raises(Refused, match=r"missing brief\.proof_points"):
        v2_checker.build(_src(brief={**BRIEF, "proof_points": []}))
    with pytest.raises(Refused, match=r"missing brief\.reader; brief\.angle; brief\.proof_points"):
        v2_checker.build(_src(brief={}))  # the topic falls back to the run's theme; the rest need a person


def test_facts_are_trimmed_to_fit_and_a_text_too_long_to_check_is_refused():
    many = [{"fact_id": f"id-{i}", "text": f"Beacon fact number {i}: {LONG}", "source_id": f"s{i}"} for i in range(200)]  # ~145,000 characters of facts
    piece = {"title": "Pillar", "body": "word " * 6000, "kind": "page"}  # a 6,000-word pillar page, the Longform maximum: 30,000 characters
    src = _src("page", approved_facts=many, piece=piece)
    out = v2_checker.build(src)
    assert 0 < len(out["approved_facts"]) < len(many) and 20_000 < v2_inputs.size_of(out) <= v2_checker.BUDGET < v2_checker.STUDIO_MAX == 80_000 and len(src.fact_ids) == len(out["approved_facts"])  # over the old flat 20,000, under the Checker's own limit
    assert len(out["approved_facts"]) > 50  # the text is counted once now: the room left goes to facts
    with pytest.raises(Refused, match="too long to check in one call"):
        v2_checker.build(_src("page", piece={"title": "Pillar", "body": "word " * 16000, "kind": "page"}))


def test_a_channels_own_word_limit_wins_over_the_default():
    src = _src()
    src.settings["max_words"] = 2500
    assert v2_checker.build(src)["limits"] == {"max_words": 2500}


def _case(accounts=({"id": "acc-1", "name": "Acme Corp"},), **old) -> Source:
    return _src("case_study", channel="Case studies", accounts=list(accounts), **old)


def test_a_case_study_carries_its_customer_their_own_facts_first_and_what_they_allowed():
    src = _case()
    out = v2_checker.build(src)
    assert out["format"] == "case_study"
    assert out["customer"] == {"name": "Acme Corp", "named": True, "permissions": {"name_ok": True, "quote_ok": True, "numbers_ok": True, "logo_ok": False}, "notes": "Logo not agreed", "fact_ids": ["approved_facts[0]", "approved_facts[1]"]}
    assert [src.fact_ids[f] for f in out["customer"]["fact_ids"]] == ["id-2", "id-5"] and out["approved_facts"][:2] == ["Beacon fact number 2.", "Beacon fact number 5."] and len(out["approved_facts"]) == 6  # Acme's two facts first, then the rest in the CRM's order
    assert out["client_permissions"] == [{"client": "Acme Corp", "name_ok": True, "quote_ok": True, "numbers_ok": True, "logo_ok": False, "notes": "Logo not agreed"}]  # only this customer's


def test_a_customer_who_may_not_be_named_is_never_named():
    # Not marked anonymised (the payload still carries the real name), but no permission to name them: the name does not go.
    quiet = [{"client": "Acme Corp", "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}]
    out = v2_checker.build(_case(client_permissions=quiet))
    assert out["customer"]["name"] == "a customer" and out["customer"]["named"] is False and out["customer"]["permissions"]["name_ok"] is False
    assert "Acme" not in json.dumps({k: out[k] for k in ("customer", "client_permissions")})
    # Anonymised in the CRM: the payload already says "a customer" everywhere, and a stale name_ok cannot name them.
    hidden = _case(accounts=({"id": "acc-1", "name": "a customer"},), client_permissions=[{"client": "a customer", "name_ok": True, "quote_ok": True, "numbers_ok": True, "logo_ok": False, "notes": ""}],
                   claims_audit_inputs={"facts": [{"fact_id": "id-2", "display_name": "a customer"}]})  # fmt: skip
    out = v2_checker.build(hidden)
    assert (out["customer"]["name"], out["customer"]["named"], out["client_permissions"][0]["name_ok"]) == ("a customer", False, False) and out["customer"]["fact_ids"] == ["approved_facts[0]"]


@pytest.mark.parametrize("change,says", [
    ({"accounts": ()}, v2_casestudy.NO_CUSTOMER),
    ({"claims_audit_inputs": {"facts": [{"fact_id": "id-3", "display_name": "Other Co"}]}}, "there is no approved fact about Acme Corp yet"),
    ({"client_permissions": []}, "no permission is on record for this customer"),
])  # fmt: skip
def test_a_case_study_missing_its_customer_their_facts_or_their_permission_is_refused_and_says_what_a_person_must_add(change, says):
    with pytest.raises(Refused) as refused:
        v2_checker.build(_case(**change))
    assert says in str(refused.value) and "Nothing was spent" in str(refused.value)
    assert v2_casestudy.is_case_study(_case()) and not v2_casestudy.is_case_study(_src())


def test_the_real_answer_becomes_the_crms_check_with_the_problem_rows_and_the_unsupported_claim():
    check = v2_checker.read(ANSWER)
    assert check["verdict"] == "fail" and len(check["checks"]) == 7 and check["open_questions"] == ANSWER["result"]["open_questions"]
    shape, voice, claims = check["checks"][0], check["checks"][4], check["checks"][-1]
    assert shape["flags"] == [{"issue": ANSWER["result"]["checks"][0]["detail"], "fix": "Remove or resolve every bracketed marker"}] and voice["flags"][0]["fix"] == "Cut them."
    assert claims["id"] == "claims" and [f["evidence"] for f in claims["flags"]] == ["Automation reduces manual configuration steps"] and "flags" not in check["checks"][1]
    assert "2 of 6 checks need attention" in check["summary"] and v2_checker.problem(ANSWER) is None
    assert v2_checker.read(ANSWER["result"]) == check  # the result alone reads the same
    assert v2_checker.read({**ANSWER, "result": {**ANSWER["result"], "verdict": "warn"}})["verdict"] == "flag"


def test_a_line_no_approved_fact_supports_is_always_flagged_with_the_line_quoted():
    check = v2_checker.read(ANSWER)
    assert check["unsupported_lines"] == ["Automation reduces manual configuration steps"] == v2_checker.unsupported_lines(check)
    flag = check["checks"][-1]["flags"][0]
    assert flag["evidence"] == "Automation reduces manual configuration steps" and "Not supported by an approved fact" in flag["issue"] and flag["fix"]
    # Even when the Checker itself says pass: an unsupported line lowers it to flag, and the line is still quoted.
    lenient = {**ANSWER, "result": {**ANSWER["result"], "verdict": "pass", "checks": [{"id": "shape", "result": "pass", "detail": "ok"}]}}
    check = v2_checker.read(lenient)
    assert check["verdict"] == "flag" and "1 line not supported by an approved fact" in check["summary"] and check["checks"][-1]["flags"][0]["evidence"] == "Automation reduces manual configuration steps"
    # Every claim supported: a pass stays a pass, with nothing quoted.
    clean = {**ANSWER, "result": {"verdict": "pass", "checks": [], "claims": [{"claim": "Beacon runs inside the product", "supported": True, "source": "approved_facts[0]"}], "open_questions": []}}
    assert (v2_checker.read(clean)["verdict"], v2_checker.read(clean)["unsupported_lines"]) == ("pass", [])


def test_a_failed_or_fail_fast_answer_is_no_check_and_says_why():
    failed = {"workflow": "Mkt v2 Checker", "crm_run_id": "r1", "status": "failed", "errors": ["field: approved_facts"], "contract_version": "1.0", "result": {}, "usage": {"agent_calls": 0}}
    assert v2_checker.read(failed) is None and "approved_facts" in v2_checker.problem(failed)
    assert v2_checker.read(None) is None and v2_checker.read({"result": {"checks": []}}) is None  # no verdict, no check: the piece is never stamped as checked


def test_the_dry_run_shows_key_names_and_sizes_and_never_a_value():
    seen = v2_checker.dry_run(_case())
    assert set(seen["keys"]) == {"channel", "channel_type", "step", "format", "piece", "brief", "approved_facts", "client_permissions", "limits", "customer"} and seen["refusal"] is None and seen["missing"] == []
    assert seen["counted_by_studio"] == seen["total_chars"] and seen["limit"] == 80_000  # counted once since the Marketing agent's fix
    assert not any(word in json.dumps(seen) for word in ("Acme", "Enterprise SaaS", "Beacon fact"))
    refused = v2_checker.dry_run(_case(accounts=()))
    assert refused["refusal"] == v2_casestudy.NO_CUSTOMER and refused["keys"] == {}


def test_proof_text_alone_gives_the_checkers_proof_points_and_labels_still_work():
    claims = ["Beacon executes work inside the product", "Automation removes manual steps"]
    only_text = {**{k: v for k, v in BRIEF.items() if k != "proof_points"}, "proof_text": claims}  # before: Refused 'missing brief.proof_points'
    assert v2_checker.build(_src(brief=only_text))["brief"]["proof_points"] == claims
    assert v2_checker.build(_src(brief={**BRIEF, "proof_text": claims}))["brief"]["proof_points"] == claims
    assert v2_checker.build(_src())["brief"]["proof_points"] == BRIEF["proof_points"]
    with pytest.raises(Refused, match=r"missing brief\.proof_points"):
        v2_checker.build(_src(brief={**only_text, "proof_text": []}))
