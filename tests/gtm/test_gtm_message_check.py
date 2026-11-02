"""How what goes out reads: what's fixed by itself, what stops it, and what a person is told to look at."""
from __future__ import annotations

import pytest

from gtm.modules.outreach.message_check import check, real_first_name, sentences_of

TP8 = (
    "For a Head of Professional Services, scaling implementation delivery while keeping manual configuration and follow-up manageable is a familiar challenge. "
    "Beacon helps automate repeatable implementation tasks, so consultants can spend more time on customer-specific work and less on routine setup. "
    "I’m reaching out because that work often shapes delivery capacity and costs. "
    "Would you be open to a short conversation about where repeatable work is adding the most effort to your delivery process?"
)
INTRO = "Hi Dana,\n\nAhead of our scheduled introduction on Tue, Nov 10, three quick questions to help us prepare.\n\n**1)** Typical kickoff-to-go-live length\n**a)** under 2 months  **b)** 2-4\n\nA reply like 1c, 2b, 3a is all I need.\n\nAda leads our work with teams like yours.\n\nSam"


def test_the_real_one_block_email_comes_out_readable():
    done = check(TP8, first_name="Dana", sender_name="Priya Nair")
    assert done.text.startswith("Hi Dana,\n\nFor a Head of Professional Services")
    assert done.text.endswith("\n\nBest,\nPriya")
    parts = done.text.split("\n\n")
    assert parts[-1] == "Best,\nPriya"
    assert "Would you be open to a short conversation about where repeatable work is adding the most effort to your delivery process?" in parts
    assert all(len(part) < 240 for part in parts)
    assert done.stops and "long block" in done.stops[0]
    assert done.stops_after_fix == ()
    assert any("job title" in flag for flag in done.flags) and any("Stock phrase" in flag for flag in done.flags)


def test_nothing_is_lost_or_reworded():
    done = check(TP8, first_name="Dana", sender_name="Priya Nair")
    assert " ".join(done.text.split()) == f"Hi Dana, {TP8} Best, Priya"


@pytest.mark.parametrize("body", [TP8, INTRO, "Hi Ana, thanks for the time today, it was really useful to hear how your team works.", "Ana, customer care teams often balance quick answers with longer implementation work. Beacon helps. Would that be useful?", "One line.", ""])
def test_a_second_pass_changes_nothing(body):
    once = check(body, first_name="Ana", sender_name="Priya Nair")
    again = check(once.text, first_name="Ana", sender_name="Priya Nair")
    assert again.text == once.text and again.fixes == ()


def test_the_template_it_aims_for_passes_untouched():
    done = check(INTRO, first_name="Dana", sender_name="Sam Lee")
    assert done.text == INTRO and done.fixes == () and done.stops == () and done.flags == ()


def test_a_greeting_in_the_first_line_gets_its_own_line():
    done = check("Hi Ana, thanks for the time today, it was really useful to hear how your team works.", first_name="Ana", sender_name="Priya Nair")
    assert done.text.startswith("Hi Ana,\n\nThanks for the time today")
    assert "Put the greeting on its own line" in done.fixes


def test_their_name_at_the_start_becomes_a_greeting():
    done = check("Johan, customer care and technical support teams often have to balance quick answers with longer work. Beacon helps.", first_name="Johan")
    assert done.text.startswith("Hi Johan,\n\nCustomer care and technical support")


def test_a_message_already_talking_to_them_isnt_greeted_twice():
    assert check("Thanks Dana, this helps. Ada will come ready to talk about it.", first_name="Dana", sender_name="Sam").text.startswith("Thanks Dana,")
    assert check("Following up, Ada.", first_name="Ada", signed=True).text == "Following up, Ada."


@pytest.mark.parametrize("name", ["TEST", "sales", "there", "", None, "J.", "a@b.com", "12"])
def test_only_a_real_first_name_gets_a_greeting(name):
    assert real_first_name(name) is None
    assert not check("We should talk about onboarding at some point soon.", first_name=name).text.startswith("Hi")


def test_a_name_in_capitals_or_lower_case_is_tidied():
    assert real_first_name("JOHN") == "John" and real_first_name("john") == "John" and real_first_name("Anne-Marie") == "Anne-Marie" and real_first_name("Jennifer L.") == "Jennifer"


def test_a_sign_off_isnt_added_over_one_already_there_or_a_signature():
    for ending in ("Best,\nPriya", "Thanks,\nPriya", "Thanks", "Priya", "Cheers, Priya"):
        assert check(f"Hi Ana,\n\nGood to meet you today.\n\n{ending}", first_name="Ana", sender_name="Priya Nair").fixes == ()
    assert check("Hi Ana,\n\nGood to meet you today.", first_name="Ana", sender_name="Priya Nair", signed=True).fixes == ()
    assert check("Hi Ana,\n\nGood to meet you today.", first_name="Ana").fixes == ()


