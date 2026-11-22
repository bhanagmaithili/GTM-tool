"""The Studio v2 LinkedIn Packager: its input from the contract (company page and Founder and leader posts), refusals before any paid call, and its answer checked by the CRM before a package is kept. Pure: no database, no network."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import v2_inputs, v2_linkedin
from gtm.modules.content_sequences.v2_inputs import Refused, Source
from gtm.modules.content_sequences.v2_specs import SPECS

BODY = "Your go-live is late. The plan was fine.\n\nMost enterprise SaaS implementations slip 3 weeks on repeated configuration."
OLD = {"piece": {"title": "Why go-lives slip", "body": BODY, "kind": "founder_post", "channel": "Founder and leader posts"}, "approver": {"id": "a1", "name": "Approver One"}, "approved_at": "2026-11-22T00:00:00Z",
       "cta": {"destination_url": "https://beacon.li/implementation"}, "byline": {"kind": "founder", "name": "Rakesh Kumar"}, "motion": "B", "approved_facts": [{"fact_id": "x", "text": "x" * 5000}] * 30, "site_map": [{"u": "y" * 900}] * 40}


def _src(channel="Founder and leader posts", **old) -> Source:
    return Source(channel=channel, channel_type="piece", step="package", kind="founder_post", old={**OLD, **old})


def _ok(package=None, **top):
    link = "https://beacon.li/implementation?utm_source=linkedin&utm_medium=social&utm_campaign=b-founder-and-leader-posts-202611-why-go-lives-slip&utm_content=rakesh-kumar"
    pkg = {"target": "linkedin", "profile": {"id": "rakesh-kumar", "name": "Rakesh Kumar", "type": "person"}, "copy_text": BODY, "first_comment": f"See how Beacon executes configuration work inside your product: {link}", "hashtags": ["#Implementation", "#SaaS", "#GoLive"],
           "attachments": [], "link": {"url": link, "utm_campaign": "b-founder-and-leader-posts-202611-why-go-lives-slip"}, "char_count": len(BODY), "profile_note": "Posted by Rakesh from his personal LinkedIn profile after a person approves.",
           "approved_by": {"id": "a1", "name": "Approver One"}, "approved_at": "2026-11-22T00:00:00Z", **(package or {})}
    return {"workflow": "Mkt v2 LinkedIn Packager", "crm_run_id": "real-li-ok-1", "status": "succeeded", "errors": [], "contract_version": "1.0", "result": {"package": pkg, "blocked": False, "open_questions": []}, "usage": {"agent_calls": 1}, **top}


BLOCKED = {"workflow": "Mkt v2 LinkedIn Packager", "crm_run_id": "real-li-bad-1", "status": "partial", "errors": ["package: blocked: the text still has [to confirm]"], "contract_version": "1.0", "result": {"blocked": True, "open_questions": []}, "usage": {"agent_calls": 1}}


def test_the_founder_post_input_is_exactly_the_contracts_and_small():
    out = v2_linkedin.build(_src())
    spec = SPECS["linkedin-packager"]
    assert set(out) <= set(spec.keys) and not v2_inputs.missing(spec, out) and v2_inputs.size_of(out) < v2_linkedin.LIMIT == 40_000
    assert out["format"] == "social" and out["profile"] == {"id": "rakesh-kumar", "name": "Rakesh Kumar", "type": "person"} and out["utm_rules"] == {"motion": "B"}
    assert out["piece"] == {"title": "Why go-lives slip", "body_md": BODY} and out["approver"] == {"id": "a1", "name": "Approver One"} and out["approved_at"] == "2026-11-22T00:00:00Z"
    assert out["cta"] == {"destination_url": "https://beacon.li/implementation"} and out["attachments"] == [] and out["channel"] == "Founder and leader posts"
    for never in ("approved_facts", "site_map", "byline", "source_library"):
        assert never not in out  # the old payload's other keys never leave


def test_the_company_page_posts_as_the_company_and_a_person_as_themselves():
    company = v2_linkedin.build(_src("LinkedIn company page", byline={"kind": "company", "name": "Beacon"}))
    assert company["profile"] == {"id": "beacon-company-page", "name": "Beacon", "type": "company"}
    by_channel = v2_linkedin.build(_src("LinkedIn company page", byline={}))  # the channel's own name says it is the company page
    assert by_channel["profile"]["type"] == "company"
    assert v2_linkedin.build(_src(byline={"kind": "founder", "name": "  Priya  Rao "}))["profile"] == {"id": "priya-rao", "name": "Priya  Rao", "type": "person"}


@pytest.mark.parametrize(("change", "match"), [
    ({"byline": {"kind": "founder", "name": None}}, "no person to post it as"),
    ({"byline": {}}, "no person to post it as"),
    ({"motion": "unknown"}, "set the motion on the sequence"),
    ({"motion": None, "sales_motion": ""}, "set the motion on the sequence"),
    ({"approver": {"id": None, "name": None}}, "not approved yet"),
    ({"approved_at": None}, "not approved yet"),
    ({"piece": {"title": "t", "body": "  "}}, "no text"),
    ({"piece": {"title": "t", "body": "Our customers save 40% [number to confirm]"}}, "marker"),
    ({"piece": {"title": "t", "body": "Fix it. TODO"}}, "marker"),
    ({"piece": {"title": "t", "body": "[S: source] claim"}}, "marker"),
    ({"piece": {"title": "t", "body": "w" * 3001}}, r"3,001 characters and LinkedIn allows 3,000"),
])
def test_a_packager_that_would_be_blocked_or_cannot_be_built_is_refused_by_name_before_any_call(change, match):
    with pytest.raises(Refused, match=match):
        v2_linkedin.build(_src(**change))


def test_the_sales_motion_wins_and_a_missing_link_without_call_to_action_words_is_fine():
    out = v2_linkedin.build(_src(sales_motion="M1", cta={}))
    assert out["utm_rules"] == {"motion": "M1"} and "cta" not in out and not v2_inputs.missing(SPECS["linkedin-packager"], out)


def test_a_title_less_piece_gets_its_first_words_so_the_contract_is_met():
    assert v2_linkedin.build(_src(piece={"body": BODY}))["piece"]["title"] == "Your go-live is late. The plan was fine. Most enterprise"


def test_the_real_ok_answer_is_kept_as_sent_and_checked_against_the_input():
    sent = v2_linkedin.build(_src())
    out = v2_linkedin.read(_ok(), sent)
    assert out.blocked is None and out.package["target"] == "linkedin" and out.package["link"]["utm_campaign"].startswith("b-founder-and-leader-posts-202611") and out.package["first_comment"].startswith("See how Beacon")
    assert v2_linkedin.read(_ok()).package is not None  # without the input, only the contract's own promises are checked


def test_the_real_blocked_answer_is_partial_with_the_reason_and_never_a_package():
    out = v2_linkedin.read(BLOCKED, v2_linkedin.build(_src()))
    assert out.package is None and out.blocked == "the text still has [to confirm]"


def test_a_succeeded_answer_with_no_package_is_blocked_not_stored_raw():
    raw = {**_ok(), "result": {"blocked": False, "open_questions": []}}
    out = v2_linkedin.read(raw, v2_linkedin.build(_src()))
    assert out.package is None and out.blocked == "The packager returned no package"


@pytest.mark.parametrize(("package", "why"), [
    ({"target": "brevo"}, "not LinkedIn"),
    ({"copy_text": " "}, "text is empty"),
    ({"copy_text": "z" * 3001}, "limit 3,000"),
    ({"copy_text": BODY + " [to confirm]"}, "marker"),
    ({"profile": {"id": "someone-else", "name": "X", "type": "person"}}, "different profile"),
    ({"link": {"url": "https://beacon.li/x?utm_source=email&utm_medium=social&utm_campaign=c&utm_content=rakesh-kumar", "utm_campaign": "c"}}, "tracked link"),
    ({"link": {"url": "https://beacon.li/x?utm_source=linkedin&utm_medium=social&utm_campaign=c&utm_content=someone", "utm_campaign": "c"}}, "tracked link"),
    ({"link": {}}, "call-to-action link is missing"),
    ({"copy_text": BODY + " It saves 40 percent."}, "number that is not in the approved text"),
    ({"approved_by": {"id": "a2", "name": "Other"}}, "approver or approval time"),
    ({"approved_at": "2026-11-23T00:00:00Z"}, "approver or approval time"),
])
def test_a_package_that_breaks_the_contracts_promises_is_blocked_with_the_reason(package, why):
    out = v2_linkedin.read(_ok(package), v2_linkedin.build(_src()))
    assert out.package is None and out.blocked.startswith("The LinkedIn package failed the CRM's own check:") and why in out.blocked


def test_numbers_that_are_in_the_approved_text_are_fine_in_any_format():
    sent = v2_linkedin.build(_src(piece={"title": "t", "body": "We cut 1,200 steps to 3.5 days."}))
    assert v2_linkedin.read(_ok({"copy_text": "We cut 1200 steps to 3.5 days."}), sent).package is not None


def test_a_failed_answer_and_odd_input_never_raise_and_nothing_is_mutated():
    failed = {"status": "failed", "errors": ["field: profile.id"], "result": {}, "usage": {"agent_calls": 0}}
    before = json.dumps(failed)
    assert v2_linkedin.read(failed).package is None and json.dumps(failed) == before
    for odd in (None, [], "x", 3, {"result": 5}, {"result": {"package": []}}):
        assert v2_linkedin.read(odd).package is None  # type: ignore[arg-type]
    assert v2_linkedin.problems({"target": "linkedin", "copy_text": "ok", "link": "no"}, None) == []


def test_the_limit_is_the_workflows_own_40000_and_a_field_over_it_is_refused_by_size():
    assert v2_linkedin.LIMIT == 40_000
    with pytest.raises(Refused, match=r"too large .*limit 40,000"):
        v2_linkedin.build(_src(approver={"id": "a1", "name": "n" * 41_000}))


def test_a_link_placeholder_with_no_link_is_refused_before_the_call_and_a_link_makes_it_fine():
    holes = {"piece": {"title": "t", "body": "Read more: [CTA link]"}, "cta": {}}
    with pytest.raises(Refused, match=r"link placeholder .*no call-to-action link was given.*Nothing was spent"):
        v2_linkedin.build(_src(**holes))
    assert v2_linkedin.build(_src(**{**holes, "cta": {"destination_url": "https://beacon.li/x"}}))["cta"] == {"destination_url": "https://beacon.li/x"}


def test_studios_partial_for_a_link_placeholder_reads_as_one_plain_reason():
    said = {"status": "partial", "errors": ["package: blocked: text holds a link placeholder ({{LINK}}) but cta.destination_url is missing"], "result": {"blocked": True}}
    out = v2_linkedin.read(said)
    assert out.package is None and out.blocked.startswith("The text still has a link placeholder ([CTA link] or {{LINK}}) and no call-to-action link was given.")
