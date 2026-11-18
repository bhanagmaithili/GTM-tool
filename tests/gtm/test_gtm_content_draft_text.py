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


SENTENCE = "Request a demo to see how Beacon can execute implementation work inside your product."
FIRST_REAL = {  # Deploy's read of the first Pillar draft: the call to action's sentence is already the start of the last section, and its route is a name, not an address
    **REAL,
    "sections": [*REAL["sections"], {"h2": "See how execution fits your implementation process", "body_md": f"{SENTENCE} It plugs into the work you already do."}],
    "cta_blocks": [{"position": "End of page", "text": SENTENCE, "route": "demo_request"}],
}


CONTACT = "https://www.beacon.li/contact-us"
LINK_JSON = json.dumps({"demo_request": CONTACT})


def _words_of(draft: dict, links: str | None = None) -> str:
    return draft_text.view(json.dumps(draft), None, None, None, links).text


def test_a_call_to_action_already_in_the_page_is_said_once_and_a_symbolic_route_is_never_a_link_without_a_mapping():
    said = _words_of(FIRST_REAL)
    assert said.count(SENTENCE) == 1 and "demo_request" not in said and "](" not in said  # once, words only
    assert said.count("Request a demo to see how Beacon") == 1


def test_with_a_mapping_the_first_place_the_sentence_stands_becomes_the_link_not_a_second_copy():
    said = _words_of(FIRST_REAL, LINK_JSON)
    link = f"[{SENTENCE[:-1]}]({CONTACT})."
    assert said.count("Request a demo to see how Beacon") == 1 and link + " It plugs into the work you already do." in said
    assert "demo_request" not in said


def test_a_call_to_action_not_in_the_page_is_added_once_as_words_or_as_a_link_when_mapped():
    other = {**FIRST_REAL, "sections": REAL["sections"]}
    plain = _words_of(other)
    assert plain.count(SENTENCE) == 1 and "](demo_request)" not in plain and plain.index(SENTENCE) < plain.index("## FAQ")
    linked = _words_of(other, json.dumps({"Demo Request": CONTACT}))  # a name is read without case or spaces
    assert linked.count(SENTENCE) == 1 and f"[{SENTENCE}]({CONTACT})" in linked


def test_position_words_are_read_loosely_and_never_raise():
    def where(position) -> str:
        text_ = _words_of({**REAL, "cta_blocks": [{"position": position, "text": "Go now", "route": "/go"}]})
        return "after the answer" if text_.index("[Go now](/go)") < text_.index("# What it does") else "last"

    assert [where(p) for p in ("End of page", "Top of page", "After intro", "after_answer", "bottom", "Footer")] == ["last", "after the answer", "after the answer", "after the answer", "last", "last"]
    assert [where(p) for p in ("somewhere odd", "", None, 7, ["x"])] == ["last"] * 5  # unknown goes last


def test_the_admins_link_names_are_one_json_object_of_https_addresses_and_anything_else_is_said_in_plain_words():
    assert draft_text.check_link_names(None) is None and draft_text.check_link_names("  ") is None and draft_text.check_link_names(LINK_JSON) is None
    assert draft_text.link_map(LINK_JSON) == {"demo_request": CONTACT} and draft_text.link_map(None) == {} and draft_text.link_map("") == {}
    assert "not valid JSON" in draft_text.check_link_names("demo_request=https://x.io") and "JSON object" in draft_text.check_link_names("[1, 2]")
    for bad in ("http://www.beacon.li/contact-us", "/contact-us", "javascript:alert(1)", "www.beacon.li", "ftp://x.io/a", ""):
        said = draft_text.check_link_names(json.dumps({"demo_request": bad}))
        assert said and "demo_request" in said and "https://" in said, bad
        assert draft_text.link_map(json.dumps({"demo_request": bad})) == {}  # never a half-used map
    assert "needs a name" in draft_text.check_link_names(json.dumps({" ": CONTACT})) and "full https:// address" in draft_text.check_link_names(json.dumps({"a": ["x"]}))


