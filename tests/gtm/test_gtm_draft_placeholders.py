"""An unfilled {UTM_LINK} placeholder is taken out (with the space before it) of the Framer and Brevo draft text only; the stored body is never changed."""
from __future__ import annotations

import json

from gtm.modules.content import draft_text
from gtm.modules.content import tool_publish_brevo as brevo
from gtm.modules.content.draft_placeholders import strip_link_placeholders


def test_helper_strips_token_and_spaces_before_it_only():
    assert strip_link_placeholders("Read more {UTM_LINK}.") == "Read more."
    assert strip_link_placeholders("Read more \t {UTM_CTA_LINK}\nNext") == "Read more\nNext"
    assert strip_link_placeholders("Plain words, a {brace} and UTM_LINK stay.") == "Plain words, a {brace} and UTM_LINK stay."


def test_framer_plain_body_is_cleaned_in_the_draft_not_in_the_body():
    body = "Hello team. Learn more {UTM_LINK}\n\nBye."
    kept = body
    assert draft_text.view(body, "t", "d", "s").text == "Hello team. Learn more\n\nBye."
    assert body == kept == "Hello team. Learn more {UTM_LINK}\n\nBye."


def test_framer_structured_draft_is_cleaned():
    body = json.dumps({"h1": "Title", "answer_first": "The answer {UTM_LINK}.", "sections": [{"heading": "One", "body": "Words here {UTM_LINK}"}], "slug": "title"})
    kept = body
    text = draft_text.view(body, None, None, None).text
    assert "UTM_" not in text and "The answer." in text and "Words here" in text
    assert body == kept and "{UTM_LINK}" in body


def test_framer_text_without_a_token_is_identical():
    body = "No placeholder here, just words. [a link](https://example.com)"
    assert draft_text.view(body, "t", "d", "s").text == body


def test_brevo_body_text_is_cleaned_and_keeps_subject_rule():
    body = "Subject: News\n\nHello team {UTM_LINK}\nSee below."
    kept = body
    assert brevo.body_text(body) == "Hello team\nSee below."
    assert body == kept and "{UTM_LINK}" in body


def test_brevo_text_without_a_token_is_identical():
    assert brevo.body_text("Hello team,\nSee below.") == "Hello team,\nSee below."
