"""Newsletter on the v2 workflows (H3): drafter input and answer, packager input and answer. Real envelopes from the contract as fixtures; every refusal names its reason before any call; the package is a draft that is never sent."""

from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import v2_email, v2_inputs
from tests.gtm.test_gtm_v2_inputs import BRIEF, OLD, SETTINGS

DRAFT_OK = {
    "workflow": "Mkt v2 Email Drafter",
    "crm_run_id": "real-email-1",
    "status": "succeeded",
    "errors": [],
    "contract_version": "1.0",
    "result": {
        "subject": "Your go-live is late. The plan is probably fine.",
        "preheader": "Repeated manual configuration work is where the weeks go.",
        "body_md": "Most late go-lives are not planning failures.\n\nThey come from the same work done by hand.",
        "cta": {"text": "See how Beacon executes configuration work inside your product", "url": None},
        "word_count": 169,
        "claims_used": [{"claim": "Beacon.li is an AI (agentic) implementation automation platform", "source": "F1"}],
        "open_questions": ["Which list is this for?"],
        "markers_left": False,
        "truncated": False,
    },
}
PACK_OK = {
    "workflow": "Mkt v2 Brevo Packager",
    "crm_run_id": "real-brevo-2",
    "status": "succeeded",
    "errors": [],
    "contract_version": "1.0",
    "result": {
        "package": {
            "target": "brevo",
            "mode": "draft",
            "send": False,
            "name": "Newsletter - Late go-lives - Nov 2026",
            "subject": "Your go-live is late. The plan is probably fine.",
            "previewText": "Repeated manual configuration work is where the weeks go.",
            "sender": {"name": "Beacon", "email": "news@beacon.li"},
            "htmlContent": "<p>Most late go-lives are not planning failures.</p>",
            "textContent": "Most late go-lives are not planning failures.",
            "tag": "newsletter",
            "recipients": {"listIds": [12]},
            "link": {"url": "https://beacon.li/implementation"},
        },
        "blocked": False,
        "open_questions": [],
    },
}
OLD_EMAIL = {
    **OLD,
    "piece": {
        "title": "Late go-lives",
        "body": "Most late go-lives are not planning failures.",
        "kind": "newsletter",
        "channel": "Newsletter",
    },
    "cta": {"destination_url": "https://beacon.li/implementation"},
    "motion": "b",
}
EMAIL_BRIEF = {
    **{k: v for k, v in BRIEF.items() if k != "preheader"},
    "email": {
        "subject": "Your go-live is late.",
        "preheader": "Repeated manual configuration work is where the weeks go.",
        "cta": {"text": "See how", "url": None},
    },
}
LIMIT = {
    "email-drafter": 60_000,
    "brevo-packager": 80_000,
}  # the Marketing agent's own limits (22 Nov answer 1); the CRM's flat 20 000 budget goes away
LISTS = {**SETTINGS, "brevo_list_ids": [12]}


def _src(step="package", **kw) -> v2_inputs.Source:
    base = dict(
        channel="Newsletter",
        channel_type="email",
        step=step,
        brief=EMAIL_BRIEF,
        theme="Late go-lives",
        kind="newsletter",
        old=OLD_EMAIL,
        settings=LISTS,
    )
    return v2_inputs.Source(**{**base, **kw})


# ---- the drafter ----


def test_the_drafter_input_is_an_email_input_under_the_budget_with_no_other_workflows_keys():
    out = v2_email.build_draft(_src(step="draft"))
    assert (
        out["format"] == "email"
        and out["limits"] == {"max_words": 400}
        and out["brief"]["topic"]
        and out["approved_facts"]
    )
    assert (
        not {"sender", "list_ids", "email", "piece", "approver", "voice"} & set(out)
        and v2_inputs.size_of(out) <= LIMIT["email-drafter"]
    )
    assert "preheader" not in json.dumps(out) and "subject" not in json.dumps(
        out
    )  # the drafter writes subject and preheader itself: never sent to it


def test_a_draft_that_cannot_be_built_is_refused_before_any_call_with_the_missing_field_named():
    with pytest.raises(v2_email.Refused, match="brief.angle"):
        v2_email.build_draft(_src(step="draft", brief={k: v for k, v in EMAIL_BRIEF.items() if k != "angle"}))
    with pytest.raises(v2_email.Refused, match="approved_facts"):
        v2_email.build_draft(_src(step="draft", old={**OLD_EMAIL, "approved_facts": []}))


def test_the_drafters_answer_is_read_as_subject_body_and_notes_and_its_parts_are_kept_for_the_packager():
    draft = v2_email.read_draft(DRAFT_OK["result"], topic="Late go-lives")
    assert (
        draft.title == DRAFT_OK["result"]["subject"]
        and draft.body.startswith("Most late go-lives")
        and not draft.markers_left
    )
    assert (
        "Preheader: Repeated" in draft.history
        and "169 words" in draft.history
        and "Which list is this for?" in draft.history
        and "no link yet" in draft.history
    )
    parts = v2_email.parts_of(DRAFT_OK["result"])
    assert parts.problems == [] and parts.stored() == {
        "subject": parts.subject,
        "preheader": parts.preheader,
        "cta": {"text": parts.cta_text, "url": None},
    }


def test_an_answer_with_no_subject_or_body_is_not_a_draft_and_odd_input_never_raises():
    for odd in (None, {}, [], "x", {"subject": "S"}, {"body_md": "B"}, {"subject": 5, "body_md": 6}):
        assert v2_email.read_draft(odd) is None and v2_email.parts_of(odd) is None