async def test_the_slots_link_names_reach_the_framer_body_and_without_them_the_call_to_action_is_words_only(api, db_session):
    _collections()
    body = json.dumps(FIRST_REAL)
    admin = (await _marketer(db_session, "admin"))[1]
    pillar = {"collection": "Pillar pages", "live_page_base": "https://www.beacon.li/pillar/"}
    assert (await api.put(f"/api/v2/content-pieces/publish-slots/{PILLAR.slot}", headers=admin, json={"enabled": True, "settings": pillar})).status_code == 200
    pid, _ = await _approved_draft(api, db_session, "page", "Pillar pages", body=body, title="First pillar")
    assert (await _row(db_session, pid)).state == "staged"
    plain = FAKE.upserts[0]["fields"]["Body"]
    assert plain.count("Request a demo to see how Beacon") == 1 and "<a " not in plain.split("See how execution")[1] and "demo_request" not in plain  # words only, once
    FAKE.upserts.clear()
    mapped = await api.put(f"/api/v2/content-pieces/publish-slots/{PILLAR.slot}", headers=admin, json={"settings": {"cta_links": LINK_JSON}})
    assert mapped.status_code == 200 and json.loads(mapped.json()["settings"]["cta_links"]) == {"demo_request": CONTACT}
    pid2, _ = await _approved_draft(api, db_session, "page", "Pillar pages", body=body, title="Second pillar")
    assert (await _row(db_session, pid2)).state == "staged"
    linked = FAKE.upserts[0]["fields"]["Body"]
    assert linked.count("Request a demo to see how Beacon") == 1 and f'<a href="{CONTACT}">{SENTENCE[:-1]}</a>.' in linked


async def test_the_link_names_are_saved_on_all_three_framer_slots_by_an_admin_and_a_wrong_one_is_refused_in_plain_words(api, db_session):
    admin = (await _marketer(db_session, "admin"))[1]
    marketer = (await _marketer(db_session))[1]
    for slot in (PILLAR.slot, COMPARISON.slot, ARTICLES.slot):
        url = f"/api/v2/content-pieces/publish-slots/{slot}"
        assert "cta_links" in next(v for v in (await api.get("/api/v2/content-pieces/publish-slots", headers=admin)).json() if v["key"] == slot)["setting_names"]
        ok = await api.put(url, headers=admin, json={"settings": {"cta_links": LINK_JSON}})
        assert ok.status_code == 200 and json.loads(ok.json()["settings"]["cta_links"]) == {"demo_request": CONTACT}
        for bad, words in (("demo_request=https://x.io", "not valid JSON"), ('{"demo_request": "http://www.beacon.li/contact-us"}', "full https:// address"), ('{"demo_request": "/contact-us"}', "full https:// address"), ('{"demo_request": "javascript:alert(1)"}', "full https:// address"), ('["x"]', "JSON object")):
            refused = await api.put(url, headers=admin, json={"settings": {"cta_links": bad}})
            assert refused.status_code == 422 and words in refused.text, (bad, refused.text)
        assert json.loads((await api.put(url, headers=admin, json={"settings": {}})).json()["settings"]["cta_links"]) == {"demo_request": CONTACT}  # a refused save changed nothing
        assert (await api.put(url, headers=marketer, json={"settings": {"cta_links": "{}"}})).status_code == 403  # not an admin
        cleared = await api.put(url, headers=admin, json={"settings": {"cta_links": None}})
        assert cleared.status_code == 200 and "cta_links" not in cleared.json()["settings"]


ARTICLE = "An onboarding platform shortens go-live.\n\n# Why it matters\n\nIt plans the work. Request a demo of the planner in the next section.\n\n# Where to go from here\n\nIt keeps every step visible.\n\nInterested in seeing Beacon? Request a demo.\n\n## FAQ\n\n### What is it?\n\nA platform. Request a demo to learn more."
DEMO = {"demo_request": CONTACT}


def test_an_articles_closing_request_a_demo_links_to_the_demo_address_once_and_only_those_words():
    linked = draft_text.view(ARTICLE, None, None, None, LINK_JSON, "article").text
    assert linked.count(f"[Request a demo]({CONTACT})") == 1 and "Interested in seeing Beacon? [Request a demo](" + CONTACT + ")." in linked
    assert "Request a demo of the planner" in linked and f"[Request a demo]({CONTACT}) of the planner" not in linked  # a mention in the middle is never linked
    assert "A platform. Request a demo to learn more." in linked  # nor one in the FAQ
    assert linked.replace(f"[Request a demo]({CONTACT})", "Request a demo") == ARTICLE  # nothing else changed


