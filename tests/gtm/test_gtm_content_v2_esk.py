"""Marketing v2 Studio answers (contract_version 1.0): the pure readers in content_sequences/v2_results.py, against envelopes shaped like the contract's REAL sample answers (every key kept; long strings written out).
Also records why they are needed: today's pipeline reader finds NO draft in a social answer (so a social piece lands "no draft text")."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import pipeline, v2_results

BODY = ("Your go-live is late. The plan was fine.\n\nMost enterprise SaaS implementations do not slip because of planning. They slip because the same configuration work is repeated by hand for every customer, "
        "and nobody counts the hours until the date has already moved.")

SOCIAL = {
    "workflow": "Mkt v2 Social Drafter", "crm_run_id": "real-social-1", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {
        "posts": [{"label": "Founder draft: late go-lives come from repeated config work", "text": BODY, "hook": "Your go-live is late. The plan was fine.", "hashtags": ["#Implementation", "#SaaS", "#CustomerSuccess", "#GoLive"], "char_count": 875,
                   "claims_used": [{"claim": "Beacon executes implementation work inside the client product", "fact_id": "F2"}]},
                  {"label": "Shorter", "text": "Late go-lives are a configuration problem, not a planning one.", "hook": "Late go-lives", "hashtags": [], "char_count": 63, "claims_used": []}],
        "open_questions": ["Which customer story can we name?"], "markers_left": [], "truncated": False,
    },
    "usage": {"agent_calls": 2, "cost_usd": 0.31},
}

CHECKER_FAIL = {
    "workflow": "Mkt v2 Checker", "crm_run_id": "fx-chk-real-1", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {
        "verdict": "fail",
        "checks": [{"id": "shape", "result": "fail", "detail": "Leftover markers remain in the body: '[to confirm]' in 'We do not have...", "fix": "Remove or resolve every bracketed marker (rewrite the sentence without it)."},
                   {"id": "length", "result": "pass", "detail": "875 of 1300 characters"}, {"id": "hashtags", "result": "pass", "detail": "4 hashtags"}, {"id": "links", "result": "pass", "detail": "no links"},
                   {"id": "voice", "result": "warn", "detail": "Two sentences read as marketing copy", "fix": "Cut the second paragraph."}, {"id": "facts", "result": "pass", "detail": "all claims supported"}],
        "claims": [{"claim": "Beacon.li is an implementation automation platform for enterprise SaaS", "supported": True, "source": "approved_fact F1"},
                   {"claim": "Customers cut go-live time by 40 percent", "supported": False, "source": None}],
        "open_questions": ["Is the 40 percent figure approved?"],
    },
    "usage": {"agent_calls": 1, "cost_usd": 0.12},
}

FRAMER_OK = {
    "workflow": "Mkt v2 Framer Packager", "crm_run_id": "fx-pkg-sample-1", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {"package": {"target": "framer", "payload": {"title": "Why Enterprise SaaS Implementations Run Late", "slug": "why-enterprise-saas-implementations-run-late",
                                                          "body_html": "<p>Enterprise SaaS implementations run late because teams repeat the same configuration work.</p>", "meta_title": "Why Enterprise SaaS Implementations Run Late",
                                                          "meta_description": "Enterprise SaaS implementations run late because teams repeat the same manual configuration work."}}},
    "usage": {"agent_calls": 1},
}

LINKEDIN_OK = {
    "workflow": "Mkt v2 LinkedIn Packager", "crm_run_id": "real-li-ok-1", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {"package": {"target": "linkedin", "profile": {"id": "founder-1", "name": "Rakesh", "type": "person"}, "copy_text": BODY, "first_comment": "See how Beacon executes configuration work: https://beacon.li/implementation?utm_source=linkedin",
                           "hashtags": ["#Implementation", "#SaaS"], "attachments": [], "link": {"url": "https://beacon.li/implementation?utm_source=linkedin&utm_medium=social", "utm_campaign": "b-founder-202611-late-go-lives"},
                           "char_count": 330, "profile_note": "Post from Rakesh's own profile", "approved_by": "Approver One", "approved_at": "2026-11-22T00:00:00Z"}},
    "usage": {"agent_calls": 1},
}

LINKEDIN_BLOCKED = {
    "workflow": "Mkt v2 LinkedIn Packager", "crm_run_id": "real-li-blocked-1", "status": "partial", "errors": ["package: blocked: the text still has [to confirm]"], "contract_version": "1.0",
    "result": {"blocked": True, "package": None}, "usage": {"agent_calls": 0},
}

CHAT_OK = {
    "workflow": "Mkt v2 Internal Chat Packager", "crm_run_id": "real-chat-1", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {"package": {"target": "internal-chat", "space": {"name": "Beacon team"}, "message_text": "Please share this post on your LinkedIn profile this week. It makes the launch visible.",
                           "captions": [{"label": "Caption A", "text": "Your go-live is late. The plan was fine."}], "how_to_share": ["Open the link above.", "Paste the caption.", "Post it."],
                           "link": {"url": "https://beacon.li/implementation?utm_medium=employee-share"}, "char_count": 80, "approved_by": "Approver One", "approved_at": "2026-11-22T00:00:00Z"}},
}

BREVO_OK = {
    "workflow": "Mkt v2 Brevo Packager", "crm_run_id": "real-brevo-2", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {"package": {"target": "brevo", "mode": "draft", "send": False, "name": "Newsletter - Late go-lives - Nov 2026", "subject": "Your go-live is late. The plan is probably fine.",
                           "previewText": "Repeated manual configuration work is where the weeks go.", "sender": {"name": "Beacon", "email": "news@beacon.li"}, "htmlContent": "<p>Most late go-lives are not planning failures.</p>",
                           "textContent": "Most late go-lives are not planning failures.", "tag": "newsletter", "recipients": {"listIds": [12]}, "link": {"url": "https://beacon.li/implementation"}}},
}

FAIL_FAST = {
    "workflow": "Mkt v2 Social Drafter", "crm_run_id": "real-social-bad-1", "status": "failed", "errors": ["field: brief"], "contract_version": "1.0",
    "result": {}, "usage": {"agent_calls": 0, "cost_usd": 0},
}

FAILED_AFTER_A_CALL = {"workflow": "Mkt v2 Social Drafter", "crm_run_id": "r2", "status": "failed", "errors": [{"reason": "the model answer was not valid JSON"}], "contract_version": "1.0", "result": {}, "usage": {"agent_calls": 1}}


def test_why_this_file_exists_todays_pipeline_reader_finds_no_draft_in_a_social_answer():
    """BEFORE: the pipeline reader looks for draft{title, body}; a social answer has posts[], so it finds nothing and the piece lands 'no draft text'."""
    found, _ = pipeline.draft_of(SOCIAL)
    assert found == []
    assert v2_results.draft_from(SOCIAL["result"]) is not None  # AFTER: the v2 reader reads posts[0]


def test_unwrap_reads_text_double_encoding_wrappers_and_usage():
    assert v2_results.unwrap(SOCIAL).workflow == "Mkt v2 Social Drafter"
    assert v2_results.unwrap(json.dumps(SOCIAL)).status == "succeeded"
    assert v2_results.unwrap(json.dumps(json.dumps(SOCIAL))).crm_run_id == "real-social-1"  # a double-encoded callback
    assert v2_results.unwrap({"data": SOCIAL}).usage == {"agent_calls": 2, "cost_usd": 0.31}
    inside = {**SOCIAL, "usage": None, "result": {**SOCIAL["result"], "usage": {"agent_calls": 3}}}
    assert v2_results.unwrap(inside).usage == {"agent_calls": 3}  # usage from result.usage when the top level has none
    for odd in (None, "", "not json", 7, [], {}, {"x": 1}, '{"a":'):
        assert v2_results.unwrap(odd) is None and not v2_results.is_v2(odd)
    assert v2_results.is_v2(SOCIAL) and v2_results.is_v2({"workflow": "Mkt v2 Checker", "status": "failed"})
    assert not v2_results.is_v2({"workflow": "content-pipeline", "status": "succeeded", "draft": {"body": "x"}})  # the old pipeline answer is not v2


def test_a_social_answer_becomes_a_draft_with_the_rest_in_history():
    out = v2_results.draft_from(SOCIAL["result"], topic="Why implementations run late")
    assert out.body == BODY and out.title == "Founder draft: late go-lives come from repeated config work"  # the label is the title
    assert "Hashtags: #Implementation #SaaS #CustomerSuccess #GoLive" in out.history and "Length: 875 characters" in out.history
    assert "Claims used: Beacon executes implementation work inside the client product" in out.history
    assert "Variant 2 (Shorter):\nLate go-lives are a configuration problem" in out.history and "Open questions: Which customer story can we name?" in out.history
    assert len(out.variants) == 1 and out.truncated is False and out.markers_left == []


def test_the_title_falls_back_to_the_hook_then_the_topic_then_nothing():
    post = {"text": "Body text"}
    assert v2_results.draft_from({"posts": [{**post, "hook": "A hook"}]}, "Topic").title == "A hook"
    assert v2_results.draft_from({"posts": [post]}, "Topic").title == "Topic"
    assert v2_results.draft_from({"posts": [post]}).title == ""  # no title block is required for a social post
    cut = v2_results.draft_from({"posts": [post], "truncated": True, "markers_left": ["[to confirm]"]})
    assert cut.truncated is True and cut.markers_left == ["[to confirm]"] and "may be cut off" in cut.history and "[to confirm]" in cut.history


@pytest.mark.parametrize("result", [None, {}, {"posts": []}, {"posts": "nope"}, {"posts": [{"text": ""}]}, {"posts": [{"label": "x"}]}, {"posts": ["str"]}, {"draft": {"body": "x"}}])
def test_no_post_text_is_no_draft(result):
    assert v2_results.draft_from(result) is None


def test_the_checker_answer_is_read_into_a_verdict_checks_claims_and_a_plain_summary():
    out = v2_results.check_from(CHECKER_FAIL["result"])
    assert out.verdict == "fail" and len(out.checks) == 6 and len(out.claims) == 2 and out.open_questions == ["Is the 40 percent figure approved?"]
    assert out.summary.startswith("Checker: fail. 2 of 6 checks need attention: shape (Leftover markers remain") and "voice (Two sentences read as marketing copy)" in out.summary
    assert out.summary.endswith("1 claim not supported by the approved facts.")
    assert v2_results.check_from({"verdict": "warn", "checks": [], "claims": []}).verdict == "flag"  # the CRM's three words are pass, flag, fail
    assert v2_results.check_from({"verdict": "pass", "checks": [{"id": "length", "result": "pass"}]}).summary == "Checker: pass."
    for odd in (None, {}, {"verdict": ""}, {"verdict": "maybe"}, {"checks": []}):
        assert v2_results.check_from(odd) is None


@pytest.mark.parametrize("envelope, target", [(FRAMER_OK, "framer"), (LINKEDIN_OK, "linkedin"), (CHAT_OK, "internal-chat"), (BREVO_OK, "brevo")])
def test_a_packager_answer_gives_its_package_as_sent(envelope, target):
    env = v2_results.unwrap(envelope)
    out = v2_results.package_from(env.result, env.status, env.errors)
    assert out.blocked is None and out.package is not None and out.package["target"] == target
    assert out.package is envelope["result"]["package"]  # as sent, not rebuilt


def test_a_blocked_packager_answer_has_no_package_and_says_why():
    env = v2_results.unwrap(LINKEDIN_BLOCKED)
    out = v2_results.package_from(env.result, env.status, env.errors)
    assert out.package is None and out.blocked == "the text still has [to confirm]"
    assert v2_results.package_from({"blocked": True}).blocked == "The packager blocked the package"  # blocked with no reason given
    assert v2_results.package_from({"package": {"target": "x"}, "blocked": True}).package is None  # blocked wins over a stray package
    assert v2_results.package_from({}, "partial", ["only half done"]).blocked == "only half done"
    assert v2_results.package_from({}, "partial").blocked == "The packager only partly finished"


def test_a_succeeded_answer_with_no_package_is_never_stored_as_the_raw_envelope():
    """C10: the old finish_package fell back to the whole envelope as the package."""
    bare = {"workflow": "Mkt v2 Brevo Packager", "status": "succeeded", "errors": [], "contract_version": "1.0", "result": {"note": "done"}}
    env = v2_results.unwrap(bare)
    out = v2_results.package_from(env.result, env.status, env.errors)
    assert out.package is None and out.blocked == v2_results.NO_PACKAGE
    for odd in (None, "x", 3, [], {"package": {}}, {"package": "text"}):
        assert v2_results.package_from(odd).package is None


def test_a_failed_answer_gives_studios_reason_and_a_fail_fast_one_says_no_model_call_was_made():
    assert v2_results.failure_reason(v2_results.unwrap(FAIL_FAST)) == "Studio rejected the input before any model call: field: brief"
    assert v2_results.failure_reason(v2_results.unwrap(FAILED_AFTER_A_CALL)) == "the model answer was not valid JSON"  # a dict error is read by its reason
    assert v2_results.failure_reason(v2_results.unwrap({**FAIL_FAST, "errors": []})) == "Studio rejected the input before any model call"
    assert v2_results.failure_reason(v2_results.unwrap({**FAIL_FAST, "usage": {}, "errors": []})) == "Studio marked the run failed"
    assert v2_results.failure_reason(v2_results.unwrap(LINKEDIN_BLOCKED)) == "Studio only partly finished: package: blocked: the text still has [to confirm]"
    for ok in (SOCIAL, CHECKER_FAIL, FRAMER_OK, None, "nonsense"):
        assert v2_results.failure_reason(v2_results.unwrap(ok)) is None


def test_the_readers_never_mutate_their_input_and_never_raise_on_odd_input():
    before = json.dumps(SOCIAL, sort_keys=True)
    v2_results.draft_from(SOCIAL["result"], "t")
    v2_results.unwrap(SOCIAL)
    assert json.dumps(SOCIAL, sort_keys=True) == before
    for odd in (None, 1, "s", [], [1], {"posts": [None]}, {"checks": [None, 3], "verdict": "fail"}, {"claims": "x", "verdict": "pass"}):
        v2_results.draft_from(odd)  # type: ignore[arg-type]
        v2_results.check_from(odd)  # type: ignore[arg-type]
        v2_results.package_from(odd)  # type: ignore[arg-type]
