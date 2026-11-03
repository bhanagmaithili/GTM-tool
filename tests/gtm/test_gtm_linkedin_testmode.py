"""Test mode: posts an admin injects are marked, hidden from real lists, digests and alerts, and put away in one click (spec 47.9 B10)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import classify, engage, match, posts, route, testmode, watchlist
from gtm.modules.linkedin_watch.models import EngageItemRecord, PostRecord
from gtm.modules.linkedin_watch.schemas import SeenPost, WatchResults
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.platform.errors import Forbidden
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_linkedin_watch import NOW as _NOW

NOW = _NOW.replace(hour=20, minute=0)
URL = "https://www.linkedin.com/feed/update/urn:li:activity:7390000000000000777/"
SRI = "https://www.linkedin.com/in/srikrishnang/"


def _body(*urls: str) -> WatchResults:
    return WatchResults(profile_url=SRI, posts=[SeenPost(post_url=url, post_author_name="Teciem Lead", post_author_url="https://www.linkedin.com/in/teciem-lead/", post_author_company="Teciem",
                                                       post_text_snippet=f"Test post {index}", competitor_comment_snippet="Congrats!", post_age="1d", comment_age="1d") for index, url in enumerate(urls)])  # fmt: skip


async def _setup(session):
    admin, rep = await make_user(session, role="admin", name="Annie"), await make_user(session, role="ae", name="Bhavya")
    await make_user(session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    teciem = await make_account(session, name="Teciem", assigned_to_id=rep)
    await make_deal(session, teciem, stage="qualified_lead")
    return admin, rep, teciem


async def test_only_an_admin_can_inject_and_a_test_post_never_merges_with_the_real_one(db_session):
    admin, rep, _ = await _setup(db_session)
    real, _ = await posts.store_post(db_session, post_url=URL, post_id=None, author_name="Teciem Lead", author_url="https://www.linkedin.com/in/teciem-lead/", author_headline=None, author_company="Teciem",
                                     text="Test post 0", post_age="1d", now=NOW)  # fmt: skip
    with pytest.raises(Forbidden):
        await testmode.inject(db_session, rep, _body(URL), NOW)
    taken = await testmode.inject(db_session, admin, _body(URL, URL.replace("777", "778")), NOW)
    assert (taken.posts, taken.new_posts, taken.engagements) == (2, 2, 2)
    assert (await testmode.inject(db_session, admin, _body(URL), NOW)).new_posts == 0  # The same test post again is the same one.
    stored = (await db_session.scalars(select(PostRecord))).all()
    assert sorted((post.is_test, post.post_id.startswith("test:") if post.is_test else True) for post in stored) == [(False, True), (True, True), (True, True)] and real.is_test is False


async def test_the_v1_route_takes_test_posts_from_an_admins_token_only(db_session):
    import httpx

    from app.database import get_session
    from app.main import app
    from gtm.modules.linkedin_send import tokens

    admin, rep, _ = await _setup(db_session)

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    body = _body(URL).model_dump(mode="json") | {"test": True}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        denied = await client.post("/api/v1/linkedin/competitor-watch/results", json=body, headers={"Authorization": f"Bearer {tokens.issue(rep, datetime.utcnow())[0]}"})
        done = await client.post("/api/v1/linkedin/competitor-watch/results", json=body, headers={"Authorization": f"Bearer {tokens.issue(admin, datetime.utcnow())[0]}"})
    app.dependency_overrides.pop(get_session, None)
    assert denied.status_code == 403 and done.status_code == 200 and done.json() == {"posts": 1, "new_posts": 1, "engagements": 1}
    assert (await db_session.scalar(select(PostRecord.is_test))) is True


async def test_test_items_stay_hidden_make_no_signal_and_one_click_puts_it_all_away(db_session, api):
    admin, rep, teciem = await _setup(db_session)
    await testmode.inject(db_session, admin, _body(URL), NOW)
    fake = await db_session.scalar(select(PostRecord))
    await match.match_posts(db_session, [fake], NOW)
    fake.category, fake.route, fake.sub_type, fake.priority, fake.why, fake.classified_at = "high_intent", "account_owner", "competitor_engagement", 1, "A competitor is pitching.", NOW
    real, _ = await posts.store_post(db_session, post_url=URL.replace("777", "900"), post_id=None, author_name="Real Lead", author_url="https://www.linkedin.com/in/real-lead/", author_headline=None,
                                     author_company="Teciem", text="Real one", post_age="1d", now=NOW)  # fmt: skip
    await posts.add_engagement(db_session, real, who_name="Srikrishnan Ganesan", who_url=SRI, who_company="Rocketlane", kind="competitor_comment", comment="Hi", source="competitor_watch", now=NOW)
    await match.match_posts(db_session, [real], NOW)
    real.category, real.route, real.priority, real.classified_at = "warm_up", "ae_sdr", 3, NOW
    assert await route.route_new(db_session, NOW) == {"routed": 2, "items": 2}
    assert not (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "linkedin_post"))).all()  # No signal, so no alert, from test data.
    # The rep sees only the real one, and isn't told there's a test one.
    assert [row["post_text"] for row in (await api.get("/api/v2/engage/mine", headers=bearer(token_for(rep, "ae")))).json()["engage"]] == ["Real one"]
    assert (await api.get("/api/v2/engage/mine", headers=bearer(token_for(rep, "ae")))).json()["test_items"] == 0
    hidden = await engage.mine(db_session, rep, NOW)  # What the module counts. The route zeroes it for anyone who isn't an admin.
    assert hidden.test_items == 1 and [row.post_text for row in hidden.engage] == ["Real one"]
    assert (await api.get("/api/v2/engage/mine", headers=bearer(token_for(admin, "admin")))).json()["test_items"] == 0  # Annie has no items of her own.
    assert {row.post_text for row in (await engage.mine(db_session, rep, NOW, show_test=True)).engage} == {"Real one", "Test post 0"}
    shown = await watchlist.view(db_session, NOW)
    assert (shown.test_posts, shown.test_items) == (1, 1)
    assert (await api.post("/api/v2/linkedin-watch/test/archive", headers=bearer(token_for(rep, "ae")))).status_code == 403
    done = await api.post("/api/v2/linkedin-watch/test/archive", headers=bearer(token_for(admin, "admin")))
    assert done.json() == {"posts": 1, "items": 1}
    assert [row.post_text for row in (await engage.mine(db_session, rep, NOW, show_test=True)).engage] == ["Real one"]  # Gone even with show test on.
    assert (await db_session.scalar(select(EngageItemRecord.closed_how).where(EngageItemRecord.is_test.is_(True)))) == "archived"
    assert len((await db_session.scalars(select(PostRecord))).all()) == 2 and real.archived_at is None  # Nothing deleted, and the real post is untouched.
    shown = await watchlist.view(db_session, NOW)
    assert (shown.test_posts, shown.test_items) == (0, 0) and (await classify.waiting(db_session))[0] == 0
    assert (await api.post("/api/v2/linkedin-watch/test/archive", headers=bearer(token_for(admin, "admin")))).json() == {"posts": 0, "items": 0}


async def test_a_test_digest_comes_only_from_test_posts_and_goes_to_rakesh_alone(db_session, api):
    admin, rep, _ = await _setup(db_session)
    await testmode.inject(db_session, admin, _body(URL), NOW)
    fake = await db_session.scalar(select(PostRecord))
    fake.category, fake.route, fake.classified_at, fake.why = "market_intel", "intel_digest", NOW, "A competitor narrative."
    sent = await api.post("/api/v2/linkedin-watch/test/digest", headers=bearer(token_for(admin, "admin")))
    assert sent.status_code == 200 and sent.json() == {"queued": 1}
    rows = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "linkedin.market_intel"))).all()
    assert [(row.recipients, row.is_test) for row in rows] == [(["rakesh@beacon.li"], True)] and "Test post 0" in rows[0].body
    assert (await api.post("/api/v2/linkedin-watch/test/digest", headers=bearer(token_for(rep, "ae")))).status_code == 403
    assert NOW - timedelta(days=1) < fake.first_seen_at <= NOW