def test_without_a_mapping_or_for_other_kinds_or_when_already_a_link_the_article_goes_exactly_as_it_was():
    assert draft_text.view(ARTICLE, None, None, None, None, "article").text == ARTICLE and draft_text.view(ARTICLE, None, None, None, "", "article").text == ARTICLE
    assert draft_text.view(ARTICLE, None, None, None, json.dumps({"other": CONTACT}), "article").text == ARTICLE  # no demo_request: never guessed
    for kind in ("page", "comparison_page", "post", None):
        assert draft_text.view(ARTICLE, None, None, None, LINK_JSON, kind).text == ARTICLE
    done = ARTICLE.replace("Interested in seeing Beacon? Request a demo.", "Interested in seeing Beacon? [Request a demo](https://www.beacon.li/other).")
    assert draft_text.view(done, None, None, None, LINK_JSON, "article").text == done  # already a link: left alone, not linked twice
    html = ARTICLE.replace("Request a demo.", '<a href="https://x.io">Request a demo</a>.')
    assert draft_text.view(html, None, None, None, LINK_JSON, "article").text == html
    assert draft_text.link_closing_demo(ARTICLE, DEMO) != ARTICLE and draft_text.link_closing_demo("", DEMO) == "" and draft_text.link_closing_demo(ARTICLE, {}) == ARTICLE


def test_only_the_last_paragraph_before_the_faq_counts_so_a_heading_a_list_or_an_earlier_paragraph_is_never_linked():
    cases = [
        "Intro.\n\nRequest a demo today.\n\n# More\n\nThe end.",  # the demo words are not in the last paragraph
        "Intro.\n\n# Request a demo",  # the last block is a heading
        "Intro.\n\n- Request a demo\n- Book a demo",  # a list
        "Intro.\n\n1. Request a demo",
    ]
    for text_ in cases:
        assert draft_text.link_closing_demo(text_, DEMO) == text_, text_
    assert draft_text.link_closing_demo("Intro.\n\nBook a demo or Request a demo.", DEMO) == f"Intro.\n\nBook a demo or [Request a demo]({CONTACT}).", "the last of the words in the paragraph"
    assert draft_text.link_closing_demo("Intro.\n\nSchedule a demo.\n\n## Frequently asked questions\n\n### Q?\n\nA.", DEMO).count(f"[Schedule a demo]({CONTACT})") == 1


def test_a_structured_article_draft_gets_the_same_link_and_the_pillar_page_is_unchanged():
    draft = {**REAL, "sections": [*REAL["sections"], {"h2": "Next", "body_md": "Interested in seeing Beacon? Request a demo."}], "cta_blocks": []}
    assert f"Interested in seeing Beacon? [Request a demo]({CONTACT})." in draft_text.view(json.dumps(draft), None, None, None, LINK_JSON, "article").text
    assert "[Request a demo](" not in draft_text.view(json.dumps(draft), None, None, None, LINK_JSON, "page").text
    assert draft_text.view(json.dumps(FIRST_REAL), None, None, None, LINK_JSON, "page").text == draft_text.view(json.dumps(FIRST_REAL), None, None, None, LINK_JSON).text  # a Pillar page reads as before


async def test_an_article_in_framer_links_its_closing_request_a_demo_only_when_the_slot_has_the_demo_address(api, db_session):
    _collections()
    await _on(api, db_session, ARTICLES.slot)
    admin = (await _marketer(db_session, "admin"))[1]
    pid, _ = await _approved_draft(api, db_session, "article", "Blog articles", body=ARTICLE, title="Closing link, none", own_meta=True)
    assert (await _row(db_session, pid)).state == "staged"
    plain = FAKE.upserts[0]["fields"]["Content"]
    assert "<a " not in plain.split("Interested in seeing Beacon?")[1].split("<h")[0] and plain.count("Request a demo") >= 2  # words only, as before
    FAKE.upserts.clear()
    saved = await api.put(f"/api/v2/content-pieces/publish-slots/{ARTICLES.slot}", headers=admin, json={"settings": {"cta_links": LINK_JSON}})
    assert saved.status_code == 200
    pid2, _ = await _approved_draft(api, db_session, "article", "Blog articles", body=ARTICLE, title="Closing link, mapped", own_meta=True)
    assert (await _row(db_session, pid2)).state == "staged"
    linked = FAKE.upserts[0]["fields"]["Content"]
    assert linked.count(f'<a href="{CONTACT}">Request a demo</a>') == 1 and "Request a demo of the planner" in linked


