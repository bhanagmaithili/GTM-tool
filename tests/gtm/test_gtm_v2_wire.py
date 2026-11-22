"""Hand B's readers (v2_results) wired into the CRM's answer shape (v2_wire, via agent_contract.normalise), with the real v2 envelopes of the ESK three from the contract extract (MKT-V2-INPUT-CONTRACT-22NOV.md)."""
from __future__ import annotations

from gtm.modules.content_sequences import agent_contract, checker, pipeline


def _env(name, result, status="succeeded", errors=None, calls=1):
    return {"workflow": f"Mkt v2 {name}", "crm_run_id": "r1", "status": status, "errors": errors or [], "contract_version": "1.0", "result": result, "usage": {"agent_calls": calls}}


SOCIAL = _env("Social Drafter", {"posts": [{"label": "Founder draft: late go-lives come from repeated config work", "text": "Your go-live is late. The plan was fine.\n\nMost enterprise SaaS implementations slip.", "hook": "Your go-live is late. The plan was fine.", "hashtags": ["#Implementation"], "char_count": 875,
                                             "claims_used": [{"claim": "Beacon executes work inside the client product", "source": "F2"}]}, {"label": "Variant B", "text": "Second variant"}], "open_questions": ["Voice sample was one line only."], "markers_left": ["[to confirm]"], "truncated": False})
CHECK = _env("Checker", {"verdict": "fail", "checks": [{"id": "shape", "result": "fail", "detail": "Leftover markers remain in the body: '[to confirm]'", "fix": "Remove every bracketed marker"}, {"id": "c2", "result": "pass", "detail": "ok", "fix": ""}],
                         "claims": [{"claim": "Beacon.li is an implementation automation platform", "supported": True, "source": "F1"}], "open_questions": ["Can the proof point be supported?"]})
CHAT = _env("Internal Chat Packager", {"package": {"target": "internal-chat", "space": {"name": "Employee advocacy"}, "message_text": "Please share this post this week.", "captions": [{"label": "Caption A", "text": "Your go-live is late."}], "how_to_share": ["Open the link above."], "link": {"url": "https://beacon.li/x"}}, "blocked": False})
BLOCKED = _env("Internal Chat Packager", {"blocked": True}, status="partial", errors=["package: blocked: the text still has [to confirm]"])


def test_the_social_post_becomes_the_draft_and_is_never_refused_for_a_missing_title():
    found = pipeline.answer(SOCIAL)
    drafts, notes = pipeline.draft_of(found)
    assert drafts[0]["body"].startswith("Your go-live is late.") and drafts[0]["title"].startswith("Founder draft")
    assert "Variant 2" in notes and "Open questions" in notes  # extra variants and questions go to the run's notes, not to a check
    assert agent_contract.answer_problem(agent_contract.CONTRACTS[("draft", "piece")], found, drafts[0], None) is None
    bare = pipeline.answer(_env("Social Drafter", {"posts": [{"text": "A short one-line post with no label or hook"}]}))
    assert pipeline.draft_of(bare)[0][0]["title"].startswith("A short one-line post") and agent_contract.answer_problem(agent_contract.CONTRACTS[("draft", "piece")], bare, pipeline.draft_of(bare)[0][0], None) is None


def test_a_cut_off_social_answer_is_not_a_draft():
    cut = pipeline.answer(_env("Social Drafter", {"posts": [{"text": "half"}], "truncated": True}))
    assert agent_contract.answer_problem(agent_contract.CONTRACTS[("draft", "piece")], cut, pipeline.draft_of(cut)[0][0], None).startswith("Studio's answer was cut off")


def test_the_checkers_verdict_flags_claims_and_questions_reach_the_check_result():
    checked = checker.parse(pipeline.answer(CHECK))
    assert checked["verdict"] == "fail" and any("Leftover markers" in i["rule"] for i in checked["issues"]) and "claims" in str(checked["raw"])


def test_a_package_is_kept_whole_and_a_blocked_one_is_partial_with_its_reason_never_a_package():
    found = pipeline.answer(CHAT)
    assert pipeline.package_of(found)["message_text"].startswith("Please share") and pipeline.failure(found) is None
    blocked = pipeline.answer(BLOCKED)
    assert pipeline.package_of(blocked) is None and "package: blocked: the text still has [to confirm]" in pipeline.failure(blocked)
    silent = pipeline.answer(_env("Internal Chat Packager", {}))  # succeeded with no package: never the raw envelope
    assert pipeline.package_of(silent) is None


