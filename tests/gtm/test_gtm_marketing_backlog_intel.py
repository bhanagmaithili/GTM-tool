"""Marketing backlog (X-8 P4): the Studio idea slot (OFF by default), the request it gets, and the answer that creates Suggested items; idempotent, deduped on fingerprint, never Accepted, no real customer name for an anonymised fact."""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.marketing_backlog import inputs, intel
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.sourcing import results
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_marketing_backlog import MARKETING, URL, agent_item, make_channel, marketer
from tests.gtm.test_gtm_content_pipeline_callback import v1_api  # noqa: F401  (the fixture that calls the /api/v1 Studio endpoint)

NOW = utc_now_naive()


async def _slot(session, ready=True):
    slot = await session.get(StudioJobSlotRecord, intel.SLOT) or StudioJobSlotRecord(key=intel.SLOT, kind="agent", schedule="")
    slot.enabled, slot.studio_id = ready, "agent-id" if ready else None
    session.add(slot)
    await session.flush()


def _answer(run, channel, key="k-1", suggestions=None):
    return {"crm_run_id": str(run.id), "idempotency_key": key, "stage": "suggest", "channel_id": str(channel.id),
            "suggestions": suggestions if suggestions is not None else [{"title": "Pillar page: what is implementation automation?", "why_now": "Searches are rising", "evidence": [{"source": "Search Console", "ref": "https://x.example", "excerpt": "12 clicks"}],
            "target_phrase": "implementation automation", "audience": "VP of PS", "angle": "Why services teams burn out", "fact_ids": [], "suggested_format": "page", "priority": 2, "fingerprint": "fp-1"}]}  # fmt: skip


