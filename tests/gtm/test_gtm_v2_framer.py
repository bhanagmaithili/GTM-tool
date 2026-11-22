"""Studio v2 Framer Packager: the lean input (build) and the answer reader (read), against the contract's real sample envelope (MKT-V2-INPUT-CONTRACT-22NOV.md, [Framer Packager]); refusals name the field before any call."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import pipeline, v2_framer, v2_inputs

BODY = "Enterprise SaaS implementations run late because teams repeat the same configuration work by hand.\n\n## Why\n\nHandoffs take time."
SITE = [{"asset_id": "a1", "url": "https://beacon.li/implementation-studio", "title": "Implementation Studio", "cluster_id": "c1", "owner_email": "x@beacon.li", "user_id": "u9"},
        {"asset_id": "a2", "url": "https://beacon.li/walkthrough", "title": "Walkthrough", "cluster_id": "c1"}, {"asset_id": "a3", "url": "", "title": "No url"}]
OLD = {
    "piece": {"title": "Why Enterprise SaaS Implementations Run Late", "body": BODY, "kind": "article", "channel": "blog", "internal_note": "secret"}, "approver": {"id": "9b1c-user-uuid", "name": "Approver", "email": "a@beacon.li"},
    "approved_at": "2026-11-21T12:00:00Z", "cta": {"route": "book_walkthrough", "destination_url": "https://beacon.li/walkthrough", "token": "t"}, "expected_page_url": "https://beacon.li/blog/why-implementations-run-late",
    "payload_spec": {"article": {"question": "", "answer": ""}},  # the OLD nested spec: never reused
    "utm_rules": {"source_by_channel": {"blog": "blog"}, "medium_by_channel": {"blog": "organic"}, "campaign_pattern": "<motion>-<channel>-<yyyymm>-<slug>", "content_pattern": "{slug}"}, "motion": "A", "site_map": SITE,
    "approved_facts": [{"fact_id": "f", "text": "x" * 5000}], "source_library": [{"u": "y" * 5000}], "request": {"k": "v"},
}


def _src(**old) -> v2_inputs.Source:
    return v2_inputs.Source(channel="blog", channel_type="article", step="package", kind="article", old={**OLD, **old})


def _env(result, status="succeeded", errors=None, calls=1):
    return {"workflow": "Mkt v2 Framer Packager", "crm_run_id": "fx-pkg-sample-1", "status": status, "errors": errors or [], "contract_version": "1.0", "result": result, "usage": {"agent_calls": calls}}


PACKAGE = {"target": "framer", "payload": {"title": "Why Enterprise SaaS Implementations Run Late", "slug": "why-enterprise-saas-implementations-run-late", "body_html": "<p>Enterprise SaaS implementations run late because teams repeat the same.</p>",
           "meta_title": "Why Enterprise SaaS Implementations Run Late", "meta_description": "Enterprise SaaS implementations run late because teams repeat the same configuration work.",
           "faq": [{"q": "Why do implementations run late?", "a": "Because repeated manual configuration and handoffs take time."}],
           "internal_links": [{"anchor": "Implementation Studio", "url": "https://beacon.li/implementation-studio"}], "author": None},
           "final_url_expected": "https://beacon.li/blog/why-implementations-run-late",
           "utm_links": [{"label": "Book a 30-minute walkthrough (in-body CTA)", "url": "https://beacon.li/walkthrough?utm_source=blog&utm_medium=organic&utm_campaign=A-blog-202611-why"}],
           "json_ld": {"@context": "https://schema.org", "@graph": [{"@type": "Article", "headline": "Why Enterprise SaaS Implementations Run Late", "datePublished": None}]}}
OK = _env({"package": PACKAGE}) | {"result": {"package": PACKAGE, "open_questions": ["author: no author provided in the input, so payload.author is null. Who?"]}}
BLOCKED = _env({"blocked": True}, status="partial", errors=["package: blocked: the text still has [to confirm]"])


def test_before_the_framer_had_no_builder_of_its_own_and_now_gets_exactly_the_contract_keys():
    assert set(v2_inputs.shape("framer-packager", _src())) <= set(v2_framer.KEYS)  # integrated: the registry builds exactly the contract keys (before: legacy, the 42-key payload)
    out = v2_framer.build(_src())
    assert set(out) <= set(v2_framer.KEYS) and not {"approved_facts", "source_library", "request", "competitor_claims"} & set(out)
    assert out["step"] == "package" and out["format"] == "article" and out["piece"] == {"title": OLD["piece"]["title"], "body_md": BODY, "kind": "article", "channel": "blog"}
    assert out["payload_spec"] == v2_framer.PAYLOAD_SPEC and out["payload_spec"]["slug"] == "string (max 60)" and "article" not in out["payload_spec"]  # flat, not the old nested one
    assert out["utm_rules"] == {"source_by_channel": {"blog": "blog"}, "medium_by_channel": {"blog": "organic"}, "campaign_pattern": "<motion>-<channel>-<yyyymm>-<slug>", "motion": "A"}
    assert out["cta"] == {"route": "book_walkthrough", "destination_url": "https://beacon.li/walkthrough"} and out["expected_page_url"].endswith("run-late")
    assert out["site_map"][0] == {"asset_id": "a1", "url": "https://beacon.li/implementation-studio", "title": "Implementation Studio", "cluster_id": "c1"} and len(out["site_map"]) == 2  # no url -> dropped


def test_the_input_is_small_and_has_no_emails_user_ids_or_tokens():
    out = v2_framer.build(_src())
    text = json.dumps(out)
    assert v2_inputs.size_of(out) < 20_000
    for leaked in ("@", "9b1c-user-uuid", "owner_email", "user_id", "token", "internal_note", "secret"):
        assert leaked not in text
    assert out["approver"]["id"].startswith("approver-") and out["approver"]["name"] == "Approver"


@pytest.mark.parametrize(("kind", "fmt"), [("comparison_page", "comparison"), ("page", "page"), ("case_study", "article"), ("article", "article")])
def test_the_format_follows_the_piece_kind(kind, fmt):
    assert v2_framer.build(_src(piece={**OLD["piece"], "kind": kind}))["format"] == fmt


def test_an_empty_site_map_is_accepted_but_a_missing_one_is_not():
    for empty in ([], [{"url": ""}]):
        assert v2_framer.build(_src(site_map=empty))["site_map"] == []
    old = {k: v for k, v in OLD.items() if k != "site_map"}
    with pytest.raises(v2_inputs.Refused, match="site_map"):
        v2_framer.build(v2_inputs.Source(channel="blog", kind="article", old=old))


def test_case_study_is_never_sent_as_a_format():
    for kind in (*v2_framer.FORMATS, "video", "", "anything", None):
        assert v2_framer.build(_src(piece={**OLD["piece"], "kind": kind}))["format"] in ("article", "page", "comparison")


def test_a_missing_field_or_an_empty_list_is_named_before_any_call():
    for override, field in [({"site_map": None}, "site_map"), ({"site_map": "https://beacon.li"}, "site_map"), ({"expected_page_url": None}, "expected_page_url"), ({"motion": None, "utm_rules": {"source_by_channel": {"blog": "blog"}, "medium_by_channel": {"blog": "organic"}, "campaign_pattern": "p"}}, "utm_rules.motion"),
                            ({"approver": {}}, "approver.id"), ({"approved_at": None}, "approved_at"), ({"piece": {"title": "T"}}, "piece.body_md"),
                            ({"utm_rules": {"motion": "A"}}, "utm_rules.source_by_channel")]:
        with pytest.raises(v2_inputs.Refused, match=field):
            v2_framer.build(_src(**override))


def test_a_marker_an_email_a_token_or_too_large_is_refused_with_nothing_spent():
    with pytest.raises(v2_inputs.Refused, match=r"\[to confirm\]"):
        v2_framer.build(_src(piece={**OLD["piece"], "body": "Cut by [to confirm] percent"}))
    with pytest.raises(v2_inputs.Refused, match="e-mail"):
        v2_framer.build(_src(approver={"id": "u", "name": "a@beacon.li"}))
    with pytest.raises(v2_inputs.Refused, match="token"):
        v2_framer.build(_src(piece={**OLD["piece"], "title": "Bearer abcdefghijklmnopqrstuvwxyz"}))
    with pytest.raises(v2_inputs.Refused, match="too large"):
        v2_framer.build(_src(piece={**OLD["piece"], "body": "x " * 41_000}))


def test_the_real_sample_answer_is_a_package_for_the_publish_screen():
    got = v2_framer.read(OK)
    assert got.status == "packaged" and got.package["target"] == "framer" and got.package["payload"]["slug"] == "why-enterprise-saas-implementations-run-late" and got.blocked is None
    assert ("Expected address", PACKAGE["final_url_expected"]) in got.screen and ("Author", "not named") in got.screen and got.open_questions[0].startswith("author")
    assert any("no author" in w for w in got.warnings) and v2_framer.read(json.dumps(OK)).status == "packaged"  # as JSON text too


def test_a_blocked_answer_is_no_package_and_keeps_its_reason():
    got = v2_framer.read(BLOCKED)
    assert got.status == "blocked" and got.package is None and "[to confirm]" in got.blocked
    assert pipeline.package_of(pipeline.answer(BLOCKED)) is None  # the run's own reader agrees: never stored as a package


def test_a_succeeded_answer_with_no_or_unusable_package_is_blocked_never_the_raw_envelope():
    assert v2_framer.read(_env({})).blocked == v2_framer.v2_results.NO_PACKAGE
    wrong = _env({"package": {**PACKAGE, "target": "linkedin"}})
    assert "not framer" in v2_framer.read(wrong).blocked
    bare = _env({"package": {**PACKAGE, "payload": {**PACKAGE["payload"], "body_html": ""}}})
    assert "body_html" in v2_framer.read(bare).blocked
    todo = _env({"package": {**PACKAGE, "payload": {**PACKAGE["payload"], "body_html": "<p>TODO fill</p>"}}})
    assert "TODO" in v2_framer.read(todo).blocked and v2_framer.read(todo).package is None


def test_a_failed_answer_and_junk_are_failures_not_packages():
    refused = v2_framer.read(_env({}, status="failed", errors=["input: missing field: utm_rules.motion"], calls=0))
    assert refused.status == "failed" and "before any model call" in refused.blocked and "utm_rules.motion" in refused.blocked
    for junk in (None, "", "not json", 7, [], {"x": 1}):
        assert v2_framer.read(junk).package is None


def test_over_long_meta_and_empty_lists_are_noted_not_hidden():
    long = _env({"package": {**PACKAGE, "payload": {**PACKAGE["payload"], "meta_title": "m" * 70, "faq": [], "internal_links": []}, "utm_links": []}})
    got = v2_framer.read(long)
    assert got.status == "packaged" and any("meta_title" in w for w in got.warnings) and any("no faq" in w for w in got.warnings) and any("no internal links" in w for w in got.warnings) and any("no utm_links" in w for w in got.warnings)


@pytest.mark.parametrize("cta", [{}, {"route": "book_walkthrough"}, {"destination_url": "https://beacon.li/walkthrough"}])
def test_the_framer_keeps_requiring_its_call_to_action_and_says_so_in_plain_words(cta):
    with pytest.raises(v2_framer.Refused, match="this page needs a call to action: where it points .* and its link"):
        v2_framer.build(_src(cta=cta))


def test_the_piece_slug_the_crm_made_is_passed_on_and_left_out_when_there_is_none():
    out = v2_framer.build(_src(piece={**OLD["piece"], "slug": "why-runs-late"}))
    assert out["piece"]["slug"] == "why-runs-late" and out["expected_page_url"].endswith("run-late")
    assert "slug" not in v2_framer.build(_src())["piece"]
