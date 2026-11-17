"""Pillar P2: 'Suggest for my theme' and the suggestion call in Studio's marketing.intel_suggest shape: theme and count in, Studio's answer (a JSON string, partial allowed) out; nothing is ever Accepted."""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.marketing_backlog import inputs, intel
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.sourcing import results
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_marketing_backlog import MARKETING, URL, make_channel, marketer
from tests.gtm.test_gtm_marketing_backlog_intel import _slot

NOW = utc_now_naive()


def _studio(run, suggestions, status="succeeded", **extra):
    """Studio's answer: the answer keys at the top level and ``output`` as a JSON STRING."""
    return {"workflow": intel.SLOT, "crm_run_id": str(run.id), "status": status, "error": None, "output": json.dumps({"channel": "Pillar pages", "theme": "t", "suggestions": suggestions, "notes": "Looked at 6 pages.", "issues": ["one thread was behind a login"]}), **extra}


def _idea(title, *, url="https://competitor.example/page", **more):
    return {"title": title, "angle": "An angle", "target_query": "implementation automation", "secondary_queries": ["services margin", "go-live time"], "why_now": "Searches are rising",
            "evidence": [{"url": url, "type": "competitor_page", "note": "ranks 2nd"}], "fact_ids": [], "format": "page", "confidence": "high", **more}  # fmt: skip


async def test_a_theme_ask_queues_a_run_whose_request_carries_theme_and_count_and_no_body_is_four_ideas(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    await db_session.commit()
    assert (await api.post(f"{URL}/channels/{channel.id}/suggest", headers=mine, json={"theme": "Why PS margins shrink", "count": 3})).status_code == 202
    run = (await db_session.scalars(select(StudioRunRecord))).one()
    payload = await intel.build(db_session, run, NOW)
    assert (payload["theme"], payload["count"], payload["channel"], payload["format"]) == ("Why PS margins shrink", 3, "Pillar pages (5)", "page") and payload["crm_run_id"] == str(run.id)
    run.status = "succeeded"
    await db_session.commit()
    assert (await api.post(f"{URL}/channels/{channel.id}/suggest", headers=mine)).status_code == 202  # no body at all: today's call
    plain = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.status == "queued"))).one()
    built = await intel.build(db_session, plain, NOW)
    assert built["count"] == 4 and "theme" not in built


async def test_theme_and_count_are_checked(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    await db_session.commit()
    for bad in ({"count": 2}, {"count": 6}, {"theme": "x" * 301}):
        assert (await api.post(f"{URL}/channels/{channel.id}/suggest", headers=mine, json=bad)).status_code == 422, bad
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_studios_answer_makes_suggested_items_with_the_evidence_mapped_and_nothing_accepted(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    real = uuid.uuid4()
    db_session.add(ClientFactRecord(id=real, customer_name="Encore Co", named=True, kind="number", claim="Saved 200 hours", status="approved", created_at=NOW, updated_at=NOW))
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW, theme="Why PS margins shrink", count=4)
    await db_session.commit()
    body = _studio(run, [_idea("Pillar page: PS margin leak", fact_ids=[str(real), str(uuid.uuid4())], confidence="low"), _idea("No link idea", url=""), _idea("Not a web link", url="ftp://x.example/a")])
    assert await results.receive(db_session, body, NOW) == {"ok": True}
    made = (await db_session.scalars(select(Item).where(Item.source == "agent"))).all()
    assert [i.title for i in made] == ["Pillar page: PS margin leak"] and made[0].status == "suggested" and made[0].accepted_at is None  # the two without an http(s) evidence link are left out
    item = made[0]
    assert (item.target_phrase, item.suggested_format, item.priority, item.fact_ids) == ("implementation automation", "page", 4, [str(real)])  # confidence low -> priority 4; the unknown fact id is dropped
    assert item.evidence[0] == {"source": "competitor_page", "ref": "https://competitor.example/page", "excerpt": "ranks 2nd"} and item.evidence[1] == {"source": "secondary_queries", "excerpt": "services margin; go-live time"}
    run = await db_session.get(StudioRunRecord, run.id)
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.counts["created"] == 1 and {s["reason"] for s in run.skipped} == {"no evidence link"} and run.counts["agent_issues"] == ["one thread was behind a login"] and run.counts["agent_notes"] == "Looked at 6 pages."
    assert (await results.receive(db_session, body, NOW)).get("duplicate") is True


async def test_a_partial_answer_takes_in_its_valid_suggestions_and_says_so_and_a_failed_one_makes_nothing(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    one = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, _studio(one, [_idea("Half an answer idea")], status="partial"), NOW)
    run = await db_session.get(StudioRunRecord, one.id)
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.counts["note"].startswith("partial answer: 1 suggested") and len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 1
    two = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, {"workflow": intel.SLOT, "crm_run_id": str(two.id), "status": "failed", "error": "Exa was down", "output": ""}, NOW)
    failed = await db_session.get(StudioRunRecord, two.id)
    await db_session.refresh(failed)
    assert failed.status == "failed" and len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 1


async def test_a_repeat_of_an_open_or_rejected_idea_is_still_skipped(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    one = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, _studio(one, [_idea("Same idea again"), _idea("same idea  AGAIN!")]), NOW)
    assert len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 1  # the fingerprint/title guard still applies inside one answer


async def test_an_anonymised_customers_name_never_reaches_studio_not_even_in_a_typed_theme_or_a_title(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    account = await make_account(db_session, name="Keka HR Technologies")
    db_session.add(ClientFactRecord(id=uuid.uuid4(), account_id=account, named=False, kind="number", claim="Keka HR Technologies cut setup to 4 weeks", status="approved", created_at=NOW, updated_at=NOW))
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW, theme="How Keka HR Technologies cut setup time", count=5)
    await db_session.commit()
    payload = await intel.build(db_session, run, NOW)
    assert "keka" not in json.dumps(payload).lower() and payload["theme"] == "How a customer cut setup time" and payload["approved_facts"][0]["anonymised"] is True


async def test_search_gaps_published_titles_and_competitors_are_sent_only_when_there_are_some(db_session):
    assert inputs.search_gaps([{"title": "Low", "impressions": 10, "position": 12, "url": "/a"}, {"title": "Top page", "impressions": 900, "position": 2, "url": "/b"}, {"title": "Gap", "impressions": 400, "position": 9.24, "url": "/c"}]) == [{"query": "Gap", "impressions": 400, "position": 9.2, "url": "/c"}]
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    payload = await intel.build(db_session, run, NOW)
    assert not {"search_gaps", "competitors", "theme"} & set(payload) and payload["published_titles"] == [] and payload["existing_suggestions"] == []


def test_the_channel_name_says_the_format():
    assert [intel.format_of(n) for n in ("Pillar pages (5)", "Comparison pages", "Blog articles", "LinkedIn posts", "Newsletter")] == ["page", "comparison", "article", "post", "other"]


async def test_the_theme_ask_is_for_marketing_only(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    await db_session.commit()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), "X-Workspace": "partner"}):
            call = await api.post(f"{URL}/channels/{channel.id}/suggest", headers=headers, json={"theme": "x", "count": 3})
            assert call.status_code == 403, (role, call.status_code)
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