async def test_the_slot_is_off_by_default_so_the_weekly_pass_and_suggest_more_do_nothing(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await db_session.commit()
    assert await intel.weekly(db_session, NOW) == 0 and (await db_session.scalars(select(StudioRunRecord))).all() == []  # no slot row at all
    await _slot(db_session, ready=False)
    assert await intel.weekly(db_session, NOW) == 0
    assert (await api.get(f"{URL}/suggest-status", headers=mine)).json() == {"ready": False, "message": intel.OFF_MESSAGE}
    asked = await api.post(f"{URL}/channels/{channel.id}/suggest", headers=mine)
    assert asked.status_code == 409 and "aren't switched on" in asked.text
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # nothing queued, no Studio spend


async def test_suggest_more_queues_one_run_for_the_owner_only_and_the_weekly_pass_skips_a_channel_just_asked(api, db_session):
    owner, mine = await marketer(db_session)
    _, theirs = await marketer(db_session)
    channel, other = await make_channel(db_session, owner=owner), await make_channel(db_session, owner=owner, name="Blog articles")
    await _slot(db_session)
    await db_session.commit()
    assert (await api.get(f"{URL}/suggest-status", headers=mine)).json()["ready"] is True
    assert (await api.post(f"{URL}/channels/{channel.id}/suggest", headers=theirs)).status_code == 403  # only the channel's owner, a head or an admin
    assert (await api.post(f"{URL}/channels/{channel.id}/suggest", headers=mine)).status_code == 202
    again = await api.post(f"{URL}/channels/{channel.id}/suggest", headers=mine)
    assert again.status_code == 409 and "already working" in again.text
    runs = (await db_session.scalars(select(StudioRunRecord))).all()
    assert [(r.job_slot, r.status, r.request["channel_id"], r.request["stage"]) for r in runs] == [(intel.SLOT, "queued", str(channel.id), "suggest")]
    assert await intel.weekly(db_session, NOW) == 1  # only the other channel: this one is already being asked
    assert {r.request["channel_id"] for r in (await db_session.scalars(select(StudioRunRecord))).all()} == {str(channel.id), str(other.id)}


async def test_the_request_has_the_contract_keys_empty_inputs_as_lists_and_never_an_anonymised_customers_name(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await agent_item(db_session, channel, title="Already accepted", status="accepted")
    rejected = await agent_item(db_session, channel, title="Not this", status="rejected", reject_reason="Off brand")
    account = await make_account(db_session, name="Keka HR Technologies")
    now = utc_now_naive()
    db_session.add_all([
        ClientFactRecord(id=uuid.uuid4(), account_id=account, named=False, kind="number", claim="Keka HR Technologies cut setup to 4 weeks", value="4 weeks", status="approved", created_at=now, updated_at=now),
        ClientFactRecord(id=uuid.uuid4(), customer_name="Encore Co", named=True, kind="number", claim="Saved 200 hours", status="approved", created_at=now, updated_at=now),
        ClientFactRecord(id=uuid.uuid4(), customer_name="Draft Co", named=True, kind="number", claim="Not approved", status="draft", created_at=now, updated_at=now),
    ])  # fmt: skip
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    payload = await intel.build(db_session, run, NOW)
    assert {"crm_run_id", "channel", "format", "motion", "count", "approved_facts", "published_titles", "existing_suggestions"} <= set(payload)  # Studio's contract keys
    assert (payload["channel"], payload["format"], payload["count"], payload["stage"]) == ("Pillar pages (5)", "page", 4, "suggest") and "theme" not in payload  # no body: 4 ideas, no theme
    assert payload["existing_suggestions"] == ["Already accepted", "Not this"] and rejected.reject_reason == "Off brand"  # open ideas and the recently rejected ones, as plain titles
    given = payload["approved_facts"]
    assert {f["client"] for f in given} == {"a customer", "Encore Co"} and all(set(f) == {"id", "client", "statement", "anonymised"} for f in given)
    assert {f["anonymised"] for f in given if f["client"] == "a customer"} == {True} and {f["anonymised"] for f in given if f["client"] == "Encore Co"} == {False}
    assert "keka" not in json.dumps(payload).lower() and not any("Not approved" in f["statement"] for f in given)  # an anonymised customer is never named; a draft fact is never sent


async def test_the_idea_request_carries_the_live_pages_of_ours(db_session):
    from gtm.modules.marketing_assets.models import AssetRecord

    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    asset_id = uuid.uuid4()
    db_session.add(AssetRecord(id=asset_id, asset_key=f"k-{asset_id.hex[:10]}", kind="page", title="Encore case study", url="https://beacon.li/encore", created_at=NOW))
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    built = await intel.build(db_session, run, NOW)
    assert built["internal_links"] == built["site_map"] == [{"title": "Encore case study", "url": "https://beacon.li/encore", "asset_id": str(asset_id)}]


def test_a_call_mention_never_carries_a_quote_and_says_whether_the_call_was_sales_or_partner():
    from datetime import date

    sales = inputs.mention(day=date(2026, 11, 10), account="Encore Co", kind="sales", topic="onboarding time", competitor="Rival", question="How long does setup take?")
    assert sales["quote_excerpt"] == "" and sales["kind"] == "sales" and set(sales) == {"date", "account", "kind", "topic", "competitor", "question", "quote_excerpt"}
    assert inputs.mention(day=date(2026, 11, 10), account=None, kind="partner", topic=None, competitor=None, question=None)["kind"] == "partner"


async def test_the_answer_makes_suggested_items_once_and_skips_what_the_channel_already_has(api, db_session, v1_api):  # noqa: F811
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    rejected = await agent_item(db_session, channel, title="Previously rejected idea", status="rejected", reject_reason="Off brand")
    real_fact = uuid.uuid4()
    db_session.add(ClientFactRecord(id=real_fact, customer_name="Encore Co", kind="number", claim="Saved 200 hours", status="approved", created_at=NOW, updated_at=NOW))
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    assert (await v1_api.post("/api/v1/studio/results", json={"crm_run_id": str(run.id)})).status_code == 401  # the endpoint needs Studio's token
    first = _answer(run, channel, suggestions=[
        {"title": "Pillar page: what is implementation automation?", "why_now": "Searches are rising", "evidence": [{"source": "Search Console", "ref": "https://x.example", "excerpt": "12 clicks"}], "target_phrase": "implementation automation", "audience": "VP of PS",
         "fact_ids": [str(real_fact), str(uuid.uuid4()), "not-a-uuid"], "suggested_format": "page", "priority": 9, "fingerprint": "fp-1"},
        {"title": "Previously rejected idea", "fingerprint": "fp-2"}, {"title": "x"}, {"title": "A second fresh idea", "evidence": [{"url": "https://y.example/thread", "type": "forum_thread", "note": "asked twice"}]}, {"title": "pillar page - what is implementation automation", "fingerprint": "fp-3"},
    ])  # fmt: skip
    assert (await results.receive(db_session, first, NOW)) == {"ok": True}
    items = (await db_session.scalars(select(Item).where(Item.source == "agent", Item.status == "suggested").order_by(Item.title))).all()
    assert [i.title for i in items] == ["A second fresh idea", "Pillar page: what is implementation automation?"]
    made = next(i for i in items if i.fingerprint == "fp-1")
    assert (made.status, made.priority, made.fact_ids, made.idempotency_key, made.studio_run_id) == ("suggested", 5, [str(real_fact)], run.request["idempotency_key"], run.id) and made.accepted_at is None  # never Accepted; priority clamped; unknown facts dropped
    run = await db_session.get(StudioRunRecord, run.id)
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.counts["created"] == 2 and run.counts["dropped_fact_ids"] == 2 and "left out as already covered or empty" in run.counts["note"]
    assert {s["reason"].split(" (")[0] for s in run.skipped} >= {"already in the backlog as \"Previously rejected idea\"", "no title"}
    assert (await results.receive(db_session, first, NOW)).get("duplicate") is True  # the same answer twice changes nothing
    assert len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 3  # the two made plus the rejected one
    assert rejected.status == "rejected"


async def test_a_second_answer_with_a_repeated_fingerprint_is_skipped_and_a_failed_run_makes_nothing(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    one = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, _answer(one, channel), NOW)
    two = await intel.queue_for(db_session, channel, owner, NOW)  # the first run ended, so a new one may start
    await db_session.commit()
    await results.receive(db_session, _answer(two, channel, key="k-2", suggestions=[{"title": "Totally different wording", "fingerprint": "fp-1"}]), NOW)
    assert len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 1  # same fingerprint: skipped, whatever the title
    three = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, {"crm_run_id": str(three.id), "status": "failed", "error": "agent crashed"}, NOW)
    failed = await db_session.get(StudioRunRecord, three.id)
    await db_session.refresh(failed)
    assert failed.status == "failed" and len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 1


async def test_the_idea_slot_endpoints_are_for_marketing_only(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    await db_session.commit()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), "X-Workspace": "partner"}):
            calls = [await api.get(f"{URL}/suggest-status", headers=headers), await api.post(f"{URL}/channels/{channel.id}/suggest", headers=headers)]
            assert [c.status_code for c in calls] == [403, 403], (role, [c.status_code for c in calls])
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_an_answer_in_the_contracts_top_level_shape_and_the_older_output_or_result_shapes_are_all_taken_in(api, db_session):
    owner, _ = await marketer(db_session)
    await _slot(db_session)
    one = {"title": "Pillar page: what is implementation automation?", "fingerprint": "fp-top", "evidence": [{"url": "https://x.example/a", "type": "article", "note": "n"}]}
    for shape, key in (("top", "k-top"), ("output", "k-out"), ("result", "k-res")):
        channel = await make_channel(db_session, owner=owner)
        run = await intel.queue_for(db_session, channel, owner, NOW)
        await db_session.commit()
        answer = _answer(run, channel, key=key, suggestions=[{**one, "fingerprint": f"fp-{shape}", "title": f"{one['title']} ({shape})"}])
        body = answer if shape == "top" else {"crm_run_id": answer["crm_run_id"], "stage": "suggest", shape: {k: v for k, v in answer.items() if k != "crm_run_id"}}
        assert (await results.receive(db_session, body, NOW)) == {"ok": True}
        run = await db_session.get(StudioRunRecord, run.id)
        await db_session.refresh(run)
        made = (await db_session.scalars(select(Item).where(Item.channel_id == channel.id, Item.source == "agent"))).all()
        assert run.status == "succeeded" and [i.title for i in made] == [f"{one['title']} ({shape})"] and made[0].status == "suggested", shape


