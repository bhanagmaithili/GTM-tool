"""The scout only makes a card from a thread that is about one of its community's topics; an unrelated thread makes none, a thread already on a card stays, and a community with no topics is never judged."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from gtm.modules.community_cards.models import CommunityCardRecord as Card
from gtm.modules.community_watch import relevance
from gtm.modules.community_watch.models import CommunityWatchRecord as Watch
from gtm.modules.marketing_plan import audits_scout

TOPICS = "customer onboarding, implementation, time to value, go-live delays"


def test_a_thread_is_relevant_when_all_the_words_of_one_topic_are_in_it_ignoring_case_plurals_and_small_words():
    assert relevance.matching_topic("How do you speed up Customer Onboarding for enterprise clients?", TOPICS) == "customer onboarding"
    assert relevance.matching_topic("Our implementations keep slipping", TOPICS) == "implementation"
    assert relevance.matching_topic("What is the average time to the value for a new SaaS tool?", TOPICS) == "time to value"
    assert relevance.matching_topic("Why is my go-live delayed again", "go-live delays") == "go-live delays"  # -ed and -s endings count as the same word


def test_an_unrelated_thread_is_not_relevant_and_a_community_with_no_topics_is_never_judged():
    assert relevance.matching_topic("Looking for neighborhood data for my real estate app", TOPICS) is None
    assert relevance.relevant("Looking for neighborhood data for my real estate app", TOPICS) is False
    assert relevance.relevant("anything at all", None) is True and relevance.relevant("anything at all", " \n ") is True
    assert relevance.matching_topic("customer", "customer onboarding") is None  # a topic needs all its words


async def _watch(session, keywords):
    entry = Watch(id=uuid.uuid4(), name="r/CustomerSuccess", kind="subreddit", url="https://www.reddit.com/r/CustomerSuccess/", keywords=keywords, active=True)
    session.add(entry)
    await session.flush()
    return entry


def _found(**kw):
    return {"title": "How do you shorten customer onboarding?", "question": "Our onboarding takes months.", "thread_url": "https://www.reddit.com/r/CustomerSuccess/comments/abc1/shorten_onboarding/", "community": "r/CustomerSuccess", **kw}


async def _cards(session):
    return list((await session.scalars(select(Card))).all())


async def test_a_relevant_thread_makes_a_card_an_unrelated_one_makes_none_and_a_known_thread_stays(db_session):
    await _watch(db_session, TOPICS)
    await audits_scout.card_for(db_session, None, _found(), None)  # no owner: no task id, but the card is made
    assert len(await _cards(db_session)) == 1
    unrelated = _found(title="Neighborhood data for a real estate app?", question="Where can I get neighborhood data?", thread_url="https://www.reddit.com/r/CustomerSuccess/comments/zzz9/neighborhood_data/")
    await audits_scout.card_for(db_session, None, unrelated, None)
    assert len(await _cards(db_session)) == 1  # the unrelated thread made no card
    again = _found(title="Totally different words now", question="nothing about topics")
    await audits_scout.card_for(db_session, None, again, None)  # the same thread, found again: it stays and no second card is made
    assert len(await _cards(db_session)) == 1


async def test_a_community_with_no_topics_gets_a_card_for_every_thread(db_session):
    await _watch(db_session, None)
    await audits_scout.card_for(db_session, None, _found(title="Neighborhood data?", question="real estate"), None)
    assert len(await _cards(db_session)) == 1
