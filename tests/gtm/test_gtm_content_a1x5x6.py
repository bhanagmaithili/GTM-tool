"""A1 / X-5 / X-6 leftovers: the Page chain is writer -> SEO -> head, the plan's content channels each have a standard sequence template, and every kind a template uses has a Suggested chain."""
from __future__ import annotations

from gtm.modules.content import suggested
from gtm.modules.content_sequence_templates import templates


def test_the_page_chain_is_the_writer_then_seo_then_the_head():
    assert [who for _, who, _, _ in suggested.TEMPLATES["page"]] == ["author", "seo", "head"]


def test_the_first_pillar_pages_sequence_is_a_page_every_fortnight():
    pillar = templates.BY_KEY["pillar_pages"]
    assert (pillar.piece_kind, pillar.channel, pillar.rhythm, pillar.interval_days) == ("page", "Pillar pages", "custom", 14)


def test_a_newsletter_has_its_own_kind_and_chain_so_a_post_tool_never_offers_it():
    assert templates.BY_KEY["newsletter"].piece_kind == "newsletter"
    assert [who for _, who, _, _ in suggested.TEMPLATES["newsletter"]] == ["author", "head"]


def test_partner_directories_and_analysts_have_templates_on_the_chains_the_plan_names():
    assert templates.BY_KEY["partner_directories"].piece_kind == "listing" and [w for _, w, _, _ in suggested.TEMPLATES["listing"]] == ["seo", "head"]
    assert templates.BY_KEY["analysts_pr"].piece_kind == "pitch"
    assert templates.problems() == []


def test_every_template_names_its_channel_and_goes_to_the_head_through_the_chain_for_its_kind():
    for t in templates.ALL:
        assert t.channel and t.piece_kind in suggested.TEMPLATES, t.key
        assert t.steps[0].kind == "theme_request" and t.steps[-1].kind == "publish", t.key