# A link to a route NAME is not an address of ours: the pipeline's own Markdown link to /demo_request would be a dead link on the website.
BLOG_CLOSING = "Intro.\n\nInterested in seeing Beacon? [Request a demo](/demo_request). Confirm the migration plan first.\n\n## FAQ\n\n### Q?\n\nA."


def test_the_blogs_own_link_to_the_demo_route_name_becomes_the_admins_address_once():
    for kind in ("article", "page", "comparison_page", "post", None):
        out = draft_text.view(BLOG_CLOSING, None, None, None, LINK_JSON, kind).text
        assert out.count(f"[Request a demo]({CONTACT})") == 1 and "/demo_request" not in out and "demo_request" not in out, kind
        assert out.replace(f"[Request a demo]({CONTACT})", "[Request a demo](/demo_request)") == BLOG_CLOSING  # nothing else changed


def test_with_no_address_for_the_route_the_link_is_taken_off_and_the_words_stay():
    for links in (None, "", json.dumps({"other": CONTACT}), "not json", json.dumps({"demo_request": "http://insecure.example/x"})):
        for kind in ("article", "page", None):
            out = draft_text.view(BLOG_CLOSING, None, None, None, links, kind).text
            assert "Interested in seeing Beacon? Request a demo. Confirm the migration plan first." in out and "](" not in out and "demo_request" not in out, (links, kind)


def test_every_way_of_writing_the_route_name_is_read_and_a_real_link_is_never_touched():
    for target in ("/demo_request", "demo_request", "#demo_request", "/Demo_Request/", "/demo_request?utm=x", "/demo-request", " /demo_request ", "<demo_request>"):
        text_ = f"See [Request a demo]({target}) now."
        assert draft_text.rewrite_symbolic_links(text_, DEMO) == f"See [Request a demo]({CONTACT}) now.", target
        assert draft_text.rewrite_symbolic_links(text_, {}) == "See Request a demo now.", target
    anchor = 'See <a href="/demo_request" class="x">Request a demo</a> now.'
    assert draft_text.rewrite_symbolic_links(anchor, DEMO) == f"See [Request a demo]({CONTACT}) now." and draft_text.rewrite_symbolic_links(anchor, {}) == "See Request a demo now."
    for keep in ("A [real link](https://www.example.com/demo_request_guide) stays.", "A [path](/pricing) stays.", "A [page](https://www.beacon.li/contact-us) stays.", '<a href="https://x.io">Request a demo</a>', "Plain demo_request word", "[](/demo_request) empty"):
        assert draft_text.rewrite_symbolic_links(keep, DEMO) == keep or keep.startswith("[](/demo_request)"), keep
    assert draft_text.rewrite_symbolic_links("[](/demo_request) empty", DEMO) == " empty"  # a link with no words has nothing to keep
    assert draft_text.rewrite_symbolic_links("", DEMO) == "" and draft_text.rewrite_symbolic_links(None, DEMO) is None


def test_a_closing_sentence_already_linked_by_the_route_name_is_one_correct_link_and_the_call_to_action_block_is_not_said_twice():
    draft = {**REAL, "sections": [*REAL["sections"], {"h2": "Next", "body_md": "Interested in seeing Beacon? [Request a demo](/demo_request). Confirm the migration."}], "cta_blocks": [{"position": "End of page", "text": "Interested in seeing Beacon? Request a demo", "route": "demo_request"}]}
    for kind in ("article", "page", "comparison_page"):
        out = draft_text.view(json.dumps(draft), None, None, None, LINK_JSON, kind).text
        assert out.count("Request a demo") == 1 and out.count(f"[Request a demo]({CONTACT})") == 1 and "/demo_request" not in out, kind
        plain = draft_text.view(json.dumps(draft), None, None, None, None, kind).text
        assert plain.count("Request a demo") == 1 and "[Request a demo](" not in plain and "demo_request" not in plain, kind
    block = {**REAL, "cta_blocks": [{"position": "End of page", "text": "Request a demo to see how Beacon fits.", "route": "/demo_request"}]}
    assert f"[Request a demo to see how Beacon fits.]({CONTACT})" in draft_text.view(json.dumps(block), None, None, None, LINK_JSON, "page").text  # a path-looking route name is not an address
    assert "Request a demo to see how Beacon fits." in draft_text.view(json.dumps(block), None, None, None, None, "page").text and "/demo_request" not in draft_text.view(json.dumps(block), None, None, None, None, "page").text