async def test_call_mentions_come_from_the_pipeline_reader_when_it_exists_with_no_quote_and_are_empty_when_it_does_not(db_session, monkeypatch):
    from datetime import date

    monkeypatch.setattr(inputs, "_find_mentions_for_window", lambda: None)
    assert await inputs.call_mentions(db_session) == []  # no reader yet: an empty list, nothing invented

    async def reader(session, days):
        assert days == inputs.MENTION_DAYS
        return [{"date": date(2026, 11, 10), "account": "Encore Co", "kind": "partner", "topic": "pricing", "competitor": "Rival", "question": "How is it priced?", "quote": "we said something private", "quote_excerpt": "private"},
                {"day": "2026-11-11", "topic": "security"}, {"topic": "no date: skipped"}, "not a row"]

    monkeypatch.setattr(inputs, "_find_mentions_for_window", lambda: reader)
    got = await inputs.call_mentions(db_session)
    assert [m["kind"] for m in got] == ["partner", "sales"] and got[0]["account"] == "Encore Co" and got[0]["competitor"] == "Rival" and got[1]["topic"] == "security"
    assert all(m["quote_excerpt"] == "" and "quote" not in m for m in got)  # prospects' words stay in the CRM

    async def broken(session, days):
        raise RuntimeError("reader down")

    monkeypatch.setattr(inputs, "_find_mentions_for_window", lambda: broken)
    assert await inputs.call_mentions(db_session) == []  # a failing reader never fails the request


