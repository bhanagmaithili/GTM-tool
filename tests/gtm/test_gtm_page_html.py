"""The page renderer (Framer publish, step 1): the approved text's form changes, its words and links never do. Pure: no database."""
from __future__ import annotations

from gtm.modules.content import page_html as ph


def test_headings_start_one_level_below_the_websites_own_title():
    assert ph.render("# One\n\n## Two\n\n### Three") == "<h2>One</h2>\n<h3>Two</h3>\n<h4>Three</h4>"


def test_a_paragraph_joins_its_lines_and_blank_lines_split_paragraphs():
    assert ph.render("first line\nsecond line\n\nnext") == "<p>first line second line</p>\n<p>next</p>"


def test_bold_italic_code_and_links_keep_their_words_and_addresses():
    out = ph.render("A **bold** and *soft* and `code` with [the demo](https://beacon.li/demo?utm_source=x&utm_medium=y) and https://beacon.li/pricing.")
    assert "<strong>bold</strong>" in out and "<em>soft</em>" in out and "<code>code</code>" in out
    assert '<a href="https://beacon.li/demo?utm_source=x&amp;utm_medium=y">the demo</a>' in out  # the author's address, untouched
    assert '<a href="https://beacon.li/pricing">https://beacon.li/pricing</a>.' in out  # the full stop is the sentence's


def test_raw_html_and_scripts_come_out_as_words_and_unsafe_addresses_are_not_links():
    out = ph.render('<script>alert(1)</script> <b>x</b> [bad](javascript:alert(1)) [ok](/pricing) [proto](//evil.test)')
    assert "<script>" not in out and "&lt;script&gt;" in out and "&lt;b&gt;" in out
    assert "javascript:" not in out.replace("[", "").split('href="')[-1] and 'href="javascript' not in out
    assert '<a href="/pricing">ok</a>' in out and 'href="//evil.test"' not in out
    assert "bad" in out and "proto" in out  # the words stay


def test_lists_keep_their_order_and_an_ordered_list_its_start():
    out = ph.render("- a\n- **b**\n\n3. c\n4. d")
    assert out == "<ul><li>a</li><li><strong>b</strong></li></ul>\n<ol start=\"3\"><li>c</li><li>d</li></ol>"


def test_a_table_a_quote_a_rule_and_an_image():
    out = ph.render("| A | B |\n|---|---|\n| 1 | **2** |\n\n> said it\n\n---\n\n![A chart](https://cdn.test/c.png)")
    assert "<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td><strong>2</strong></td></tr></tbody></table>" in out
    assert "<blockquote><p>said it</p></blockquote>" in out and "<hr>" in out
    assert '<img src="https://cdn.test/c.png" alt="A chart">' in out


def test_a_rule_line_after_words_is_not_a_table_or_a_rule_and_empty_text_is_empty():
    assert ph.render("words\n---") == "<p>words ---</p>"
    assert ph.render("") == "" and ph.render(None) == ""  # type: ignore[arg-type]


def test_placeholders_are_found_so_an_unfinished_page_is_not_sent():
    assert ph.placeholders("Hello {{first_name}}, see {{cta:demo}}") == ["{{first_name}}", "{{cta:demo}}"]
    assert ph.placeholders("nothing here") == []


def test_a_faq_section_is_taken_out_of_the_body_and_ends_at_the_next_heading():
    body, faq = ph.split_faq("# Title\n\nIntro.\n\n## FAQ\n\n**Q?** A.\n\n### Sub\n\nmore\n\n## After\n\nEnd.")
    assert faq == "**Q?** A.\n\n### Sub\n\nmore" and "FAQ" not in body and "Intro." in body and "End." in body and "## After" in body
    assert ph.split_faq("## Frequently asked questions\n\nQ") == ("", "Q")
    assert ph.split_faq("No section here.\n\n## Other") == ("No section here.\n\n## Other", "")
    assert ph.split_faq("") == ("", "")


def test_plain_drops_markdown_marks_and_keeps_the_words():
    assert ph.plain("A [link](https://x.y) and **bold** and *soft* and `code`.") == "A link and bold and soft and code."


def test_faq_pairs_read_headings_bold_questions_and_q_a_lines_and_skip_what_is_not_a_pair():
    assert ph.faq_pairs("### Why?\n\nBecause **it** works.\n\n### How long?\n\nA week, see [docs](https://x.y).") == [("Why?", "Because it works."), ("How long?", "A week, see docs.")]
    assert ph.faq_pairs("**Why?** Because.\n\n**How?**\n\nLike this.\n\nnot a pair") == [("Why?", "Because."), ("How?", "Like this.")]
    assert ph.faq_pairs("Q: Why?\nA: Because.\n\nQ: How?\n\nA: Like this.") == [("Why?", "Because."), ("How?", "Like this.")]
    assert ph.faq_pairs("") == []


TITLED = '[Rocketlane vs X guide](https://www.beacon.li/blog/some-post "asset_id: 1234abcd")'


def test_a_link_with_a_title_is_a_real_link_with_the_visible_words_only_and_the_title_is_dropped():
    for title in ('"asset_id: 1234abcd"', "'asset_id: 1234abcd'"):
        out = ph.render(f"Read [the guide](https://www.beacon.li/blog/some-post {title}) first.")
        assert out == '<p>Read <a href="https://www.beacon.li/blog/some-post">the guide</a> first.</p>', title
    assert "asset_id" not in ph.render(TITLED) and "](" not in ph.render(TITLED) and ph.render(TITLED) == '<p><a href="https://www.beacon.li/blog/some-post">Rocketlane vs X guide</a></p>'
    assert ph.render("See [a](<https://www.beacon.li/a> \"t\") and [b](/pricing 't').") == '<p>See <a href="https://www.beacon.li/a">a</a> and <a href="/pricing">b</a>.</p>'


def test_a_titled_link_in_plain_text_fields_keeps_its_words_and_an_untitled_one_is_unchanged():
    assert ph.plain(f"Use the {TITLED} now") == "Use the Rocketlane vs X guide now"
    assert ph.plain("Use [a](https://x.io/a) now") == "Use a now"
    assert ph.render("![alt](https://x.io/i.png \"asset_id: 9\")") == ph.render("![alt](https://x.io/i.png)")
    assert ph.render("[a](javascript:alert(1) \"t\")").count("<a ") == 0  # an unsafe address is still not a link