def test_the_route_name_link_is_rewritten_in_an_faq_answer_and_a_pillar_page_without_one_is_unchanged():
    draft = {**REAL, "faq": [{"q": "How?", "a": "Just [request a demo](#demo_request) today."}], "cta_blocks": []}
    assert f"Just [request a demo]({CONTACT}) today." in draft_text.view(json.dumps(draft), None, None, None, LINK_JSON, "article").text
    assert "Just request a demo today." in draft_text.view(json.dumps(draft), None, None, None, None, "article").text
    assert draft_text.view(json.dumps(FIRST_REAL), None, None, None, LINK_JSON, "page").text == draft_text.view(json.dumps(FIRST_REAL), None, None, None, LINK_JSON).text


def test_the_route_name_reader_knows_only_route_names():
    assert draft_text.symbolic("/demo_request") == "demo_request" and draft_text.symbolic("/pricing") is None and draft_text.symbolic(None) is None and draft_text.symbolic("") is None
    assert draft_text.symbolic("https://www.beacon.li/demo_request") is None  # an address is an address


TITLED_LINK = '[Rocketlane vs X guide](https://www.beacon.li/blog/some-post "asset_id: 1234abcd")'


def _html_of(draft: dict, links: str | None = None) -> str:
    from gtm.modules.content import page_html

    return page_html.render(_words_of(draft, links))


def test_a_markdown_link_with_a_title_reaches_the_website_as_a_real_link_in_every_place_the_words_stand():
    draft = {
        "answer_first": f"Start with {TITLED_LINK}.",
        "sections": [{"h2": "Next", "body_md": f"Also read {TITLED_LINK}."}],
        "faq": [{"q": "Where?", "a": f"In {TITLED_LINK}."}],
        "cta_blocks": [{"position": "end", "text": f"Read {TITLED_LINK} today.", "route": ""}],
    }
    said = _words_of(draft)
    assert said.count(TITLED_LINK) == 4  # the stored words are passed on as the agent wrote them
    out = _html_of(draft)
    assert out.count('<a href="https://www.beacon.li/blog/some-post">Rocketlane vs X guide</a>') == 4
    assert "asset_id" not in out and "](" not in out and "[Rocketlane" not in out


def test_a_titled_link_to_the_route_name_is_rewritten_like_an_untitled_one_and_a_real_titled_link_is_untouched():
    for target in ("/demo_request", "demo_request", "#demo_request"):
        text_ = f'Interested in seeing Beacon? [Request a demo]({target} "asset_id: 77"). Confirm the migration.'
        assert draft_text.rewrite_symbolic_links(text_, DEMO) == f"Interested in seeing Beacon? [Request a demo]({CONTACT}). Confirm the migration.", target
        assert draft_text.rewrite_symbolic_links(text_, {}) == "Interested in seeing Beacon? Request a demo. Confirm the migration.", target
    keep = f"Read {TITLED_LINK} now."
    assert draft_text.rewrite_symbolic_links(keep, DEMO) == keep


def test_a_call_to_action_block_with_no_route_links_only_to_the_optional_default_address_never_a_guess():
    plain = {**FIRST_REAL, "sections": REAL["sections"], "cta_blocks": [{"position": "End of page", "text": "See how Beacon executes implementation work alongside your existing tools.", "route": ""}]}
    words = "See how Beacon executes implementation work alongside your existing tools."
    assert f"[{words}]" not in _words_of(plain) and _words_of(plain).count(words) == 1  # no address given: words only
    assert f"[{words}]" not in _words_of(plain, LINK_JSON)  # demo_request is for the route NAME; a route-less block is not guessed into it
    with_default = json.dumps({"demo_request": CONTACT, "default": CONTACT})
    assert f"[{words}]({CONTACT})" in _words_of(plain, with_default) and _words_of(plain, with_default).count(words) == 1
    named = {**plain, "cta_blocks": [{"position": "end", "text": words, "route": "contact_us"}]}
    assert f"[{words}]" not in _words_of(named, with_default)  # a route that is not in the map stays words (default is only for NO route)
    assert f"[{words}]({CONTACT})" in _words_of(named, json.dumps({"Contact Us": CONTACT}))  # a name the admin mapped links
    inside = {**plain, "sections": [*REAL["sections"], {"h2": "Close", "body_md": f"{words} It plugs in."}]}
    assert f"[{words[:-1]}]({CONTACT})." in _words_of(inside, with_default) and _words_of(inside, with_default).count("See how Beacon executes") == 1  # already in the page: linked there once