def test_a_long_subject_leftover_markers_and_a_cut_off_draft_are_flagged_in_plain_words():
    r = {
        **DRAFT_OK["result"],
        "subject": "S" * 80,
        "preheader": "P" * 120,
        "body_md": "Text [to confirm] here",
        "markers_left": True,
        "truncated": True,
    }
    draft = v2_email.read_draft(r)
    assert draft.markers_left and draft.truncated
    for part in ("subject is 80 characters", "preheader is 120 characters", "[to confirm] markers", "cut off"):
        assert part in draft.history


# ---- the packager's input ----


def test_the_packager_input_uses_what_the_drafter_wrote_the_sender_and_the_lists():
    out = v2_email.build_package(_src())
    assert (
        out["email"] == {"subject": "Your go-live is late.", "preheader": EMAIL_BRIEF["email"]["preheader"]}
        and out["sender"]["email"] == "news@beacon.li"
        and out["list_ids"] == [12]
    )
    assert (
        out["format"] == "email"
        and out["piece"]["body_md"]
        and out["utm_rules"]["motion"] == (OLD_EMAIL.get("sales_motion") or OLD_EMAIL["motion"])
        and out["cta"]["destination_url"]
        and v2_inputs.size_of(out) <= LIMIT["brevo-packager"]
    )
    assert (
        "send" not in out and "mode" not in out
    )  # the CRM asks for a package; the draft-only rule is Studio's and is checked again on the answer


def test_a_person_is_named_for_each_input_the_crm_cannot_fill_and_nothing_is_sent():
    no_email = {k: v for k, v in EMAIL_BRIEF.items() if k != "email"}
    with pytest.raises(v2_email.Refused) as why:
        v2_email.build_package(_src(brief=no_email, settings={}))
    text = str(why.value)
    assert (
        "subject line" in text
        and "preheader" in text
        and "content_brevo_sender" in text
        and "Nothing was spent" in text
    )
    with pytest.raises(v2_email.Refused, match="content_brevo_sender"):
        v2_email.build_package(
            _src(settings={"brevo_sender": {"name": "Beacon"}})
        )  # a sender with no address is no sender
    assert "list_ids" not in v2_email.build_package(_src(settings=SETTINGS))  # the lists are optional for a draft


def test_a_newsletter_package_needs_no_call_to_action_and_a_long_subject_and_leftover_markers_are_refused_before_the_call():
    plain = v2_email.build_package(_src(old={k: v for k, v in OLD_EMAIL.items() if k != "cta"}))
    assert "cta" not in plain  # optional: no key at all when there is no link
    with pytest.raises(v2_email.Refused, match="subject is 71 characters"):
        v2_email.build_package(_src(brief={**EMAIL_BRIEF, "email": {**EMAIL_BRIEF["email"], "subject": "S" * 71}}))
    with pytest.raises(v2_email.Refused, match="preheader is 111 characters"):
        v2_email.build_package(_src(brief={**EMAIL_BRIEF, "email": {**EMAIL_BRIEF["email"], "preheader": "P" * 111}}))
    with pytest.raises(v2_email.Refused, match=r"\[to confirm\]"):
        v2_email.build_package(
            _src(old={**OLD_EMAIL, "piece": {**OLD_EMAIL["piece"], "body": "Number [number to confirm] here"}})
        )


def test_the_drafters_cta_link_fills_the_packagers_when_the_piece_has_none():
    brief = {
        **EMAIL_BRIEF,
        "email": {**EMAIL_BRIEF["email"], "cta": {"text": "See how", "url": "https://beacon.li/walkthrough"}},
    }
    out = v2_email.build_package(_src(brief=brief, old={k: v for k, v in OLD_EMAIL.items() if k != "cta"}))
    assert out["cta"] == {"destination_url": "https://beacon.li/walkthrough"}


# ---- the packager's answer ----


def test_a_brevo_draft_with_send_false_is_the_package():
    got = v2_email.read_package(PACK_OK["result"], "succeeded", [])
    assert got.blocked is None and got.package["send"] is False and got.package["recipients"] == {"listIds": [12]}


@pytest.mark.parametrize(
    "change",
    [
        {"send": True},
        {"send": None},
        {"mode": "live"},
        {"target": "framer"},
        {"htmlContent": ""},
        {"subject": ""},
        {"sender": {"name": "B"}},
    ],
)
def test_anything_that_is_not_a_brevo_draft_that_will_not_be_sent_is_blocked(change):
    r = {"package": {**PACK_OK["result"]["package"], **change}}
    got = v2_email.read_package(r, "succeeded", [])
    assert got.package is None and got.blocked


def test_a_blocked_or_empty_or_odd_answer_is_never_a_package():
    assert (
        v2_email.read_package(
            {"blocked": True, "package": None}, "partial", ["package: blocked: [to confirm] left"]
        ).blocked
        == "[to confirm] left"
    )
    for odd in (None, {}, {"package": {}}, [], "x"):
        got = v2_email.read_package(odd)
        assert got.package is None and got.blocked


def test_a_name_over_sixty_characters_is_cut_not_refused():
    r = {"package": {**PACK_OK["result"]["package"], "name": "N" * 70}}
    assert len(v2_email.read_package(r, "succeeded", []).package["name"]) == 60


def test_the_module_adds_nothing_to_the_shared_registry_files():
    import inspect

    assert "v2_registry" not in inspect.getsource(v2_email) and len(inspect.getsource(v2_email).splitlines()) < 400


@pytest.mark.parametrize(
    "drop, named",
    [
        (("approver",), "approver.id"),
        (("approved_at",), "approved_at"),
        (("motion", "sales_motion"), "utm_rules.motion"),
    ],
)
def test_the_packager_requires_approver_approved_at_and_motion_and_names_the_missing_one(drop, named):
    old = {k: v for k, v in OLD_EMAIL.items() if k not in drop}
    with pytest.raises(v2_email.Refused, match=named.replace(".", r"\.")):
        v2_email.build_package(_src(old=old))
