"""Who a post's author is in the CRM, and sorting posts with the Intent Tracking Agent (spec 47.2)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import select

from gtm.integrations.studio import StudioError
from gtm.modules.linkedin_watch import classify, match, posts, watchlist
from gtm.modules.linkedin_watch.models import ClassifyBatchRecord, PostRecord
from gtm.modules.linkedin_watch.vocabulary import CLASSIFY_ATTEMPTS, CLASSIFY_SLOT
from gtm.modules.sourcing.models import StudioJobSlotRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio as _FakeStudio
from tests.gtm.sourcing_helpers import wire_agents
from tests.gtm.test_gtm_linkedin_watch import NOW


class FakeStudio(_FakeStudio):
    """The agent's query is "POSTS: " and a JSON body, which the shared fake doesn't know."""

    async def run_agent(self, access, *, agent_id, query, metadata):
        if self.fail_start:
            raise self.fail_start
        assert query.startswith("POSTS: ")
        self.agent_calls.append({"agent_id": agent_id, "metadata": metadata, "access": access})
        self.started.append((agent_id, json.loads(query[len("POSTS: "):])))


async def _ready(session) -> None:
    """The agent's key and ID, and sorting switched on."""
    await wire_agents(session, CLASSIFY_SLOT)
    (await watchlist.settings_of(session)).classify_on = True


async def _post(session, n: int = 0, *, company: str | None = "Acme", url: str | None = None, headline: str | None = None, text: str | None = None) -> PostRecord:
    post, _ = await posts.store_post(
        session, post_url=f"https://www.linkedin.com/feed/update/urn:li:activity:{7390000000000000000 + n}/", post_id=None, author_name=f"Author {n}", author_url=url or f"https://www.linkedin.com/in/author-{n}/",
        author_headline=headline, author_company=company, text=text or f"Post number {n}", post_age="1d", now=NOW + timedelta(seconds=n),
    )  # fmt: skip
    await posts.add_engagement(session, post, who_name="Srikrishnan Ganesan", who_url="https://www.linkedin.com/in/srikrishnang/", who_company="Rocketlane", kind="competitor_comment", comment="Congrats!", source="competitor_watch", now=NOW)
    return post


