"""Internal links for the draft: the pipeline's input carries 5 to 10 live pages of ours as internal_links ({title, url}), read only. Studio is never called; nothing is sent or posted."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from gtm.modules.content_sequences import internal_links, pipeline
from gtm.modules.marketing_assets.models import AssetRecord

NOW = datetime.now(timezone.utc)  # relative to the real clock, never a fixed date


def _asset(title, url, *, kind="page", channel=None, program=None, days_ago=1):
    return AssetRecord(id=uuid.uuid4(), asset_key=f"k-{uuid.uuid4().hex[:10]}", title=title, kind=kind, channel=channel, program=program, url=url, posted_at=NOW - timedelta(days=days_ago))


async def _payload(db_session, **kw):
    return await pipeline.payload(db_session, None, asset_type="page", channel=kw.get("channel"), program=kw.get("program"), theme="A theme")


async def test_the_input_has_internal_links_top_level_and_in_the_request_and_nothing_else_changes(db_session):
    one = _asset("Pillar one", "https://beacon.li/pillar-one", channel="Pillar pages (5)")
    db_session.add(one)
    await db_session.flush()
    before = await _payload(db_session)
    assert before["internal_links"] == before["request"]["internal_links"] == before["site_map"] == [{"title": "Pillar one", "url": "https://beacon.li/pillar-one", "asset_id": str(one.id)}]  # site_map is the same list, with each asset's id
    rest = {k: v for k, v in before.items() if k not in ("internal_links", "site_map")}
    assert {"request", "approved_facts", "source_library", "client_permissions", "author_voice", "format", "channel"} <= rest.keys()


async def test_none_when_there_is_no_live_page(db_session):
    db_session.add_all([_asset("No address", None), _asset("A pdf", "https://beacon.li/a.pdf", kind="pdf"), _asset("Not an address", "not a url")])
    await db_session.flush()
    assert (await _payload(db_session))["internal_links"] == []


async def test_the_same_channel_or_program_comes_first_then_the_newest(db_session):
    db_session.add_all([
        _asset("Old other", "https://beacon.li/old-other", days_ago=30),
        _asset("New other", "https://beacon.li/new-other", kind="article", days_ago=1),
        _asset("Old same channel", "https://beacon.li/old-same", channel="Pillar Pages", days_ago=60),
        _asset("Same program", "https://beacon.li/same-program", program="A Be found", days_ago=40),
    ])
    await db_session.flush()
    got = await _payload(db_session, channel="Pillar pages (5)", program="A Be found")
    assert [l["title"] for l in got["internal_links"]] == ["Same program", "Old same channel", "New other", "Old other"]  # near ones first (newest of them first), then the newest of the rest


async def test_capped_at_ten_and_one_link_per_tidied_address(db_session):
    db_session.add_all([_asset(f"Page {n}", f"https://beacon.li/p-{n}", days_ago=n + 1) for n in range(14)])
    db_session.add(_asset("Dup", "https://www.beacon.li/p-0/?x=1", days_ago=0))
    await db_session.flush()
    links = (await _payload(db_session))["internal_links"]
    assert len(links) == internal_links.CAP == 10
    assert len({l["url"].split("//")[1].replace("www.", "").split("?")[0].rstrip("/") for l in links}) == 10


async def test_a_page_that_names_an_anonymised_customer_is_left_out(db_session):
    db_session.add_all([_asset("How Keka HR switched", "https://beacon.li/keka-hr-story"), _asset("Plain page", "https://beacon.li/plain")])
    await db_session.flush()
    got = await internal_links.for_brief(db_session, channel=None, program=None, hidden={"keka hr": "a customer"})
    assert [l["title"] for l in got] == ["Plain page"]
    assert "keka" not in json.dumps(got).lower()


async def test_the_pieces_own_asset_is_not_its_own_link(db_session):
    mine = _asset("This page", "https://beacon.li/this")
    db_session.add_all([mine, _asset("Other", "https://beacon.li/other")])
    await db_session.flush()
    got = await internal_links.for_brief(db_session, channel=None, program=None, own_asset_id=mine.id)
    assert [l["title"] for l in got] == ["Other"]
