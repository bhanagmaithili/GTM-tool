"""A hand-made piece of a Framer kind with a blank or wrong channel never skips Framer in silence: the piece's tool block says so in plain words and what to do. A piece whose channel is loosely the plan's
("Comparison pages (5 new)", "pillar pages") still goes to its slot as before, and a kind shared with other channels (a Case study is an article) says nothing. Against a fake Framer: real Framer is never called.
"""
from __future__ import annotations

from tests.gtm.test_gtm_tool_publish_framer import FAKE, _framer  # noqa: F401  (the fake Framer and its autouse fixture)
from tests.gtm.test_gtm_tool_publish_framer_channels import _approved


async def _tool(api, headers, pid):
    answer = await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_a_comparison_page_with_no_channel_says_it_cannot_go_to_framer(api, db_session):
    pid, mine = await _approved(api, db_session, "comparison_page", None)
    view = await _tool(api, mine, pid)
    assert view["slot"] is None and view["state"] == "none"
    assert "no channel" in view["note"] and "cannot go to Framer" in view["note"] and "Comparison pages" in view["note"]


async def test_a_comparison_page_on_another_channel_says_which_channel_it_needs(api, db_session):
    pid, mine = await _approved(api, db_session, "comparison_page", "Blog articles")
    note = (await _tool(api, mine, pid))["note"]
    assert 'channel ("Blog articles") is not the Framer channel' in note and "Comparison pages" in note


async def test_a_blog_article_or_a_page_with_no_channel_names_its_channel(api, db_session):
    article, mine = await _approved(api, db_session, "article", None)
    assert "Blog articles" in (await _tool(api, mine, article))["note"]
    page, mine = await _approved(api, db_session, "page", "")
    assert "Pillar pages" in (await _tool(api, mine, page))["note"]


async def test_a_channel_that_is_loosely_the_plan_channel_still_goes_to_its_slot_with_no_note(api, db_session):
    for kind, channel, slot in (("comparison_page", "Comparison pages (5 new)", "marketing.framer_comparison"), ("page", "pillar  pages", "marketing.framer_publish"), ("article", "Blog articles (3)", "marketing.framer_articles")):
        pid, mine = await _approved(api, db_session, kind, channel)
        view = await _tool(api, mine, pid)
        assert view["slot"] == slot and view["note"] is None


async def test_a_case_study_and_other_non_framer_pieces_say_nothing(api, db_session):
    pid, mine = await _approved(api, db_session, "article", "Case studies")
    view = await _tool(api, mine, pid)
    assert view["slot"] is None and view["note"] is None  # an article on another channel is not a Framer miss
    pid, mine = await _approved(api, db_session, "page", "Comparison pages")
    assert (await _tool(api, mine, pid))["note"] is None  # a page is Pillar's kind; its other channels are not claimed