def test_only_the_reps_words_are_checked_not_what_they_wrote_back_to():
    quoted = "On Mon, Nov 2, 2026, cara@x.com wrote:\n> " + "A very long line of what they said. " * 30
    done = check(f"Hi Cara,\n\nThat works, thanks.\n\nPriya\n\n{quoted}", first_name="Cara", sender_name="Priya Nair")
    assert done.stops == () and done.fixes == ()
    assert done.text.endswith(quoted.rstrip())


def test_a_placeholder_stops_it_whatever_else_is_right():
    for body in ("Hi {{first_name}},\n\nHello.", "Hi [First Name],\n\nHello.", "Hello {company} team.", "See you on <<date>>.", "Pricing is TBD.", "Hi <your name>."):
        done = check(body)
        assert done.stops_after_fix and "placeholder" in done.stops_after_fix[0], body


def test_a_link_isnt_a_placeholder():
    assert check("Here's the [explainer video](https://example.com/video).").stops == ()
    assert check("Hi [Dana] there.").stops == ()


def test_a_closing_sentence_isnt_mistaken_for_a_sign_off():
    done = check("Hi Ana,\n\nGood to meet you.\n\nThanks for coming.", first_name="Ana", sender_name="Sam")
    assert done.text.endswith("Thanks for coming.\n\nBest,\nSam")


def test_a_short_message_with_no_line_break_doesnt_stop():
    assert check("Thanks for the reply. I'll check back in January as requested.", first_name="Dana", sender_name="Sam").stops == ()


def test_what_nothing_renders_is_flagged_but_doesnt_stop():
    done = check("Hi Ana,\n\n# A heading and a <br> tag.\n\nBest,\nSam")
    assert any("HTML" in flag for flag in done.flags) and any("markdown" in flag for flag in done.flags) and done.stops == ()


def test_bold_and_links_on_an_email_are_formatting_and_arent_flagged():
    assert not any("markdown" in flag for flag in check("Hi Ana,\n\n**Bold** words and [a link](https://x.example).\n\nBest,\nSam").flags)


@pytest.mark.parametrize("kind", ["linkedin_message", "linkedin_connect"])
def test_linkedin_gets_plain_words_and_line_breaks(kind):
    done = check("Thanks for connecting.\n\n**Worth** a look: [our video](https://x.example/v)", kind=kind)
    assert done.text == "Thanks for connecting.\n\nWorth a look: our video (https://x.example/v)"
    assert any("LinkedIn can't show" in fix for fix in done.fixes)


@pytest.mark.parametrize(
    ("body", "word"),
    [
        ("Hi Ana,\n\nI hope this email finds you well.\n\nBest,\nSam", "Stock phrase"),
        ("Hi Ana,\n\nAs a VP of Services you know this.\n\nBest,\nSam", "job title"),
        ("Ernie, I am writing because you lead Avature's Federal Services business and that matters.\n\nBest,\nSam", "job title"),
        ("Hi Ana,\n\nThis is URGENT and we must talk.\n\nBest,\nSam", "shouting"),
        ("Hi Ana,\n\nGreat news!! Call us.\n\nBest,\nSam", "shouting"),
        ("Hi Ana,\n\n" + "word " * 230 + "\n\nBest,\nSam", "long"),
    ],
)
def test_tone_is_flagged_and_never_stops(body, word):
    done = check(body, first_name="Ana", sender_name="Sam")
    assert any(word in flag for flag in done.flags), done.flags
    assert not any("placeholder" in stop for stop in done.stops)


def test_acronyms_arent_shouting():
    assert check("Hi Ana,\n\nThe ROI and API work for HIPAA.\n\nBest,\nSam").flags == ()


def test_another_reader_can_plug_in_for_tone():
    done = check("Hi Ana,\n\nHello.\n\nBest,\nSam", read_tone=lambda text: ["Sounds stiff."])
    assert "Sounds stiff." in done.flags


def test_linkedin_needs_no_greeting_and_one_liners_pass():
    done = check("Thanks for the time today.", kind="linkedin_message", first_name="Ana", sender_name="Sam")
    assert done.text == "Thanks for the time today." and done.fixes == () and done.stops == ()


def test_a_long_linkedin_block_is_split_and_stops_as_typed():
    body = "We help services teams move faster and it shows up quickly in the numbers. " * 6
    done = check(body, kind="linkedin_message", first_name="Ana")
    assert "\n\n" in done.text and not done.text.startswith("Hi")
    assert done.stops and done.stops_after_fix == ()