async def test_a_post_is_matched_to_its_authors_account_by_person_then_by_company(db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Bhavya"), await make_user(db_session, role="sdr", name="Jacob")
    teciem = await make_account(db_session, name="Teciem", assigned_to_id=ae, sdr_id=sdr)
    await make_deal(db_session, teciem, stage="qualified_lead")
    neogov = await make_account(db_session, name="NEOGOV")
    await make_deal(db_session, neogov, stage="demo_scheduled")
    await make_prospect(db_session, neogov, first_name="Jo", last_name="Lee", linkedin_url="https://www.linkedin.com/in/jo-lee/")
    wellsky = await make_account(db_session, name="WellSky")
    await make_deal(db_session, wellsky, stage="closed_won")
    await make_deal(db_session, wellsky, stage="demo_done")
    nofit = await make_account(db_session, name="Nofit Co", disposition="not_a_fit")
    found = [
        await _post(db_session, 1, company="Teciem"),
        await _post(db_session, 2, company=None, url="https://www.linkedin.com/in/Jo-Lee?x=1"),
        await _post(db_session, 3, company=None, headline="Chief Customer Officer at WellSky | Speaker"),
        await _post(db_session, 4, company="Rocketlane"),
        await _post(db_session, 5, company="Nobody Inc"),
        await _post(db_session, 6, company="Nofit Co"),
    ]
    assert await match.match_posts(db_session, found, NOW) == 6 and await match.match_posts(db_session, found, NOW) == 0
    teciem_post, contact_post, client_post, competitor_post, stranger, no_fit = found
    assert (teciem_post.crm_status, teciem_post.crm_deal_stage, teciem_post.crm_ae, teciem_post.crm_sdr, teciem_post.crm_company_id) == ("qualified", "qualified_lead", "Bhavya", "Jacob", teciem)
    assert (contact_post.crm_status, contact_post.crm_company_id) == ("open_deal", neogov)
    assert (client_post.crm_status, client_post.crm_deal_stage) == ("client", "closed_won")
    assert (competitor_post.crm_status, competitor_post.crm_company_id) == ("competitor", None)
    assert stranger.crm_status is None and stranger.crm_matched_at == NOW and match.crm_match_of(stranger) is None
    assert no_fit.crm_status == "not_a_fit" and no_fit.crm_company_id == nofit
    assert match.crm_match_of(teciem_post) == {"company_id": str(teciem), "company": "Teciem", "domain": teciem_post.crm_domain, "status": "qualified", "deal_stage": "qualified_lead", "ae": "Bhavya", "sdr": "Jacob"}


async def test_nothing_is_sent_until_an_admin_switches_sorting_on(db_session):
    studio = FakeStudio()
    admin = await make_user(db_session, role="admin", name="Annie")
    await wire_agents(db_session, CLASSIFY_SLOT)  # The agent's slot is on and has its ID already, as it is for other jobs.
    await _post(db_session, 1)
    slot = await db_session.get(StudioJobSlotRecord, CLASSIFY_SLOT)
    assert slot.ready and (await watchlist.view(db_session, NOW)).classify_on is False
    assert await classify.send_due(db_session, NOW, studio) == 0 and not studio.agent_calls
    await watchlist.set_classify(db_session, admin, True, NOW)
    shown = await watchlist.view(db_session, NOW)
    assert (shown.classify_on, shown.posts_waiting, shown.posts_stuck, shown.history[0].said) == (True, 1, 0, "switched on sorting new posts with the agent")
    slot.enabled = False
    assert await classify.send_due(db_session, NOW, studio) == 0  # The slot itself being off still stops it.
    slot.enabled = True
    assert await classify.send_due(db_session, NOW, studio) == 1
    await watchlist.set_classify(db_session, admin, False, NOW + timedelta(minutes=1))
    await _post(db_session, 2)
    assert await classify.send_due(db_session, NOW + timedelta(minutes=2), studio) == 0
    assert (await watchlist.view(db_session, NOW)).history[0].said == "switched off sorting new posts with the agent"


async def test_the_switch_is_for_admins_only(db_session, api):
    admin, rep = await make_user(db_session, role="admin"), await make_user(db_session, role="ae")
    assert (await api.put("/api/v2/linkedin-watch/classify", json={"on": True}, headers=bearer(token_for(rep, "ae")))).status_code == 403
    done = await api.put("/api/v2/linkedin-watch/classify", json={"on": True}, headers=bearer(token_for(admin, "admin")))
    assert done.status_code == 200 and done.json()["classify_on"] is True


async def test_posts_go_in_batches_of_15_and_what_the_agent_answers_is_stored(db_session):
    studio = FakeStudio()
    await _ready(db_session)
    stored = [await _post(db_session, n) for n in range(17)]
    assert await classify.send_due(db_session, NOW, studio) == 15 and await classify.send_due(db_session, NOW, studio) == 2
    first = studio.agent_calls[0]
    assert first["access"].callback_url.endswith("/studio/post-results") and first["metadata"]["job"] == CLASSIFY_SLOT
    sent = studio.started[0][1]
    assert len(sent["posts"]) == 15 and sent["competitors"] == ["Certinia", "GUIDEcx", "Kantata", "Rocketlane"] and sent["today"] == NOW.date().isoformat()
    assert sent["posts"][0]["engaged_by"][0] == {"name": "Srikrishnan Ganesan", "company": "Rocketlane", "kind": "competitor_comment", "comment_snippet": "Congrats!"}
    assert studio.agent_calls[0]["metadata"]["crm_batch_id"] != studio.agent_calls[1]["metadata"]["crm_batch_id"]
    assert all(post.classify_attempts == 1 and post.classify_batch_id for post in stored)
    answer = [
        {"post_id": str(stored[0].id), "category": "high_intent", "sub_type": "competitor_engagement", "seniority": "cxo", "route": "account_owner", "priority": 1, "company": {"name": "Teciem", "domain_guess": "teciem.com"},
         "why": "Rocketlane is pitching a new CCO.", "engage_angle": "Congratulate her.", "competitor_present": True, "competitor_customer": False},
        {"post_id": str(stored[1].id), "category": "made_up", "route": "ignore"},
        {"post_url": stored[2].post_url, "category": "market_intel", "route": "intel_digest", "priority": 9},
    ]
    body = {"status": "succeeded", "requestMetadata": {"metadata": studio.agent_calls[0]["metadata"]}, "agent_response": {"result": "```json\n" + json.dumps({"posts": answer}) + "\n```"}}
    assert await classify.take(db_session, body, NOW) == {"ok": True, "classified": 2}
    assert await classify.take(db_session, body, NOW) == {"ok": True, "duplicate": True}
    await db_session.refresh(stored[0])
    assert (stored[0].category, stored[0].route, stored[0].priority, stored[0].seniority, stored[0].competitor_present, stored[0].company_guess["domain_guess"]) == ("high_intent", "account_owner", 1, "cxo", True, "teciem.com")
    assert (stored[2].category, stored[2].priority, stored[2].classified_at) == ("market_intel", 5, NOW)
    # What it left out or got wrong is kept, unclassified and back in line, not dropped.
    assert [post.classified_at for post in stored[1:2] + stored[3:15]] == [None] * 13 and all(post.classify_batch_id is None for post in stored[:15])
    assert await classify.waiting(db_session) == (15, 0)
    assert await classify.send_due(db_session, NOW + timedelta(minutes=1), studio) == 13


async def test_an_agent_error_or_silence_keeps_the_posts_for_the_next_tick(db_session):
    studio = FakeStudio()
    await _ready(db_session)
    stored = [await _post(db_session, n) for n in range(3)]
    studio.fail_start = StudioError("Studio answered 500")
    assert await classify.send_due(db_session, NOW, studio) == 0
    assert all(post.classify_attempts == 0 and post.classify_batch_id is None for post in stored)
    assert (await db_session.scalar(select(ClassifyBatchRecord.error))) == "Studio answered 500"
    studio.fail_start = None
    assert await classify.send_due(db_session, NOW, studio) == 3
    sent_batch = studio.agent_calls[0]["metadata"]
    failed = {"status": "failed", "error": "agent error", "requestMetadata": {"metadata": sent_batch}}
    assert await classify.take(db_session, failed, NOW) == {"ok": True, "classified": 0}
    assert all(post.classified_at is None and post.classify_batch_id is None and post.classify_attempts == 1 for post in stored)
    # A call that never answers is given up on after 30 minutes and its posts go again.
    assert await classify.send_due(db_session, NOW, studio) == 3
    assert await classify.send_due(db_session, NOW + timedelta(minutes=31), studio) == 3
    assert {row.status for row in (await db_session.scalars(select(ClassifyBatchRecord))).all()} >= {"expired", "sent", "failed"}
    assert await classify.take(db_session, {"status": "succeeded", "requestMetadata": {"metadata": {"crm_batch_id": str(uuid.uuid4())}}}, NOW) == {"ok": False, "error": "No batch with that crm_batch_id."}


async def test_a_post_that_keeps_failing_stops_after_five_tries_and_is_still_kept(db_session):
    studio = FakeStudio()
    await _ready(db_session)
    stuck = await _post(db_session, 1)
    for tries in range(CLASSIFY_ATTEMPTS):
        assert await classify.send_due(db_session, NOW + timedelta(hours=tries), studio) == 1
        stuck.classify_batch_id = None
    assert await classify.send_due(db_session, NOW + timedelta(days=1), studio) == 0
    assert await classify.waiting(db_session) == (1, 1) and await db_session.get(PostRecord, stuck.id) is not None


async def test_the_agents_answer_arrives_at_the_crms_own_address_with_the_service_token(db_session):
    import hashlib

    import httpx

    from app.database import get_session
    from app.main import app
    from gtm.modules.sourcing.models import StudioConnectionRecord

    studio = FakeStudio()
    await _ready(db_session)
    row = await db_session.get(StudioConnectionRecord, 1)
    row.token_hash = hashlib.sha256(b"service-token").hexdigest()
    post = await _post(db_session, 1)
    await classify.send_due(db_session, NOW, studio)

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    body = {"status": "succeeded", "requestMetadata": {"metadata": studio.agent_calls[0]["metadata"]}, "agent_response": {"result": json.dumps([{"post_id": str(post.id), "category": "ignore", "route": "ignore"}])}}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/api/v1/studio/post-results", json=body)).status_code == 401
        assert (await client.post("/api/v1/studio/post-results", json=body, headers={"Authorization": "Bearer wrong"})).status_code == 401
        done = await client.post("/api/v1/studio/post-results", json=body, headers={"Authorization": "Bearer service-token"})
    app.dependency_overrides.pop(get_session, None)
    assert done.json() == {"ok": True, "classified": 1}
    await db_session.refresh(post)
    assert post.category == "ignore"
