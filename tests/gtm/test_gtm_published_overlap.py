"""Ideas and research themes that repeat a title already live are left out; the published list is the whole blog, not only the pages the CRM links to."""
from __future__ import annotations

import uuid

from gtm.modules.content_plan import research_agent
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_backlog import inputs, published

LIVE = ["Why services teams lose margin on implementations", "Customer onboarding checklist for SaaS"]


def test_a_title_with_the_same_words_or_all_the_words_of_a_live_one_overlaps():
    assert published.overlaps("Why services teams lose margin on implementations", LIVE) == LIVE[0]
    assert published.overlaps("Why do services teams lose margin on implementations?", LIVE) == LIVE[0]
    assert published.overlaps("Customer onboarding checklist for SaaS companies in 2026", LIVE) == LIVE[1]  # every word of the live title is in it


def test_a_different_topic_or_a_title_with_no_words_does_not_overlap():
    assert published.overlaps("How AI agents shorten time to go-live", LIVE) is None
    assert published.overlaps("The", LIVE) is None
    assert published.overlaps("Anything at all", []) is None


def test_research_themes_leave_out_a_title_already_live_but_keep_the_rest():
    found = {"questions": ["Why services teams lose margin on implementations", "Which phase of onboarding slips most?"], "gaps": ["How do rivals price implementation work?"]}
    assert research_agent._themes(found, LIVE) == ["Which phase of onboarding slips most?", "How do rivals price implementation work?"]
    assert research_agent._themes(found) == [*found["questions"], *found["gaps"]]  # nothing to compare with: nothing left out


async def test_the_published_list_includes_every_site_article_the_crm_knows_by_address(db_session):
    for n in range(15):  # more than the 10 links a brief carries
        db_session.add(AssetRecord(id=uuid.uuid4(), asset_key=f"blog-{n}", kind="article", title=f"Blog article number {n}", url=f"https://beacon.li/blog/post-{n}"))
    db_session.add(AssetRecord(id=uuid.uuid4(), asset_key="no-address", kind="article", title="No address yet", url=None))
    await db_session.commit()
    titles = await inputs.published_titles(db_session)
    assert all(f"Blog article number {n}" in titles for n in range(15)) and "No address yet" not in titles