def test_a_connection_note_keeps_its_limit_and_its_one_line():
    assert check("x" * 199, kind="linkedin_connect").stops == ()
    done = check("We help services teams move faster. " * 8, kind="linkedin_connect", first_name="Ana")
    assert "under 200" in done.stops[0] and done.stops_after_fix == done.stops
    assert done.fixes == () and "\n" not in done.text


def test_line_endings_are_tidied():
    done = check("Hi Ana,\r\n\r\n\r\n\r\nGood to meet you.  \r\n\r\nBest,\r\nSam\r\n", first_name="Ana", sender_name="Sam")
    assert done.text == "Hi Ana,\n\nGood to meet you.\n\nBest,\nSam"


def test_sentences_dont_split_on_abbreviations_or_decimals():
    assert sentences_of("We saved 3.5 hours, e.g. on setup. Dr. Lee agreed. See example.com/a.b for more.") == ["We saved 3.5 hours, e.g. on setup.", "Dr. Lee agreed.", "See example.com/a.b for more."]


def test_a_list_keeps_its_lines():
    body = "Hi Ana,\n\nThree things:\n- one thing that is worth saying here\n- another thing that is worth saying here\n\nBest,\nSam"
    assert check(body, first_name="Ana", sender_name="Sam").text == body


def test_empty_stays_empty():
    assert check(None).text == "" and check("   ").fixes == () and check("").stops == ()


def test_how_you_run_things_later_in_a_sentence_isnt_opening_on_a_job_title():
    done = check("I wanted to ask about your team and how you run implementations today.\n\nBest,\nSam")
    assert not any("job title" in flag for flag in done.flags)
    assert any("job title" in flag for flag in check("You lead Federal Services at Avature, so this should matter.\n\nBest,\nSam").flags)
    assert any("job title" in flag for flag in check("Since you run delivery at Avature, this should matter.\n\nBest,\nSam").flags)


INTRO_ON_ONE_LINE = """Hi Dana,

Ahead of our scheduled introduction on Tue, Nov 10, three quick questions to help us prepare.

1) Typical kickoff-to-go-live length: a) under 2 months b) 2–4 c) 4–6 d) 6–9 e) 9+ f) varies a lot
2) Most manual phase: a) requirements/solutioning, b) configuration, c) testing/UAT, d) data migration, e) evenly spread
3) Projects per year: a) under 20 b) 20–50 c) 50–100 d) 100+

A reply like 1c, 2b, 3a is all we need.

Best,
Sam"""


def test_an_intro_email_written_without_bold_gets_its_templates_shape():
    done = check(INTRO_ON_ONE_LINE, first_name="Dana", sender_name="Sam Lee", bold_answers=True)
    assert "**1)** Typical kickoff-to-go-live length\n**a)** under 2 months **b)** 2–4 **c)** 4–6 **d)** 6–9 **e)** 9+ **f)** varies a lot\n\n**2)** Most manual phase\n**a)** requirements/solutioning, **b)** configuration" in done.text
    assert "\n\n**3)** Projects per year\n**a)** under 20 **b)** 20–50 **c)** 50–100 **d)** 100+\n\nA reply like 1c, 2b, 3a is all we need." in done.text
    assert any("in bold" in fix for fix in done.fixes) and done.stops_after_fix == ()


def test_an_intro_email_keeps_its_shape_when_read_again_and_bold_already_there_is_left():
    once = check(INTRO_ON_ONE_LINE, first_name="Dana", sender_name="Sam Lee", bold_answers=True).text
    twice = check(once, first_name="Dana", sender_name="Sam Lee", bold_answers=True)
    assert twice.text == once and twice.fixes == ()
    template = "Hi Dana,\n\n**1)** Length\n**a)** under 2 months  **b)** 2-4\n\n**2)** Phase\n**a)** testing  **b)** data\n\nBest,\nSam"
    assert check(template, first_name="Dana", sender_name="Sam Lee", bold_answers=True).text == template


def test_options_on_their_own_line_and_a_bare_numbered_list_are_handled_too():
    apart = check("Hi Dana,\n\n1. Length\na) under 2 months b) 2-4\n2. Phase\na) testing b) data\n\nBest,\nSam", first_name="Dana", sender_name="Sam Lee", bold_answers=True)
    assert "**1)** Length\n**a)** under 2 months **b)** 2-4\n\n**2)** Phase\n**a)** testing **b)** data" in apart.text


def test_only_the_email_with_that_shape_gets_it():
    assert check(INTRO_ON_ONE_LINE, first_name="Dana", sender_name="Sam Lee").text == INTRO_ON_ONE_LINE