FACT_A, FACT_B = "cf18c5c9-d81b-4330-8d6c-f70f4081ef5b", "7a1b2c3d-0000-4000-8000-000000000001"
CMP = {  # Data's read of the real Comparison draft (piece 13477663): the keys and the shapes of its values, redacted
    "meta_title": "Beacon vs PSA software | Beacon",
    "meta_description": "How Beacon compares with PSA software for implementation work.",
    "slug": "beacon-vs-psa-software",
    "h1": "Beacon vs PSA software",
    "answer_first": "Beacon executes implementation work; a PSA tool tracks it.",
    "summary_table": [
        {"criterion": "Primary role", "beacon": "Execute implementation work; complement existing project-management tools.", "other": "Not stated publicly", "source_url": ""},
        {"criterion": "Work automated", "beacon": f"Configuration work is one validated example: a global order-to-cash software provider reported configuration tasks completed about 85% faster with Beacon agents. [S:fact:{FACT_A}]", "other": "Not stated publicly", "source_url": ""},
        {"criterion": "Where it fits in the project", "beacon": f"Runs alongside the tools you already use. [S:fact:{FACT_B}]", "other": "Not stated publicly", "source_url": ""},
    ],
    "when_to_choose_other": "Keep evaluating your PSA software when your immediate need is the work it already supports in your organization. This page does not assess any specific PSA product.",
    "when_to_choose_beacon": "Evaluate Beacon when your team wants to address the execution of implementation work, rather than only assess project visibility.",
    "use_together": "Keep your project tool; Beacon does the implementation work it tracks. Use the demo to examine how execution fits alongside your existing setup.",
    "sections": [{"h2": "How the two differ", "body_md": "Read [how to manage configuration dependencies](https://www.beacon.li/blog/how-to-manage-configuration-dependencies-in-complex-enterprise-software-implementations \"asset_id: a6a57739-1\") and [how to standardize enterprise SaaS implementations](https://www.beacon.li/blog/how-to-standardize-enterprise-saas-implementations \"asset_id: 91dc4ad0-2\")."}],
    "faq": [{"q": "Do I replace my PSA tool?", "a": "No. Keep it."}],
    "cta": {"text": "See how Beacon executes implementation work alongside your existing tools.", "route": "demo_request"},
    "last_verified": "2026-11-18",
}
CMP_WORDS = "See how Beacon executes implementation work alongside your existing tools."


def test_a_cta_object_with_a_route_name_links_through_the_slots_names_and_is_words_only_without_them():
    plain = _words_of(CMP)
    assert plain.count(CMP_WORDS) == 1 and "demo_request" not in plain and f"[{CMP_WORDS}]" not in plain
    linked = _words_of(CMP, LINK_JSON)
    assert linked.count(CMP_WORDS) == 1 and f"[{CMP_WORDS}]({CONTACT})" in linked and linked.index(CMP_WORDS) < linked.index("## FAQ")
    assert f"[{CMP_WORDS}]({CONTACT})" not in _words_of({**CMP, "cta": {"text": CMP_WORDS, "route": "pricing_page"}}, LINK_JSON)  # a route name the admin has not mapped stays words
    string_cta = _words_of({**CMP, "cta": "Talk to us"})
    assert string_cta.count("Talk to us") == 1  # a cta written as one string goes as before


def test_the_summary_table_is_a_markdown_table_with_the_rival_in_its_column_and_no_source_tags():
    said = draft_text.view(json.dumps(CMP), None, None, None, rival="PSA software").text
    assert "# At a glance\n\n| Criterion | Beacon | PSA software |\n| --- | --- | --- |\n| Primary role | Execute implementation work; complement existing project-management tools. | Not stated publicly |" in said
    assert said.count("| Not stated publicly |") == 3 and "[S:" not in said and "Source" not in said.split("# At a glance")[1].split("# How the two differ")[0]  # no source column when no row has an address
    assert "| Criterion | Beacon | Other |" in _words_of(CMP)  # no rival known: Other
    assert "| Criterion | Beacon | Acme |" in _words_of({**CMP, "competitor": "Acme"})  # the draft may name it itself
    sourced = {**CMP, "summary_table": [{**CMP["summary_table"][0], "source_url": "https://example.com/p"}, CMP["summary_table"][1]]}
    out = _words_of(sourced)
    assert "| Criterion | Beacon | Other | Source |" in out and "[Source](https://example.com/p)" in out
    assert said.index("# At a glance") < said.index("# How the two differ")  # right after the answer, before the sections


