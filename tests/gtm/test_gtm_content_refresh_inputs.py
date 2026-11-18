"""A refresh run ("(refresh)" at the end of its theme) re-writes a page we already have, and Studio's Brief step ends the run when it isn't told which page. So the pipeline call carries the page it replaces (refresh_url, existing_asset, asset_id; top level and inside
`request`), taken from the run's notes and references or the idea's evidence, never made up. A comparison page with no address waits and says so; an article never waits. The competitor goes top level and inside `request` (where the Brief reads the rest of its request).
Studio is never called."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

from sqlalchemy import select, text

from gtm.modules.content_sequences import agent, refresh_inputs, research_inputs, runner
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_content_research_inputs import BASE, NOTES, PIECES, _on, _setup, _slots, _the_run

THEME = "PSA software vs implementation automation (refresh)"
PAGE = "https://www.beacon.li/comparison/psa-software"


async def _run(api, db_session, kind, theme=THEME, notes=None):
    sid, owner, mine, theirs, admin = await _setup(api, db_session)
    await db_session.execute(text("UPDATE content_sequences SET piece_kind = :k WHERE id = :id"), {"k": kind, "id": sid})
    await db_session.commit()
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": theme, **({"notes": notes} if notes else {})})
    return sid, mine, run


async def _asset(db_session, title, url):
    row = AssetRecord(id=uuid.uuid4(), asset_key=f"k-{uuid.uuid4()}", title=title, kind="page", url=url, status="posted")
    db_session.add(row)
    await db_session.commit()
    return row


def test_a_theme_ending_in_refresh_is_a_refresh_in_any_case_and_nothing_else_is():
    assert refresh_inputs.is_refresh(THEME) and refresh_inputs.is_refresh("A theme ( Refresh )  ") and not refresh_inputs.is_refresh("Refresh the page") and not refresh_inputs.is_refresh("(refresh) of a page") and not refresh_inputs.is_refresh(None)


def test_the_address_comes_from_the_runs_notes_then_references_then_the_ideas_evidence_and_is_never_made_up():
    run = SimpleNamespace(notes="Refresh this: https://www.beacon.li/comparison/psa-software.", references=None)
    assert refresh_inputs.address_in(run, None) == PAGE
    assert refresh_inputs.address_in(SimpleNamespace(notes=None, references="see https://example.com/old"), None) == "https://example.com/old"
    idea = SimpleNamespace(evidence=[{"source": "page", "ref": "x", "url": "https://example.com/idea-page", "excerpt": ""}], why_now=None, angle=None, audience=None, notes=None, target_phrase=None)
    assert refresh_inputs.address_in(SimpleNamespace(notes=None, references=None), idea) == "https://example.com/idea-page"
    assert refresh_inputs.address_in(SimpleNamespace(notes="no address here", references=None), None) is None


async def test_a_refresh_comparison_page_without_an_address_waits_and_makes_no_call(api, db_session):
    sid, mine, run = await _run(api, db_session, "comparison_page")
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "PSA software", "research_notes": NOTES})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "waiting" and "address of the page to refresh" in after["agent_message"]
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # no Studio call


async def test_a_refresh_comparison_page_with_an_address_in_its_notes_is_queued_and_carries_the_page_and_the_competitor_in_both_places(api, db_session):
    sid, mine, run = await _run(api, db_session, "comparison_page", notes=f"The page to refresh is {PAGE}")
    asset = await _asset(db_session, "PSA software vs implementation automation", PAGE)
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "PSA software", "research_notes": NOTES})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert got["competitor"] == "PSA software" and got["request"]["competitor"] == "PSA software"  # a category value is kept as typed
    for part in (got, got["request"]):
        assert part["refresh_url"] == PAGE and part["asset_id"] == str(asset.id)
        assert part["existing_asset"] == {"asset_id": str(asset.id), "url": PAGE, "title": "PSA software vs implementation automation"}
    assert "brief" not in got  # no new top level brief key on the draft call
    assert got["registry_overlap"] == [{"asset_id": str(asset.id), "title": "PSA software vs implementation automation", "url": PAGE, "cluster_id": None}]  # where the Brief looks for the page a run replaces
    for part in (got, got["request"]):  # the Brief reads only request.* and a few top level keys: the rival and the page are also said in words
        assert "Name the competitor PSA software." in part["notes"] and f"Refresh existing page {PAGE}, asset {asset.id}." in part["notes"]
    assert got["request"]["goal"] == "Comparison page: Beacon vs PSA software."
    logged = studio.request  # the run log says what was sent by key name only
    assert logged["request_keys"] == sorted(got["request"]) and logged["payload_keys"] == sorted(got) and "competitor" in logged["request_keys"] and "refresh_url" in logged["request_keys"]
    assert "PSA software" not in str({k: v for k, v in logged.items() if k in ("payload_keys", "request_keys")})  # never a value


async def test_an_address_that_is_not_one_of_our_assets_still_goes_with_no_asset_id(api, db_session):
    sid, mine, run = await _run(api, db_session, "comparison_page", notes="Refresh https://example.com/their-old-page")
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "Rival Co", "research_notes": NOTES})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    got = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    assert got["refresh_url"] == "https://example.com/their-old-page" and got["existing_asset"] == {"asset_id": None, "url": "https://example.com/their-old-page", "title": None} and "asset_id" not in got
    assert got["registry_overlap"] == [{"asset_id": None, "url": "https://example.com/their-old-page", "title": "", "cluster_id": None}] and "Refresh existing page https://example.com/their-old-page." in got["request"]["notes"]


async def test_a_theme_exactly_matching_one_live_assets_title_finds_that_page_without_an_address(api, db_session):
    sid, mine, run = await _run(api, db_session, "comparison_page")
    asset = await _asset(db_session, "psa software vs implementation automation", PAGE)  # case and spacing do not matter; nothing else does either
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "PSA software", "research_notes": NOTES})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    got = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    assert got["refresh_url"] == PAGE and got["asset_id"] == str(asset.id)
    await _asset(db_session, "PSA software vs implementation automation", "https://www.beacon.li/other")  # two pages with the words: not one answer, so none is guessed
    assert await refresh_inputs.asset_for(db_session, None, THEME) is None


async def test_a_refresh_article_never_waits_and_sends_the_page_when_it_has_one(api, db_session):
    sid, mine, run = await _run(api, db_session, "article", "Why implementations slip (refresh)")
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"  # no address: it drafts as before
    got = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    assert "refresh_url" not in got and "refresh_url" not in got["request"]


async def test_a_theme_without_refresh_and_a_page_run_are_unchanged(api, db_session):
    sid, mine, run = await _run(api, db_session, "comparison_page", "PSA software vs implementation automation", notes=f"mentions {PAGE}")
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "PSA software", "research_notes": NOTES})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    got = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    assert "refresh_url" not in got and "existing_asset" not in got["request"] and got["competitor"] == "PSA software"
    assert await refresh_inputs.for_run(db_session, SimpleNamespace(theme="Pillar 1 (refresh)", notes=PAGE, references=None), None, "page") == {}  # a page (Pillar) is never a refresh run here
    assert await research_inputs.gap_message(db_session, SimpleNamespace(theme="Pillar 1 (refresh)", notes=None, references=None, id=uuid.uuid4()), None, "page") is None
