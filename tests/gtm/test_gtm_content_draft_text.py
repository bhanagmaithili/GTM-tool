"""Framer reads the agent's draft: a structured JSON draft (h1, answer_first, sections[], faq[], cta, slug, meta_*) goes to Framer as words, not as JSON text. The Body has no h1 and no [S:fact:<id>] source tags, the FAQ
goes in once, the call to action is last, and the meta title, description and address come from the draft when the piece has none of its own. The stored body is never changed, and plain text goes exactly as before.
Against a fake Framer: real Framer is never called.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import text

from gtm.modules.content import draft_text, publish
from gtm.modules.content.tool_publish_framer_channels import ARTICLES, COMPARISON, PILLAR
from tests.gtm.test_gtm_tool_publish_framer import FAKE, _framer, _marketer, _row  # noqa: F401  (the fake Framer and its autouse fixture)
from tests.gtm.test_gtm_tool_publish_framer_channels import _collections, _on

FACT = uuid.uuid4()
DRAFT = {
    "h1": "What a pillar page is",
    "answer_first": f"A pillar page is the one page that answers the whole topic. [S:fact:{FACT}]",
    "meta_title": "Pillar pages explained",
    "meta_description": f"What a pillar page is and why it works. [S:fact:{FACT}]",
    "slug": "What Is A Pillar Page?",
    "sections": [
        {"heading": "Why it works", "body_md": f"It gathers the links. [S:fact:{FACT}] [S:fact:{uuid.uuid4()}]\n\nIt is read once."},
        {"heading": "FAQ", "body_md": "A duplicate of the questions below."},
        {"heading": "How to start", "body_md": "Pick one topic."},
    ],
    "faq": [{"question": "Why one page?", "answer": f"Because it is easier to keep. [S:fact:{FACT}]"}, {"question": "How long?", "answer": "As long as it needs."}],
    "cta": {"text": "Talk to us", "url": "https://www.beacon.li/contact"},
    "unknown_key": "kept in the stored body",
}
BODY = json.dumps(DRAFT)


def test_source_tags_come_out_with_the_space_before_them_and_nothing_else_is_touched():
    assert draft_text.strip_source_tags(f"A claim [S:fact:{FACT}]. Next [S:fact:a][S:fact:b] and [a link](https://x.y).") == "A claim. Next and [a link](https://x.y)."
    assert draft_text.strip_source_tags(f"[S:fact:{FACT}] Starts with one.") == "Starts with one."
    assert draft_text.strip_source_tags(None) == "" and draft_text.strip_source_tags("[Not a tag] stays") == "[Not a tag] stays"


def test_a_draft_becomes_answer_first_then_sections_without_the_h1_then_the_cta_then_the_faq_once():
    seen = draft_text.view(BODY, None, None, None)
    assert seen.structured
    assert "What a pillar page is" not in seen.text and "[S:" not in seen.text and "{" not in seen.text  # no h1, no tags, no JSON
    assert seen.text.startswith("A pillar page is the one page that answers the whole topic.")
    assert "# Why it works" in seen.text and "# How to start" in seen.text
    assert seen.text.count("## FAQ") == 1 and "A duplicate of the questions below." not in seen.text  # the FAQ-headed section is dropped: faq[] has the pairs
    assert seen.text.index("[Talk to us](https://www.beacon.li/contact)") < seen.text.index("## FAQ")  # the call to action is the last of the page's own words
    assert seen.text.index("### Why one page?\n\nBecause it is easier to keep.") > seen.text.index("## FAQ")


def test_meta_and_address_come_from_the_draft_only_when_the_piece_has_none_of_its_own():
    seen = draft_text.view(BODY, None, "", None)
    assert (seen.meta_title, seen.meta_description, seen.slug) == ("Pillar pages explained", "What a pillar page is and why it works.", "what-is-a-pillar-page")
    own = draft_text.view(BODY, "Mine", "My words", "my-address")
    assert (own.meta_title, own.meta_description, own.slug) == ("Mine", "My words", "my-address")


def test_a_faq_section_stays_when_the_draft_has_no_faq_pairs_and_plain_text_goes_exactly_as_it_is():
    no_pairs = {**DRAFT, "faq": []}
    kept = draft_text.view(json.dumps(no_pairs), None, None, None).text
    assert "## FAQ\n\nA duplicate of the questions below." in kept
    plain = "# Intro\n\nPlain words [S:fact:x] stay as written.\n\n## FAQ\n\n### Q?\n\nA.\n"
    seen = draft_text.view(plain, "T", "D", "s")
    assert (seen.text, seen.structured, seen.meta_title, seen.slug) == (plain, False, "T", "s")
    assert draft_text.view('{"not": "a draft"}', None, None, None).structured is False


async def _approved_draft(api, db_session, kind, channel, body=BODY, title="What a pillar page is", own_meta=False):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": title, "kind": kind, "channel": channel, "body": body, "approver_id": str(approver)})).json()["id"]
    if own_meta:
        await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'Own T', publish_meta_description = 'Own D' WHERE id = :id"), {"id": pid})
        await db_session.commit()
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine


async def test_a_pillar_page_draft_reaches_framer_as_words_with_its_own_meta_faq_and_address(api, db_session):
    _collections()
    await _on(api, db_session, PILLAR.slot)
    pid, _ = await _approved_draft(api, db_session, "page", "Pillar pages")
    row = await _row(db_session, pid)
    assert row.state == "staged", row.note
    fields = FAKE.upserts[0]["fields"]
    assert (fields["Title"], fields["Slug"], fields["Meta title"], fields["Meta description"]) == ("What a pillar page is", "what-is-a-pillar-page", "Pillar pages explained", "What a pillar page is and why it works.")
    body = fields["Body"]
    assert "{" not in body and "[S:" not in body and "What a pillar page is" not in body and body.count("Why one page?") == 0  # words, no h1, no tags; the questions are in the FAQ field
    assert body.startswith("<p>A pillar page is the one page that answers the whole topic.</p>") and "<h2>Why it works</h2>" in body and body.rstrip().endswith('<a href="https://www.beacon.li/contact">Talk to us</a></p>')
    faq = fields["FAQ"]
    assert faq.count("Why one page?") == 1 and "Because it is easier to keep." in faq and "[S:" not in faq and "A duplicate of the questions below." not in faq
    stored = (await db_session.execute(text("SELECT body FROM content_pieces WHERE id = :id"), {"id": pid})).scalar_one()
    assert stored == BODY and f"[S:fact:{FACT}]" in stored  # the stored body keeps its tags and its JSON


async def test_the_piece_shows_the_meta_and_address_the_draft_carries_and_its_own_win(api, db_session):
    _collections()
    pid, mine = await _approved_draft(api, db_session, "page", "Pillar pages")
    shown = (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["publish"]
    assert (shown["meta_title"], shown["slug"]) == ("Pillar pages explained", "what-is-a-pillar-page") and "a meta title" not in shown["missing"]
    pid2, mine2 = await _approved_draft(api, db_session, "page", "Pillar pages", own_meta=True)
    shown2 = (await api.get(f"/api/v2/content-pieces/{pid2}", headers=mine2)).json()["publish"]
    assert (shown2["meta_title"], shown2["meta_description"]) == ("Own T", "Own D")


async def test_a_comparison_page_draft_goes_the_same_way_with_its_competitor(api, db_session):
    _collections()
    await _on(api, db_session, COMPARISON.slot)
    pid, mine = await _approved_draft(api, db_session, "comparison_page", "Comparison pages (5 new)", title="Beacon vs Acme")
    assert (await api.patch(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine, json={"details": {"competitor": "Acme"}})).status_code == 200
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    fields = FAKE.upserts[0]["fields"]
    assert fields["Competitor"] == "Acme" and fields["Meta title"] == "Pillar pages explained" and "[S:" not in fields["Body"] and "{" not in fields["Body"]
    assert fields["FAQ"].count("Why one page?") == 1


async def test_an_article_draft_fills_the_five_faq_pairs_once_and_a_plain_text_article_is_as_before(api, db_session):
    _collections()
    await _on(api, db_session, ARTICLES.slot)
    pid, _ = await _approved_draft(api, db_session, "article", "Blog articles", title="Why one page")
    assert (await _row(db_session, pid)).state == "staged"
    fields = FAKE.upserts[0]["fields"]
    assert (fields["FAQ Question 1"], fields["FAQ Question 2"]) == ("Why one page?", "How long?") and "FAQ Question 3" not in fields
    assert fields["FAQ Answer 1"] == "Because it is easier to keep." and "[S:" not in fields["Content"] and "{" not in fields["Content"]
    assert fields["Meta Title"] == "Pillar pages explained"
    FAKE.upserts.clear()
    plain = "# Intro\n\nThe article text [S:fact:keep].\n\n## FAQ\n\n### Why?\n\nBecause.\n"
    pid2, _ = await _approved_draft(api, db_session, "article", "Blog articles", body=plain, title="A plain one", own_meta=True)
    assert (await _row(db_session, pid2)).state == "staged"
    plain_fields = FAKE.upserts[0]["fields"]
    assert "[S:fact:keep]" in plain_fields["Content"] and plain_fields["FAQ Question 1"] == "Why?" and plain_fields["Meta Title"] == "Own T"  # plain text: today's behaviour, tags and all


def test_the_publish_module_reads_the_same_meta_and_address_as_the_framer_write():
    class Piece:
        body, publish_meta_title, publish_meta_description, publish_slug, title, publish_target = BODY, None, None, None, "Fallback title", "Pillar pages"

    assert publish.address_end(Piece) == "what-is-a-pillar-page" and publish.missing(Piece) == []
    Piece.body = "Plain text."
    assert publish.address_end(Piece) == "fallback-title" and publish.missing(Piece) == ["a meta title", "a meta description"]


REAL = {  # the real shape of the Pillar draft (piece 90b1fea4), as the agent wrote it
    "meta_title": "AI implementation platform | Beacon",
    "meta_description": f"How an implementation platform shortens go-live. [S:fact:{FACT}]",
    "slug": "ai-implementation-platform",
    "h1": "The AI implementation platform",
    "answer_first": f"An implementation platform takes a customer from signed to live. [S:fact:{FACT}]",
    "sections": [{"h2": "What it does", "body_md": f"It plans the work. [S:fact:{FACT}]\n\nIt tracks every step."}, {"h2": "Who uses it", "body_md": "Delivery teams."}],
    "faq": [{"q": "What is it?", "a": f"A platform for go-live. [S:fact:{FACT}]"}, {"q": "Who is it for?", "a": "Delivery teams."}],
    "cta_blocks": [{"position": "end", "text": "See it in action", "route": "https://www.beacon.li/demo"}],
    "internal_links": [],
    "schema_hint": "Article",
}


def test_the_real_pillar_shape_is_read_in_full_h2_body_md_q_a_cta_blocks_and_meta():
    seen = draft_text.view(json.dumps(REAL), None, None, None)
    assert (seen.meta_title, seen.slug) == ("AI implementation platform | Beacon", "ai-implementation-platform") and seen.meta_description == "How an implementation platform shortens go-live."
    assert seen.text.startswith("An implementation platform takes a customer from signed to live.") and "The AI implementation platform" not in seen.text
    assert "# What it does\n\nIt plans the work." in seen.text and "# Who uses it\n\nDelivery teams." in seen.text and "[S:" not in seen.text and "schema_hint" not in seen.text
    assert seen.text.index("[See it in action](https://www.beacon.li/demo)") < seen.text.index("## FAQ") and seen.text.count("[See it in action]") == 1  # the 'end' call to action is last, before the FAQ
    assert "### What is it?\n\nA platform for go-live." in seen.text and seen.text.rstrip().endswith("Delivery teams.")


def test_a_call_to_action_goes_where_its_position_says_and_is_linked_only_when_its_route_is_an_address_or_a_path():
    blocks = [{"position": "top", "text": "Start here", "route": "/start"}, {"position": "bottom", "text": "Book a demo", "route": "https://x.io/demo"}, {"position": "end", "text": "Just words", "route": "not a link"}, {"text": "", "route": "/skip"}]
    text_ = draft_text.view(json.dumps({**REAL, "cta_blocks": blocks}), None, None, None).text
    assert text_.index("[Start here](/start)") < text_.index("# What it does") < text_.index("[Book a demo](https://x.io/demo)") < text_.index("Just words") < text_.index("## FAQ")
    assert "not a link" not in text_ and "skip" not in text_.lower()


async def test_the_real_pillar_draft_goes_to_framer_as_a_page_and_as_an_article(api, db_session):
    _collections()
    await _on(api, db_session, PILLAR.slot)
    await _on(api, db_session, ARTICLES.slot)
    body = json.dumps(REAL)
    pid, _ = await _approved_draft(api, db_session, "page", "Pillar pages", body=body, title="The AI implementation platform")
    row = await _row(db_session, pid)
    assert row.state == "staged", row.note  # no 'needs a meta title and a meta description': they come from the draft
    page = FAKE.upserts[0]["fields"]
    assert (page["Meta title"], page["Slug"]) == ("AI implementation platform | Beacon", "ai-implementation-platform")
    assert "{" not in page["Body"] and "[S:" not in page["Body"] and "The AI implementation platform</h" not in page["Body"] and '<a href="https://www.beacon.li/demo">See it in action</a>' in page["Body"]
    assert page["FAQ"].count("What is it?") == 1 and "<h2>What it does</h2>" in page["Body"]
    FAKE.upserts.clear()
    pid2, _ = await _approved_draft(api, db_session, "article", "Blog articles", body=body, title="The AI implementation platform")
    assert (await _row(db_session, pid2)).state == "staged"
    article = FAKE.upserts[0]["fields"]
    assert (article["FAQ Question 1"], article["FAQ Question 2"], article["Meta Title"]) == ("What is it?", "Who is it for?", "AI implementation platform | Beacon") and "[S:" not in article["Content"] and "{" not in article["Content"]