def test_the_choose_parts_use_together_and_last_verified_follow_the_sections_in_plain_words():
    said = draft_text.view(json.dumps(CMP), None, None, None, rival="PSA software").text
    order = [said.index(x) for x in ("# How the two differ", "# When to choose PSA software", "# When to choose Beacon", "# Using them together", "Last verified: 18 Nov 2026", CMP_WORDS, "## FAQ")]
    assert order == sorted(order)
    assert "Keep evaluating your PSA software when your immediate need" in said and "Keep your project tool; Beacon does the implementation work it tracks." in said
    assert "# When to choose the other option" in _words_of(CMP) and "Last verified: not-a-date" in _words_of({**CMP, "last_verified": "not-a-date"})
    assert "{" not in said and "'" not in said.split("# When to choose PSA software")[0].split("# At a glance")[0]  # nothing as raw JSON or a Python repr


def test_other_ways_of_writing_the_table_and_the_parts_are_read_and_nothing_unreadable_is_shown_as_raw_json():
    for table in (
        {"columns": ["Criterion", "Beacon", "Other"], "rows": [["Role", "Does the work", "Tracks it"]]},
        [["Criterion", "Beacon", "Other"], ["Role", "Does the work", "Tracks it"]],
        {"headers": ["Criterion", "Beacon"], "rows": [{"Criterion": "Role", "Beacon": "Does the work"}]},
        "| Criterion | Beacon |\n| --- | --- |\n| Role | Does the work |",
    ):
        out = _words_of({**CMP, "summary_table": table})
        assert "| Role |" in out and "Does the work" in out and "{" not in out.split("# How the two differ")[0], table
    listed = _words_of({**CMP, "when_to_choose_beacon": ["Fast go-live", {"title": "Capacity", "body": "More done"}], "use_together": {"items": ["One", "Two"]}})
    assert "- Fast go-live\n- **Capacity:** More done" in listed and "- One\n- Two" in listed
    odd = _words_of({**CMP, "summary_table": 7, "when_to_choose_other": None, "use_together": 3.5})
    assert "At a glance" not in odd and "When to choose the other" not in odd and "{" not in odd
    pipe = _words_of({**CMP, "summary_table": [{"criterion": "A|B", "beacon": "x\ny", "other": "z"}]})
    assert "| A\\|B | x y | z |" in pipe


async def test_the_real_comparison_draft_reaches_framer_with_a_linked_cta_a_table_the_titled_links_and_the_faq_once(api, db_session):
    _collections()
    await _on(api, db_session, COMPARISON.slot)
    admin = (await _marketer(db_session, "admin"))[1]
    assert (await api.put(f"/api/v2/content-pieces/publish-slots/{COMPARISON.slot}", headers=admin, json={"settings": {"cta_links": LINK_JSON}})).status_code == 200
    pid, mine = await _approved_draft(api, db_session, "comparison_page", "Comparison pages", body=json.dumps(CMP), title="Beacon vs PSA software")
    assert (await api.patch(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine, json={"details": {"competitor": "PSA software"}})).status_code == 200
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    fields = FAKE.upserts[0]["fields"]
    body = fields["Body"]
    assert f'<a href="{CONTACT}">{CMP_WORDS[:-1]}</a>' in body and body.count("See how Beacon executes") == 1 and "demo_request" not in body
    assert body.count('<a href="https://www.beacon.li/blog/how-to-manage-configuration-dependencies-in-complex-enterprise-software-implementations">how to manage configuration dependencies</a>') == 1
    assert "asset_id" not in body and "](" not in body and "[S:" not in body and "{" not in body and "&quot;" not in body
    assert "<th>PSA software</th>" in body or "PSA software" in body.split("When to choose")[0]
    assert "Last verified: 18 Nov 2026" in body and "Do I replace my PSA tool?" not in body and fields["FAQ"].count("Do I replace my PSA tool?") == 1
    assert fields["Competitor"] == "PSA software" and fields["Meta title"] == "Beacon vs PSA software | Beacon"