def test_the_drafters_notes_are_never_a_check_so_a_real_draft_can_be_re_checked():
    from datetime import datetime
    from types import SimpleNamespace

    from gtm.modules.content_sequences import recheck

    found = pipeline.answer(SOCIAL)
    drafts, notes = pipeline.draft_of(found)
    assert drafts[0]["check"] == "" and checker.parse(found) is None  # hashtags, open questions, markers: not a check
    assert "Variant 2" in notes and "Open questions" in notes  # they go to the run's notes text instead
    piece = SimpleNamespace(body=drafts[0]["body"], check_verdict=None, check_issues=[], check_raw=None, check_at=None)
    checker.apply(piece, checker.parse(found), datetime(2026, 11, 22, 9, 0))
    assert piece.check_raw is None and not recheck.already_checked(piece) and not recheck.stale(piece)  # "not run yet", and Re-check is allowed
    # an older stamp without a verdict (the bug as it was stored) also counts as not checked
    stamped = SimpleNamespace(body="x", check_verdict=None, check_raw={"text": "notes", "_crm": {"body_sha": checker.body_sha("x")}})
    assert not recheck.already_checked(stamped) and not recheck.stale(SimpleNamespace(body="changed", check_verdict=None, check_raw=stamped.check_raw))
    # a real checker answer sets the verdict: the same text is then SAME, an edit is stale
    checker.apply(piece, checker.parse(pipeline.answer(CHECK)), datetime(2026, 11, 22, 9, 5))
    assert piece.check_verdict == "fail" and recheck.already_checked(piece) and not recheck.stale(piece)
    piece.body += " edited"
    assert not recheck.already_checked(piece) and recheck.stale(piece)


def test_the_flagged_check_names_the_failed_checks_the_unsupported_claim_and_the_fix():
    from gtm.modules.content import check_rows

    env = _env("Checker", {"verdict": "flag", "checks": [{"id": "shape", "result": "warn", "detail": "Leftover marker '[to confirm]' in the body", "fix": "Remove the marker"}, {"id": "c2", "result": "pass", "detail": "ok", "fix": ""}],
                           "claims": [{"claim": "Beacon cuts setup by 60%", "supported": False, "source": "F3"}, {"claim": "Beacon is an automation platform", "supported": True, "source": "F1"}], "open_questions": []})
    rows = check_rows.rows(pipeline.answer(env)["check"]["checks"])
    bad = [r for r in rows if r["result"] in ("warn", "fail")]
    assert [r["id"] for r in bad] == ["shape", "claims"] and bad[0]["flags"][0]["fix"] == "Remove the marker" and "[to confirm]" in bad[0]["flags"][0]["issue"]
    flag = bad[1]["flags"][0]
    assert flag["evidence"] == "Beacon cuts setup by 60%" and "F3" in flag["issue"] and flag["fix"].startswith("Add an approved fact")  # the claim text, its source and what to do; the supported claim has no row
    assert [r["id"] for r in rows if r["result"] == "pass"] == ["c2"]


def test_a_test_piece_keeps_its_tag_when_the_agents_title_drops_it():
    from types import SimpleNamespace

    from gtm.modules.content_sequences import v2_inputs

    marked = SimpleNamespace(brief={"topic": "TEST: late go-lives"}, theme=None)
    assert v2_inputs.keep_test_tag(marked, "Why go-lives slip") == "[TEST] Why go-lives slip" and v2_inputs.keep_test_tag(marked, "[TEST] Why go-lives slip") == "[TEST] Why go-lives slip"
    assert v2_inputs.keep_test_tag(SimpleNamespace(brief={"topic": "Why go-lives slip"}, theme="Encore"), "Why go-lives slip") == "Why go-lives slip" and v2_inputs.keep_test_tag(SimpleNamespace(brief=None, theme="TEST Encore"), "A title") == "[TEST] A title"


def test_the_long_checker_never_reads_clean_when_a_line_is_unsupported():
    env = _env("Checker", {"verdict": "pass", "checks": [{"id": "c1", "result": "pass", "detail": "ok", "fix": ""}], "claims": [{"claim": "Beacon cuts setup by 60%", "supported": False, "source": "approved_facts[2]"}], "open_questions": []})
    got = pipeline.answer(env)["check"]
    assert got["verdict"] == "flag" and got["unsupported_lines"] == ["Beacon cuts setup by 60%"] and "not supported" in got["summary"]  # pass lowered to flag
    short = pipeline.answer({**env, "workflow": "Mkt v2 Checker Short Formats"})["check"]
    assert short["verdict"] == "pass"  # the short-format checker is read as before


def test_the_facts_a_draft_used_land_on_the_piece_through_the_f_id_map():
    from types import SimpleNamespace

    from gtm.modules.content_sequences import v2_inputs

    parsed = pipeline.answer(SOCIAL)
    assert parsed["claim_sources"] == ["F2"]
    studio = SimpleNamespace(request={"fact_ids": {"F1": "fact-uuid-1", "F2": "fact-uuid-2"}})
    run, piece = SimpleNamespace(brief=None, theme=None), SimpleNamespace(fact_ids=[], title="")
    v2_inputs.keep_from_answer(run, studio, parsed)
    assert studio.request["claim_fact_ids"] == ["fact-uuid-2"]
    assert v2_inputs.land(run, studio, piece, "A title") == "A title" and piece.fact_ids == ["fact-uuid-2"]  # "an approved fact" now counts as the piece's source
    v2_inputs.land(run, studio, piece, "Again")
    assert piece.fact_ids == ["fact-uuid-2"]  # once
