"""The package call tells Studio where the approved page goes and what its call-to-action points at: cta (demo_request, the request-a-demo page) and expected_page_url (the Framer slot's live base + the
piece's slug; left out when either is missing). Studio is never called: runs are queued and built by hand."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_models import PublishSlotRecord
from gtm.modules.content_sequences import agent, package_page, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run


async def _package_call(api, db_session, monkeypatch, *, kind: str, title: str, base: str | None, slug: str | None = None):
    sid, _, owner, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, owner, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=owner, json={"theme": "A page"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=owner)).json()["agent_state"] == "queued"
    piece_id = (await db_session.scalars(select(Piece.id).order_by(Piece.created_at.desc()))).first()
    await db_session.execute(text("UPDATE content_pieces SET kind = :k, title = :t, body = 'Body.', publish_slug = :s WHERE id = :p"), {"k": kind, "t": title, "s": slug, "p": piece_id})
    db_session.add(PublishSlotRecord(key="framer-test", enabled=False, settings={"live_page_base": base} if base else {}))
    await db_session.commit()
    monkeypatch.setattr(package_page, "for_piece", lambda piece: SimpleNamespace(slot="framer-test"))
    slot = await db_session.get(StudioJobSlotRecord, agent.SLOTS["pipeline"])
    package = agent._queue(db_session, await db_session.get(ContentRunRecord, uuid.UUID(run["id"])), agent="pipeline", stage="package", now=datetime(2026, 11, 19), extra={"piece_id": str(piece_id)}, slot=slot)  # type: ignore[arg-type]
    return await agent.build(db_session, package, datetime(2026, 11, 19))


@pytest.mark.parametrize("kind", ["page", "comparison_page", "article"])
async def test_a_page_package_carries_the_demo_cta_and_the_expected_page_url(api, db_session, monkeypatch, kind):
    sent = await _package_call(api, db_session, monkeypatch, kind=kind, title="Loan origination", base="https://www.beacon.li/pillar/", slug="loan-origination")
    assert sent["cta"] == {"route": "demo_request", "destination_url": "https://www.beacon.li/request-a-demo"}
    assert sent["expected_page_url"] == "https://www.beacon.li/pillar/loan-origination"
    assert "llms_txt_section" not in sent  # the CRM stores none


async def test_the_expected_page_url_is_left_out_when_the_base_or_the_slug_is_missing(api, db_session, monkeypatch):
    sent = await _package_call(api, db_session, monkeypatch, kind="page", title="", base=None, slug=None)
    assert sent["cta"]["route"] == "demo_request" and "expected_page_url" not in sent


async def test_a_kind_that_is_not_a_website_page_gets_neither(api, db_session, monkeypatch):
    sent = await _package_call(api, db_session, monkeypatch, kind="newsletter", title="Issue 4", base="https://www.beacon.li/x", slug="issue-4")
    assert "cta" not in sent and "expected_page_url" not in sent


# --- the address is worked out when the package is made, from the channel's CURRENT Live address pattern (real Framer bindings, no monkeypatch) ---
CASES = [("Blog articles", "article", "marketing.framer_articles"), ("Pillar pages", "page", "marketing.framer_publish"), ("Comparison pages", "comparison_page", "marketing.framer_comparison")]


async def _piece(db_session, channel_name, kind, slot_key, *, pattern=None, slot_base=None, posted=None):
    from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord

    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    db_session.add(motion)
    await db_session.flush()
    sections = {"Destination and publishing": {"destination": "Framer", **({"live_pattern": pattern} if pattern else {})}}
    channel = ChannelRecord(motion_id=motion.id, name=channel_name, state="on_track", new_flow=True, setup={"sections": sections})
    db_session.add(channel)
    now = datetime(2026, 11, 22)
    piece = Piece(id=uuid.uuid4(), kind=kind, title="Why runs go late", status="approved", channel=channel_name, body="Body.", publish_slug="why-runs-go-late", posted_url=posted, created_at=now, updated_at=now)
    db_session.add(piece)
    slot = await db_session.get(PublishSlotRecord, slot_key)  # the slot exists BEFORE the pattern is saved
    if slot is None:
        slot = PublishSlotRecord(key=slot_key, enabled=False, settings={})
        db_session.add(slot)
    slot.settings = {"live_page_base": slot_base} if slot_base else {}
    await db_session.commit()
    return piece, channel


@pytest.mark.parametrize(("name", "kind", "slot_key"), CASES)
async def test_a_pattern_saved_after_the_slot_was_made_is_used_and_a_later_change_is_picked_up(db_session, name, kind, slot_key):
    piece, channel = await _piece(db_session, name, kind, slot_key, pattern="https://beacon.li/test-{slug}")
    assert await package_page.expected_page_url(db_session, piece) == "https://beacon.li/test-why-runs-go-late"
    channel.setup = {"sections": {"Destination and publishing": {"destination": "Framer", "live_pattern": "https://beacon.li/blog/{slug}"}}}
    await db_session.commit()
    assert await package_page.expected_page_url(db_session, piece) == "https://beacon.li/blog/why-runs-go-late"


@pytest.mark.parametrize(("name", "kind", "slot_key"), CASES)
async def test_the_pieces_post_address_is_the_fallback_and_a_slot_time_base_is_unchanged(db_session, name, kind, slot_key):
    piece, _ = await _piece(db_session, name, kind, slot_key, posted="https://beacon.li/blog/already-here")
    assert await package_page.expected_page_url(db_session, piece) == "https://beacon.li/blog/already-here"
    slot = await db_session.get(PublishSlotRecord, slot_key)
    slot.settings = {"live_page_base": "https://www.beacon.li/blog/"}
    await db_session.commit()
    assert await package_page.expected_page_url(db_session, piece) == "https://www.beacon.li/blog/why-runs-go-late"


@pytest.mark.parametrize(("name", "kind", "slot_key"), CASES)
async def test_with_no_pattern_no_base_and_no_post_address_the_package_is_refused_naming_the_pattern(db_session, name, kind, slot_key):
    from gtm.modules.content_sequences import v2_framer, v2_inputs
    from tests.gtm.test_gtm_v2_framer import OLD

    piece, _ = await _piece(db_session, name, kind, slot_key)
    assert await package_page.expected_page_url(db_session, piece) is None
    with pytest.raises(v2_inputs.Refused, match=r"expected_page_url.*Live address pattern"):
        v2_framer.build(v2_inputs.Source(channel="blog", channel_type="article", step="package", kind="article", old={**OLD, "expected_page_url": None}))


# --- a piece with no slug gets one from its title (Sanity 22 Nov: a Pillar piece with a pattern and no slug was refused) ---
@pytest.mark.parametrize(("title", "pattern", "want"), [
    ("Why runs go late", "", "why-runs-go-late"),
    ("[TEST] Share kit: Dec 2!", "https://beacon.li/blog/{slug}", "test-share-kit-dec-2"),
    ("[test]   Share kit", "https://beacon.li/test-{slug}", "share-kit"),  # the pattern already holds 'test-'
    ("Café résumé: naïve über", "", "cafe-resume-naive-uber"),
    ("  --Loans & Leases --  ", "", "loans-leases"),
    ("A" * 59 + " bcd", "", "a" * 59),  # cut at 60, the trailing hyphen trimmed
    ("Z" * 80, "", "z" * 60),
    ("[TEST]", "", ""), ("", "", ""), ("日本語", "", ""),
])
def test_the_slug_made_from_a_title(title, pattern, want):
    assert package_page.slug_from_title(title, pattern) == want
    assert len(package_page.slug_from_title(title, pattern)) <= 60


@pytest.mark.parametrize(("name", "kind", "slot_key"), CASES)
async def test_a_piece_with_a_title_and_no_slug_gets_the_address_and_the_same_slug_in_the_package_call(db_session, name, kind, slot_key):
    piece, _ = await _piece(db_session, name, kind, slot_key, pattern="https://beacon.li/blog/{slug}")
    piece.publish_slug, piece.title = None, "[TEST] Share kit: Dec 2!"
    await db_session.commit()
    assert await package_page.expected_page_url(db_session, piece) == "https://beacon.li/blog/test-share-kit-dec-2"
    assert await package_page.page_slug(db_session, piece) == "test-share-kit-dec-2"
    assert (await package_page.extras(db_session, piece))["expected_page_url"] == "https://beacon.li/blog/test-share-kit-dec-2"


async def test_an_existing_slug_wins_and_the_teams_test_item_is_never_used(db_session):
    piece, _ = await _piece(db_session, "Pillar pages", "page", "marketing.framer_publish", pattern="https://beacon.li/p/{slug}")
    piece.title = "Something else entirely"
    assert await package_page.expected_page_url(db_session, piece) == "https://beacon.li/p/why-runs-go-late"
    piece.publish_slug, piece.title = None, "Test do not publish"
    await db_session.commit()
    assert await package_page.expected_page_url(db_session, piece) is None


async def test_no_title_and_no_slug_is_refused_in_plain_words(db_session):
    from gtm.modules.content_sequences import v2_framer, v2_inputs
    from tests.gtm.test_gtm_v2_framer import OLD

    piece, _ = await _piece(db_session, "Pillar pages", "page", "marketing.framer_publish", pattern="https://beacon.li/p/{slug}")
    piece.publish_slug, piece.title = None, ""
    await db_session.commit()
    assert await package_page.expected_page_url(db_session, piece) is None
    with pytest.raises(v2_inputs.Refused, match=r"needs a title or a slug"):
        v2_framer.build(v2_inputs.Source(channel="blog", channel_type="article", step="package", kind="article", old={**OLD, "expected_page_url": None}))


async def test_the_piece_sent_to_studio_carries_the_slug(api, db_session, monkeypatch):
    sent = await _package_call(api, db_session, monkeypatch, kind="page", title="Loan origination: a guide", base="https://www.beacon.li/pillar/", slug=None)
    assert sent["expected_page_url"] == "https://www.beacon.li/pillar/loan-origination-a-guide" and sent["piece"]["slug"] == "loan-origination-a-guide"
