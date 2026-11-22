"""Length limits of the two pilot channels, said once and checked together: an AI answer of 150 to 600 words must pass the drafter, the checker, the editor and the contract range; the Website fix piece has no drafter or checker; an unknown kind never becomes a 'post'."""
from __future__ import annotations

import pytest

from gtm.modules.content import checkers, piece_fields
from gtm.modules.content_sequences import agent_contract, v2_ai_answer, v2_inputs, v2_registry
from gtm.modules.content_sequences.v2_common import ANSWER_CHECK_LIMITS, ANSWER_FORMAT, ANSWER_LIMITS, KIND_FORMAT, NO_FORMAT, Refused, Source, _fmt, format_of

v2_registry.load()

BRIEF = {"topic": "Why do implementations run late?", "reader": "VP of Professional Services", "angle": "Repeated manual configuration", "proof_points": ["Beacon is an AI implementation platform"]}
OLD = {"approved_facts": [{"fact_id": "u1", "text": "Beacon is an AI implementation platform", "source_id": "s"}], "client_permissions": []}


def _answer(words: int) -> str:
    return " ".join(["answer"] * words)


def _src(channel="AI answers (AEO)", channel_type="ai_answers", kind="article", body="", **more) -> Source:
    return Source(channel=channel, channel_type=channel_type, step="check", brief=BRIEF, theme="T", kind=kind, old={**OLD, "piece": {"title": "T", "body": body}}, **more)


@pytest.mark.parametrize(("kind", "word"), sorted(KIND_FORMAT.items()))
def test_every_kind_the_short_checker_maps_keeps_its_format(kind, word):
    src = _src(channel="LinkedIn company page", channel_type="", kind=kind)
    assert format_of(src) == word and _fmt(src) == word


def test_a_community_channel_and_an_ai_answer_are_found_by_what_they_are_not_by_their_kind():
    assert format_of(_src(channel="Community answers", channel_type="community_answer", kind="message")) == "community"
    assert format_of(_src(channel="Reddit and communities", channel_type="", kind="article")) == "community"
    assert format_of(_src(kind="article")) == ANSWER_FORMAT == "community"  # the AI answers piece is an 'article' by kind: its channel makes it an answer
    assert format_of(_src(channel="AI answers (AEO)", channel_type="", kind="article")) == ANSWER_FORMAT  # a read made before the run has no channel type yet: the registry says


@pytest.mark.parametrize("kind", ["site_fix", "article", "page", "comparison_page", "case_study", "listing", "pitch", "something_new", "", None])
def test_an_unknown_kind_never_becomes_a_post_it_is_refused_in_plain_words(kind):
    src = _src(channel="Blog articles", channel_type="piece", kind=kind)
    assert format_of(src) is None
    with pytest.raises(Refused) as why:
        _fmt(src)
    assert str(why.value) == NO_FORMAT.format(kind=kind or "no kind") and str(why.value).startswith("No checker format for this kind of piece")
    with pytest.raises(Refused):
        v2_inputs.shape("checker-short-formats", src)  # nothing is sent: the step stays for a person
    assert v2_registry.pick("checker-short-formats", src) is not None  # choosing the workflow never raises; only building its input does


def test_the_short_checker_holds_an_ai_answer_to_150_to_600_words_and_a_post_still_to_1300_characters():
    checked = v2_inputs.shape("checker-short-formats", _src(body=_answer(300)))
    assert checked["format"] == "community" and checked["limits"] == {"max_words": 600} and "max_chars" not in checked["limits"] and checked["allow_links"] is True  # never the community variant (its limit is a thread answer's 220 words)
    post = v2_inputs.shape("checker-short-formats", _src(channel="LinkedIn company page", channel_type="", kind="post", body="A post."))
    assert post["format"] == "social" and post["limits"] == {"max_chars": 1300}


def test_the_limit_table_of_the_pilot_agrees_across_drafter_checker_editor_and_contract():
    """AI answers piece (kind article, channel type ai_answers): drafter 150-600 words | checker 'answer' 150-600 words | editor: no Maximum length unless a person sets one | contract 200 to 60,000 characters (a warning).
    Website fix piece (kind site_fix): no drafter | no checker (refused, a person checks) | no editor limit (the audit channel has no Content template) | no publish (the audit closes it)."""
    drafted = v2_ai_answer.build(Source(channel="AI answers (AEO)", channel_type="ai_answers", step="draft", brief=BRIEF, theme="T", kind="article", old=OLD))
    checked = v2_inputs.shape("checker-short-formats", _src(body=_answer(150)))
    assert drafted["limits"] == ANSWER_LIMITS == {"min_words": 150, "max_words": 600} and checked["limits"] == ANSWER_CHECK_LIMITS == {"max_words": ANSWER_LIMITS["max_words"]}  # the checker allows up to 720 with its own 20% leeway; we send 600
    low, high = agent_contract.DEFAULT_LIMITS["ai_answers"]
    for words in (150, 600):
        size = len(_answer(words))
        assert low <= size <= high and agent_contract.length_warning(agent_contract.Contract("draft", "ai_answers", (), (), True, low, high), _answer(words)) is None  # no length warning at either end
    assert piece_fields.max_length(type("Record", (), {"setup": {"sections": {"Content template": {}}}})()) == 0  # the editor blocks nothing until a person sets a Maximum length
    assert format_of(_src(kind="site_fix", channel="Technical SEO", channel_type="audit")) is None  # the Website fix piece: no checker


def test_the_checker_label_names_the_agent_that_really_runs_and_falls_back_to_the_channels_choice():
    from gtm.modules.marketing_plan import channel_template

    def record(steps, checker):
        setup = {"template": channel_template.stored(channel_template.ChannelTemplate(steps=steps)), "sections": {"Content template": {"checker": checker}}}
        return type("Record", (), {"setup": setup})()

    short = [channel_template.TemplateStep(kind="review", label="Author review", agent_action="checker", studio_agent="checker-short-formats")]
    assert piece_fields.checker_label(record(short, "long")) == "Short-format checker"  # the Content template says long: the step is what runs
    assert piece_fields.checker_label(record([channel_template.TemplateStep(kind="review", label="Review")], "long")) == checkers.CHECKERS["long"]
    assert piece_fields.checker_label(record([], None)) is None
