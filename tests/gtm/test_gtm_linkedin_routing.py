"""Routing sorted LinkedIn posts to people (spec 47.3), Rakesh's list, the intent signal, and the weekly digest."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import digest, engage, match, posts, route
from gtm.modules.linkedin_watch.models import EngageItemRecord, PostRecord, WatchProfileRecord
from gtm.modules.notifications.models import NotificationSendRecord
from tests.gtm.factories import make_account, make_deal, make_user
from tests.gtm.test_gtm_linkedin_watch import NOW as _NOW

NOW = _NOW.replace(hour=20, minute=0)
_n = iter(range(1, 10_000))


async def _post(session, company, *, route_to="account_owner", category="high_intent", sub_type=None, priority=3, kind="competitor_comment", baseline=False, test=False, customer=False, competitor_present=False,
                author="Pat Author", why="It matters.", text=None) -> PostRecord:  # fmt: skip
    n = next(_n)
    post, _ = await posts.store_post(
        session, post_url=f"https://www.linkedin.com/feed/update/urn:li:activity:{7390000000000000000 + n}/", post_id=None, author_name=author, author_url=f"https://www.linkedin.com/in/author-{n}/", author_headline=None,
        author_company=company, text=text or f"A post by {company} number {n}", post_age="1d", now=NOW - timedelta(minutes=n), is_test=test,
    )  # fmt: skip
    profile = await session.scalar(select(WatchProfileRecord.id).where(WatchProfileRecord.slug == "srikrishnang"))
    await posts.add_engagement(session, post, who_name="Srikrishnan Ganesan", who_url="https://www.linkedin.com/in/srikrishnang/", who_company="Rocketlane", kind=kind, comment="Congrats!", source="competitor_watch", now=NOW, baseline=baseline, profile_id=profile)
    await match.match_posts(session, [post], NOW)
    post.category, post.route, post.sub_type, post.priority, post.why, post.engage_angle = category, route_to, sub_type, priority, why, "Say something useful."
    post.competitor_present, post.competitor_customer, post.classified_at = competitor_present, customer, NOW
    return post


async def _team(session):
    ae, sdr = await make_user(session, role="ae", name="Bhavya"), await make_user(session, role="sdr", name="Jacob")
    rakesh = await make_user(session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    teciem = await make_account(session, name="Teciem", assigned_to_id=ae, sdr_id=sdr)
    await make_deal(session, teciem, stage="qualified_lead")
    return ae, sdr, rakesh, teciem


async def test_each_kind_of_post_goes_where_the_spec_says(db_session):
    ae, sdr, rakesh, teciem = await _team(db_session)
    risk = await _post(db_session, "Teciem", sub_type="competitor_engagement", priority=1, why="A competitor is pitching their new CCO.")
    influencer = await _post(db_session, "Teciem", sub_type="competitor_engagement", priority=1, kind="influencer_comment")
    satya = await _post(db_session, "Rocketlane", route_to="ignore", category="ignore")
    gokul = await _post(db_session, "Gokul Ventures", route_to="rakesh", category="thought_leadership", priority=2, competitor_present=True)
    manager = await _post(db_session, "Teciem", route_to="sdr_only", category="warm_up")
    first_read = await _post(db_session, "Teciem", sub_type="competitor_engagement", baseline=True)
    unknown = await _post(db_session, "Nobody Inc", route_to="account_owner")
    assert await route.route_new(db_session, NOW) == {"routed": 7, "items": 4} and (await route.route_new(db_session, NOW))["routed"] == 0
    bhavya, jacob, boss = await engage.mine(db_session, ae, NOW), await engage.mine(db_session, sdr, NOW), await engage.mine(db_session, rakesh, NOW)
    by_post = {item.post_ref: item for item in (await db_session.scalars(select(EngageItemRecord))).all()}
    assert by_post[risk.id].deal_risk and by_post[risk.id].high_intent and not by_post[influencer.id].deal_risk  # An influencer's comment is never deal risk.
    assert [row.deal_risk for row in bhavya.engage][:2] == [True, False] and bhavya.engage[0].engaged_by[0].company == "Rocketlane"
    assert {row.post_author for row in bhavya.engage} == {"Pat Author"} and len(bhavya.engage) == 2
    assert len(jacob.engage) == 3 and any(row.route == "sdr_only" for row in jacob.engage) and all(row.route != "sdr_only" for row in bhavya.engage)  # The SDR gets the manager's post alone.
    assert [row.post_url for row in boss.thought_leadership] == [gokul.post_url] and not boss.engage and not bhavya.thought_leadership
    assert not {satya.id, first_read.id, unknown.id} & set(by_post)  # Ignored, a first read, and no account: nothing for My day.
    assert all(post.routed_at == NOW for post in (satya, first_read, unknown, manager))


async def test_a_high_intent_post_puts_a_positive_signal_on_the_account_and_a_competitor_customer_never_a_negative_one(db_session):
    ae, sdr, rakesh, teciem = await _team(db_session)
    await _post(db_session, "Teciem", sub_type="hiring")
    user = await make_account(db_session, name="Uses Rocketlane Inc", assigned_to_id=ae)
    await _post(db_session, "Uses Rocketlane Inc", route_to="account_owner", category="high_intent", sub_type="competitor_customer", customer=True)
    quiet = await _post(db_session, "Teciem", route_to="ae_sdr", category="warm_up")
    await route.route_new(db_session, NOW)
    signals = (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "linkedin_post"))).all()
    assert {(signal.company_name, signal.type, signal.polarity, signal.strength) for signal in signals} == {("Teciem", "linkedin_post", "positive", "strong"), ("Uses Rocketlane Inc", "uses_competitor", "positive", "strong")}
    assert all(signal.ae_user_id == ae for signal in signals) and user and quiet.id  # A warm-up isn't a buying signal.
    # A competitor customer the classifier left as a warm-up is still positive, and only medium.
    later = await _post(db_session, "Uses Rocketlane Inc", route_to="ae_sdr", category="warm_up", customer=True)
    await route.route_new(db_session, NOW)
    assert (await db_session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == f"post:{later.id}"))).strength == "medium"
    assert not (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.polarity == "negative", IntentSignalRecord.source == "linkedin_post"))).all()


async def test_test_posts_make_test_items_and_no_signals(db_session):
    ae, sdr, rakesh, teciem = await _team(db_session)
    fake = await _post(db_session, "Teciem", sub_type="competitor_engagement", test=True)
    await route.route_new(db_session, NOW)
    assert not (await engage.mine(db_session, ae, NOW)).engage and [row.id for row in (await engage.mine(db_session, ae, NOW, show_test=True)).engage]
    assert (await db_session.scalar(select(EngageItemRecord.is_test).where(EngageItemRecord.post_ref == fake.id))) is True
    assert not (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "linkedin_post"))).all()


async def test_rakesh_sees_at_most_15_with_a_competitor_first_and_what_he_misses_is_kept_two_days(db_session):
    ae, sdr, rakesh, teciem = await _team(db_session)
    for index in range(20):
        await _post(db_session, f"Voice {index}", route_to="rakesh", category="thought_leadership", priority=3 if index else 2, competitor_present=index == 19, text=f"Thought {index}")
    await route.route_new(db_session, NOW)
    shown = (await engage.mine(db_session, rakesh, NOW)).thought_leadership
    assert len(shown) == 15 and shown[0].post_text == "Thought 19" and shown[0].priority == 3  # A competitor pitching comes first.
    items = (await db_session.scalars(select(EngageItemRecord))).all()
    expiry = items[0].expires_at
    assert all(item.expires_at == expiry for item in items) and (expiry - NOW) > timedelta(days=1)
    assert len((await engage.mine(db_session, rakesh, expiry - timedelta(minutes=1))).thought_leadership) == 15  # Still there tomorrow.
    assert not (await engage.mine(db_session, rakesh, expiry)).thought_leadership  # Then it expires, and nothing is deleted.
    assert len((await db_session.scalars(select(EngageItemRecord))).all()) == 20


async def test_the_digest_goes_out_monday_morning_once_and_a_test_goes_to_one_person(db_session):
    await _team(db_session)
    monday = (NOW - timedelta(days=NOW.weekday())).replace(hour=18)  # Mid-morning in Los Angeles, winter or summer.
    real = await _post(db_session, "Rocketlane", route_to="intel_digest", category="market_intel", author="Rocketlane", text="Our benchmark report is out", priority=2)
    customer = await _post(db_session, "Uses Rocketlane Inc", route_to="account_owner", category="high_intent", customer=True, why="They run on Rocketlane.")
    fake = await _post(db_session, "Rocketlane", route_to="intel_digest", category="market_intel", test=True, text="A test narrative")
    assert not await digest.due(db_session, monday.replace(hour=12)) and not await digest.due(db_session, monday - timedelta(days=1)) and await digest.due(db_session, monday)
    assert await digest.send(db_session, monday, test_email="rakesh@beacon.li") == 1
    assert await digest.due(db_session, monday)  # A test never counts as the week's.
    assert await digest.send(db_session, monday) == 2
    assert not await digest.due(db_session, monday + timedelta(hours=2)) and not await digest.due(db_session, monday + timedelta(days=1)) and await digest.due(db_session, monday + timedelta(days=7))
    rows = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "linkedin.market_intel", NotificationSendRecord.is_test.is_(False)))).all()
    assert sorted(row.recipients[0] for row in rows) == ["raghav@beacon.li", "rakesh@beacon.li"]
    body = rows[0].body
    assert "Srikrishnan Ganesan (Co-founder & CEO) (Rocketlane): 2 comments on 2 posts" in body and "Our benchmark report is out" in body and "Uses Rocketlane Inc: They run on Rocketlane." in body and "A test narrative" not in body
    assert real.id and customer.id and fake.id
    test_rows = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "linkedin.market_intel", NotificationSendRecord.is_test.is_(True)))).all()
    assert [row.recipients for row in test_rows] == [["rakesh@beacon.li"]] and "A test narrative" in test_rows[0].body and "Our benchmark report" not in test_rows[0].body


async def test_a_week_with_nothing_in_it_counts_as_sent_but_emails_nobody(db_session):
    await _team(db_session)
    monday = (NOW - timedelta(days=NOW.weekday())).replace(hour=18)
    assert await digest.due(db_session, monday)
    assert await digest.send(db_session, monday) == 0
    assert not await digest.due(db_session, monday + timedelta(minutes=1))  # The week is done; the tick doesn't retry it every minute.
    assert not (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "linkedin.market_intel"))).all()
    assert await digest.send(db_session, monday, test_email="rakesh@beacon.li") == 1  # A test still goes to the one who asked.
