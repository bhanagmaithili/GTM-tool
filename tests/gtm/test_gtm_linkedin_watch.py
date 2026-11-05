"""The LinkedIn watch list, the post store, and engage items (spec 47.1, 47.3, 47.6 and 47.8; handoff 21:45)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import engage, posts, watchlist
from gtm.modules.linkedin_watch.models import EngageItemRecord, EngagementRecord, PostRecord, WatchProfileRecord
from gtm.modules.linkedin_watch.schemas import EngageAck, WatchProfileChange, WatchProfileIn, WatchResults
from gtm.modules.watchtower import signado
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_user, token_for

# After the migration's seed rows, whenever the suite runs, so the history order holds.
NOW = utc_now_naive().replace(second=0, microsecond=0) + timedelta(hours=1)
POST = "https://www.linkedin.com/feed/update/urn:li:activity:7390000000000000001/"


async def _seeded(session) -> list[WatchProfileRecord]:
    return list((await session.scalars(select(WatchProfileRecord).order_by(WatchProfileRecord.created_at))).all())


async def _reader(session, role: str = "admin"):
    user = await make_user(session, role=role, name="Rakesh")
    await watchlist.set_reader(session, user, user, NOW)
    return user


async def test_the_seed_is_the_approved_ten_and_an_eleventh_active_is_refused(db_session):
    admin = await make_user(db_session, role="admin", name="Annie")
    shown = await watchlist.view(db_session, NOW)
    assert (shown.active, shown.max_active) == (10, 10)
    assert {(p.name.split(" (")[0], p.type, p.company) for p in shown.profiles} >= {("Srikrishnan Ganesan", "competitor", "Rocketlane"), ("Rod Cherkas", "influencer", None)}
    assert {event.said for event in shown.history} >= {"added Peter Ord (Founder & CEO)"}
    with pytest.raises(Conflict, match="10 profiles are active"):
        await watchlist.add(db_session, admin, WatchProfileIn(name="Eleventh", profile_url="linkedin.com/in/Eleventh-One", type="competitor", company="Rocketlane"), NOW)
    paused = await watchlist.add(db_session, admin, WatchProfileIn(name="Eleventh", profile_url="https://www.linkedin.com/in/Eleventh-One?x=1", type="competitor", company="Rocketlane", active=False), NOW)
    assert paused.profile_url == "https://www.linkedin.com/in/eleventh-one/"
    with pytest.raises(Conflict, match="on the list already"):
        await watchlist.add(db_session, admin, WatchProfileIn(name="Again", profile_url="linkedin.com/in/eleventh-one/", type="influencer", active=False), NOW)
    with pytest.raises(Unprocessable):
        await watchlist.add(db_session, admin, WatchProfileIn(name="Bad", profile_url="https://example.com/someone", type="influencer", active=False), NOW)


async def test_pause_resume_and_archive_are_logged_and_nothing_is_deleted(db_session):
    admin = await make_user(db_session, role="admin", name="Annie")
    first = (await _seeded(db_session))[0]
    await watchlist.edit(db_session, admin, first.id, WatchProfileChange(active=False), NOW)
    added = await watchlist.add(db_session, admin, WatchProfileIn(name="New one", profile_url="linkedin.com/in/new-one", type="influencer"), NOW + timedelta(minutes=1))
    with pytest.raises(Conflict):
        await watchlist.edit(db_session, admin, first.id, WatchProfileChange(active=True), NOW)  # The new one took its place.
    await watchlist.archive(db_session, admin, added.id, NOW + timedelta(minutes=2))
    await watchlist.edit(db_session, admin, first.id, WatchProfileChange(active=True, notes="Back on"), NOW + timedelta(hours=1))
    resumed = await db_session.get(WatchProfileRecord, first.id, populate_existing=True)
    assert resumed.active and resumed.baseline_at == NOW + timedelta(hours=1) and resumed.last_post_url is None
    shown = await watchlist.view(db_session, NOW)
    assert next(p for p in shown.profiles if p.id == added.id).archived
    assert [event.said.split(" ")[0] for event in shown.history[:4]] == ["resumed", "removed", "added", "paused"]
    # Removed by mistake: adding the address again brings the same row back, paused here as all 10 are active.
    back = await watchlist.add(db_session, admin, WatchProfileIn(name="New one again", profile_url="https://www.linkedin.com/in/New-One/", type="competitor", active=False), NOW + timedelta(hours=2))
    assert back.id == added.id and back.archived_at is None and back.type == "competitor" and back.baseline_at == NOW + timedelta(hours=2)
    assert (await watchlist.view(db_session, NOW)).history[0].said == "added New one again back"


async def test_only_the_reader_gets_the_list_as_it_is_now(db_session):
    reader, rep = await _reader(db_session), await make_user(db_session, role="ae")
    assert (await posts.watched_for(db_session, rep)).profiles == []
    listed = await posts.watched_for(db_session, reader)
    assert len(listed.profiles) == 10
    await watchlist.edit(db_session, reader, listed.profiles[0].id, WatchProfileChange(active=False), NOW)
    assert len((await posts.watched_for(db_session, reader)).profiles) == 9  # The next read uses the new list.


async def test_results_go_in_the_store_once_and_a_first_read_is_a_baseline(db_session):
    reader = await _reader(db_session)
    profile = (await _seeded(db_session))[0]
    seen = {"post_url": POST, "post_author_name": "Asha Rao", "post_author_url": "https://www.linkedin.com/in/asha-rao/", "post_text_snippet": "We're hiring an Implementation Consultant", "competitor_comment_snippet": "Congrats!", "comment_age": "1d"}
    taken = await posts.take_results(db_session, reader, WatchResults(profile_id=profile.id, status="ok", checked_at=NOW, posts=[seen]), NOW)
    assert (taken.new_posts, taken.engagements) == (1, 1)
    # The same post under its other id, from a second profile, is still one post.
    other = (await _seeded(db_session))[1]
    again = {**seen, "post_url": "https://www.linkedin.com/feed/update/urn:li:ugcPost:7390000000000000999/", "competitor_comment_snippet": "Great hire"}
    await posts.take_results(db_session, reader, WatchResults(profile_id=other.id, posts=[again]), NOW)
    rows = (await db_session.scalars(select(PostRecord))).all()
    assert len(rows) == 1
    engagements = (await db_session.scalars(select(EngagementRecord).order_by(EngagementRecord.seen_at))).all()
    assert [(row.kind, row.baseline) for row in engagements] == [("competitor_comment", True), ("competitor_comment", True)]
    # A later read of the first profile isn't a baseline.
    later = {**seen, "post_url": "https://www.linkedin.com/feed/update/urn:li:activity:7390000000000000002/", "post_text_snippet": "Our onboarding backlog"}
    await posts.take_results(db_session, reader, WatchResults(profile_id=profile.id, checked_at=NOW + timedelta(days=1), posts=[later]), NOW + timedelta(days=1))
    assert (await db_session.scalar(select(EngagementRecord).where(EngagementRecord.baseline.is_(False)))).who_name == profile.name
    # A warning shows on the card.
    await posts.take_results(db_session, reader, WatchResults(profile_id=profile.id, status="checkpoint", posts=[]), NOW)
    assert next(p for p in (await watchlist.view(db_session, NOW)).profiles if p.id == profile.id).last_status == "checkpoint"
    with pytest.raises(Forbidden):
        await posts.take_results(db_session, await make_user(db_session, role="ae"), WatchResults(profile_id=profile.id), NOW)


async def test_watchtower_routes_use_the_reps_own_token(db_session):
    import httpx

    from app.database import get_session
    from app.main import app
    from gtm.modules.linkedin_send import tokens

    reader, rep = await _reader(db_session), await make_user(db_session, role="ae")

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for who, expected in ((reader, 10), (rep, 0)):
            token, _ = tokens.issue(who, datetime.utcnow())
            listed = await client.get("/api/v1/linkedin/competitor-watch", headers={"Authorization": f"Bearer {token}"})
            assert listed.status_code == 200 and len(listed.json()["profiles"]) == expected
        token, _ = tokens.issue(rep, datetime.utcnow())
        assert (await client.get("/api/v1/linkedin/engage-checks", headers={"Authorization": f"Bearer {token}"})).json() == {"items": []}
    app.dependency_overrides.pop(get_session, None)


async def test_the_card_is_for_admins_only(db_session, api):
    admin, rep = await make_user(db_session, role="admin"), await make_user(db_session, role="ae")
    assert (await api.get("/api/v2/linkedin-watch", headers=bearer(token_for(rep, "ae")))).status_code == 403
    assert (await api.get("/api/v2/linkedin-watch", headers=bearer(token_for(admin, "admin")))).json()["active"] == 10


async def _item(session, company, *, route="account_owner", kind="post", deal_risk=False, high_intent=False, priority=3, user=None, comment="Love this", created=NOW):
    post, _ = await posts.store_post(session, post_url=f"https://www.linkedin.com/feed/update/urn:li:activity:{uuid.uuid4().int % 10**18}/", post_id=None, author_name="Teciem",
                                     author_url="https://www.linkedin.com/company/teciem/", author_headline=None, author_company="Teciem", text=f"News {uuid.uuid4()}", post_age="1d", now=created)  # fmt: skip
    await posts.add_engagement(session, post, who_name="Srikrishnan Ganesan", who_url="https://www.linkedin.com/in/srikrishnang/", who_company="Rocketlane", kind="competitor_comment", comment=comment, source="competitor_watch", now=created)
    item = EngageItemRecord(post_ref=post.id, company_id=company, user_id=user, route=route, kind=kind, deal_risk=deal_risk, high_intent=high_intent, priority=priority,
                            person_name="Jo Lee", person_url="https://www.linkedin.com/in/jo-lee/", created_at=created)  # fmt: skip
    session.add(item)
    await session.flush()
    return item


async def test_engage_on_linkedin_puts_deal_risk_first_and_one_engagement_closes_it_for_both(db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Bhavya"), await make_user(db_session, role="sdr", name="Jacob")
    account = await make_account(db_session, name="Teciem", assigned_to_id=ae, sdr_id=sdr)
    warm = await _item(db_session, account, route="ae_sdr", priority=3)
    risk = await _item(db_session, account, deal_risk=True, high_intent=True, priority=1)
    intent = await _item(db_session, account, high_intent=True, priority=2)
    sdr_only = await _item(db_session, account, route="sdr_only")
    mine = await engage.mine(db_session, ae, NOW)
    assert [row.id for row in mine.engage] == [risk.id, intent.id, warm.id]
    assert mine.engage[0].engaged_by[0].comment == "Love this" and mine.engage[0].account.name == "Teciem"
    assert sdr_only.id in {row.id for row in (await engage.mine(db_session, sdr, NOW)).engage}
    assert {item.id for item in (await engage.checks_for(db_session, sdr, NOW)).items} == {warm.id, risk.id, intent.id, sdr_only.id}
    await engage.done_by_hand(db_session, sdr, risk.id, NOW)
    assert risk.id not in {row.id for row in (await engage.mine(db_session, ae, NOW)).engage}


async def test_watchtower_confirms_a_comment_on_the_post_or_any_engagement_with_the_person(db_session):
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="WellSky", assigned_to_id=ae)
    exact, fallback_old, fallback_new, profile, missed = [await _item(db_session, account, kind=kind) for kind in ("post", "post", "post", "profile", "post")]
    later = (NOW + timedelta(days=3)).isoformat()
    body = EngageAck.model_validate({"results": [
        {"id": str(exact.id), "found": True, "checked_at": later, "evidence": {"type": "comment", "match": "post_id", "age": "1h"}},
        {"id": str(fallback_old.id), "found": True, "checked_at": later, "evidence": {"type": "comment", "match": "author_fallback", "age": "2w"}},
        {"id": str(fallback_new.id), "found": True, "checked_at": later, "evidence": {"type": "comment", "match": "author_fallback", "age": "1d", "comment_snippet": "Agreed"}},
        {"id": str(profile.id), "found": True, "checked_at": later, "evidence": {"type": "reaction", "match": "author"}},
        {"id": str(missed.id), "found": False, "checked_at": later},
    ]})  # fmt: skip
    assert await engage.acknowledge(db_session, ae, body, NOW + timedelta(days=3)) == 3
    closed = {row.id: (row.closed_how, (row.evidence or {}).get("comment_snippet")) for row in (await db_session.scalars(select(EngageItemRecord).execution_options(populate_existing=True))).all()}
    assert closed[exact.id][0] == "commented" and closed[fallback_new.id] == ("commented", "Agreed") and closed[profile.id][0] == "reacted"
    assert closed[fallback_old.id][0] is None and closed[missed.id][0] is None  # A comment from before the item doesn't count.


async def test_a_signado_lead_with_a_post_goes_in_the_same_store(db_session):
    lead = {"id": "S1", "name": "Dana Whitfield", "linkedin_url": "https://www.linkedin.com/in/dana/", "company": "Larkspur", "domain": "larkspur.io", "engagement_type": "comment",
            "source": "Rocketlane", "post_url": POST, "post_text": "Onboarding backlog doubled"}  # fmt: skip
    await signado.take_in(db_session, [lead], NOW)
    post = await db_session.scalar(select(PostRecord))
    engaged = await db_session.scalar(select(EngagementRecord))
    assert (post.post_id, post.text_snippet) == ("activity:7390000000000000001", "Onboarding backlog doubled")
    assert (engaged.kind, engaged.who_name, engaged.signal_id is not None) == ("signado", "Dana Whitfield", True)
    assert json.loads(json.dumps(await db_session.scalar(text("SELECT count(*) FROM linkedin_post")))) == 1


async def test_only_a_post_by_a_watched_competitor_says_dont_engage_on_it(db_session):
    """5 Nov 2026: every row said "The post is a competitor's", on prospects' own posts and Sales Navigator items alike."""
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Teciem", assigned_to_id=ae)
    db_session.add(WatchProfileRecord(name="Rival Rep", slug="rival-rep", profile_url="https://www.linkedin.com/in/rival-rep/", type="competitor", company="Rivalco", active=True, baseline_at=NOW, created_at=NOW, updated_at=NOW))
    own = await _item(db_session, account)
    signal = IntentSignalRecord(company_id=account, source="salesnav", type="job_change", detail="Now VP Services", person="Teresa Anania")
    db_session.add(signal)
    await db_session.flush()
    sales_nav = EngageItemRecord(signal_ref=signal.id, company_id=account, user_id=ae, route="salesnav", kind="profile", priority=2, person_name="Teresa Anania", person_url="https://www.linkedin.com/in/teresa-anania/", created_at=NOW)
    db_session.add(sales_nav)
    rival_post, _ = await posts.store_post(db_session, post_url="https://www.linkedin.com/feed/update/urn:li:activity:4242/", post_id=None, author_name="Someone at Rivalco",
                                           author_url="https://www.linkedin.com/in/someone-else/", author_headline=None, author_company="Rivalco", text="Our product is great", post_age="1d", now=NOW)  # fmt: skip
    by_company = EngageItemRecord(post_ref=rival_post.id, company_id=account, route="account_owner", kind="post", priority=2, created_at=NOW)
    by_person, _ = await posts.store_post(db_session, post_url="https://www.linkedin.com/feed/update/urn:li:activity:4343/", post_id=None, author_name="Rival Rep",
                                          author_url="https://www.linkedin.com/in/Rival-Rep/", author_headline=None, author_company=None, text="Hiring!", post_age="1d", now=NOW)  # fmt: skip
    by_profile = EngageItemRecord(post_ref=by_person.id, company_id=account, route="account_owner", kind="post", priority=2, created_at=NOW)
    db_session.add_all([by_company, by_profile])
    await db_session.flush()
    shown = {row.id: row.competitor_post for row in (await engage.mine(db_session, ae, NOW)).engage}
    assert shown == {own.id: False, sales_nav.id: False, by_company.id: True, by_profile.id: True}