async def test_call_mentions_import_by_the_pipeline_modules_name_and_the_claims_competitors_are_registered_with_it_when_it_exists(db_session, monkeypatch):
    import sys
    import types
    from datetime import date

    assert inputs._MENTION_MODULES == ("gtm.modules.call_mentions",)  # the module the Pipeline session built
    registered: list = []
    module = types.ModuleType("gtm.modules.call_mentions")

    async def mentions_for_window(session, days):
        return [{"date": date(2026, 11, 12), "account": "Encore Co", "account_id": "11111111-1111-1111-1111-111111111111", "kind": "sales", "topic": "pricing", "competitor": "Rival", "question": "Cost?", "quote_excerpt": "x"}]

    module.mentions_for_window = mentions_for_window
    comp = types.ModuleType("gtm.modules.call_mentions.competitors")
    comp.register = registered.append
    module.competitors = comp
    monkeypatch.setitem(sys.modules, "gtm.modules.call_mentions", module)
    monkeypatch.setitem(sys.modules, "gtm.modules.call_mentions.competitors", comp)
    got = await inputs.call_mentions(db_session)
    assert got == [{"date": "2026-11-12", "account": "Encore Co", "kind": "sales", "topic": "pricing", "competitor": "Rival", "question": "Cost?", "quote_excerpt": ""}]  # no account id, no quote
    inputs._register_competitors()
    assert registered == [inputs.claim_competitors]
    monkeypatch.delitem(sys.modules, "gtm.modules.call_mentions")
    monkeypatch.delitem(sys.modules, "gtm.modules.call_mentions.competitors")
    assert await inputs.call_mentions(db_session) == []  # absent: an empty list
