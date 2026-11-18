"""The Framer channels (one slot each): Pillar pages, Comparison pages, Blog articles. A piece goes to the slot of ITS channel only (a Case study never reaches the Articles collection), each channel writes
only its own fields, nothing the collection holds beyond them is touched, and the slots are switched on one at a time. Against a fake Framer: real Framer is never called.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.modules.content import publish
from gtm.modules.content.tool_publish_framer import ADAPTERS as FRAMER_ADAPTERS
from gtm.modules.content.tool_publish_framer_channels import ARTICLES, CHANNELS, COMPARISON, FRAMER_SLOTS, PILLAR
from gtm.modules.content.tool_publish_registry import ADAPTERS, for_piece
from tests.gtm.test_gtm_tool_publish_framer import FAKE, _framer, _marketer, _refresh, _row  # noqa: F401  (the fake Framer and its autouse fixture)

ARTICLE_FIELDS = ["Title", "Slug", "Date", "Content", "Meta Title", "Meta Description", *[f"FAQ {p} {n}" for n in range(1, 6) for p in ("Question", "Answer")], "CRM ID", "Articles", "Categories", "Image", "Name", "Content 2", "Link"]
ARTICLE_BODY = "# Intro\n\nThe article text.\n\n## FAQ\n\n### Why?\n\nBecause.\n\n### How?\n\nLike **this**.\n\n## After\n\nThe end.\n"
SETTINGS = {
    PILLAR.slot: {"collection": "Pillar pages", "live_page_base": "https://www.beacon.li/pillar/"},
    COMPARISON.slot: {"collection": "Comparison pages", "live_page_base": "https://www.beacon.li/compare/"},
    ARTICLES.slot: {"collection": "Articles", "live_page_base": "https://www.beacon.li/blog/"},
}


async def _on(api, db_session, slot):
    _, head = await _marketer(db_session, "admin")
    answer = await api.put(f"/api/v2/content-pieces/publish-slots/{slot}", headers=head, json={"enabled": True, "settings": SETTINGS[slot]})
    assert answer.status_code == 200, answer.text


def _collections():
    page = ["Title", "Slug", "Body", "Meta title", "Meta description", "FAQ", "CRM ID", "Author", "Published date"]
    FAKE.collection_list = [
        {"id": "col-p", "name": "Pillar pages", "fields": page},
        {"id": "col-c", "name": "Comparison pages", "fields": [*page, "Competitor"]},
        {"id": "col-a", "name": "Articles", "fields": ARTICLE_FIELDS},
    ]


async def _approved(api, db_session, kind, channel, title="A piece", body="Some text.", competitor=None, slug=None):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": title, "kind": kind, "channel": channel, "body": body, "approver_id": str(approver)})).json()["id"]
    await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'Meta T', publish_meta_description = 'Meta D', publish_slug = :s WHERE id = :id"), {"id": pid, "s": slug})
    await db_session.commit()
    if competitor:
        assert (await api.patch(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine, json={"details": {"competitor": competitor}})).status_code == 200
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine


def test_one_slot_per_channel_from_one_factory_and_the_standard_reads_the_exported_list():
    assert FRAMER_SLOTS == ("marketing.framer_publish", "marketing.framer_comparison", "marketing.framer_articles", "marketing.framer_account_pages") == tuple(a.slot for a in FRAMER_ADAPTERS)
    assert all(slot in ADAPTERS for slot in FRAMER_SLOTS) and len({c.slot for c in CHANNELS}) == 4
    assert all(a.no_hand_posting and [x.name for x in a.actions] == ["update_draft"] for a in FRAMER_ADAPTERS)  # the one button rewrites the draft item: none can make a page live, none lets it be posted by hand


class _Piece:
    def __init__(self, kind, channel):
        self.kind, self.channel = kind, channel


@pytest.mark.parametrize(
    ("kind", "channel", "slot"),
    [
        ("page", "Pillar pages (5)", PILLAR.slot), ("page", "pillar pages", PILLAR.slot), ("comparison_page", "Comparison pages (5 new)", COMPARISON.slot), ("article", "Blog articles (3)", ARTICLES.slot),
        ("article", "Case studies", None), ("article", "AI answers (AEO)", None), ("article", None, None), ("page", "Comparison pages", None), ("page", None, None), ("page", "Blog articles", None),
    ],
)
def test_a_piece_goes_to_the_slot_of_its_own_channel_and_no_other(kind, channel, slot):
    found = for_piece(_Piece(kind, channel))
    assert (found.slot if found else None) == slot


async def test_slots_are_switched_on_one_channel_at_a_time(api, db_session):
    _collections()
    await _on(api, db_session, COMPARISON.slot)
    pid, _ = await _approved(api, db_session, "page", "Pillar pages", title="A pillar page")
    assert (await _row(db_session, pid)) is None and FAKE.upserts == []  # Comparison is on, Pillar is off: a pillar page is posted by hand as before


async def test_a_comparison_page_needs_its_competitor_then_goes_to_its_own_collection_with_the_competitor_field(api, db_session):
    _collections()
    await _on(api, db_session, COMPARISON.slot)
    pid, mine = await _approved(api, db_session, "comparison_page", "Comparison pages (5 new)", title="Beacon vs Acme", slug="beacon-vs-acme")
    row = await _row(db_session, pid)
    assert row.state == "failed" and "the competitor's name" in row.note and FAKE.upserts == []
    assert (await api.patch(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine, json={"details": {"competitor": "Acme"}})).status_code == 200
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    sent = FAKE.upserts[0]
    assert sent["collection"] == "col-c" and sent["crm_id"] == pid
    assert (sent["fields"]["Competitor"], sent["fields"]["Slug"], sent["fields"]["Title"]) == ("Acme", "beacon-vs-acme", "Beacon vs Acme")
    row = await _row(db_session, pid)
    assert (row.state, row.slot) == ("staged", COMPARISON.slot)


async def test_blog_articles_write_only_their_own_fields_with_the_faq_split_into_pairs_and_leave_everything_else_alone(api, db_session):
    _collections()
    await _on(api, db_session, ARTICLES.slot)
    pid, _ = await _approved(api, db_session, "article", "Blog articles", title="Why onboarding stalls", body=ARTICLE_BODY, slug="why-onboarding-stalls")
    row = await _row(db_session, pid)
    assert row.state == "staged" and row.slot == ARTICLES.slot
    fields = FAKE.upserts[0]["fields"]
    assert FAKE.upserts[0]["collection"] == "col-a"
    assert set(fields) == {"Title", "Slug", "Date", "Content", "Meta Title", "Meta Description", "FAQ Question 1", "FAQ Answer 1", "FAQ Question 2", "FAQ Answer 2"}
    assert not {"Articles", "Categories", "Image", "Name", "Content 2", "Link", "CRM ID"} & set(fields)  # the existing fields are never written (CRM ID is set by the helper, beside the fields)
    assert (fields["FAQ Question 1"], fields["FAQ Answer 1"], fields["FAQ Answer 2"]) == ("Why?", "Because.", "Like this.")
    assert "FAQ" not in fields["Content"] and "The end." in fields["Content"] and "The article text." in fields["Content"]
    assert "faq_note" not in row.details and row.details["faq"] == "filled"


async def test_more_than_five_faq_pairs_send_five_and_say_so(api, db_session):
    _collections()
    await _on(api, db_session, ARTICLES.slot)
    faq = "".join(f"### Q{n}?\n\nA{n}.\n\n" for n in range(1, 8))
    pid, _ = await _approved(api, db_session, "article", "Blog articles", body=f"Text.\n\n## FAQ\n\n{faq}", slug="seven-questions")
    fields = FAKE.upserts[0]["fields"]
    assert "FAQ Question 5" in fields and "FAQ Question 6" not in fields
    assert (await _row(db_session, pid)).details["faq_note"] == "Only the first 5 FAQ questions went to Framer."


async def test_a_case_study_or_an_ai_answers_piece_never_reaches_the_articles_slot_and_is_posted_by_hand(api, db_session):
    _collections()
    await _on(api, db_session, ARTICLES.slot)
    for channel in ("Case studies", "AI answers (AEO)"):
        pid, mine = await _approved(api, db_session, "article", channel, title=f"A {channel}")
        assert (await _row(db_session, pid)) is None
        view = (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()
        assert (view["slot"], view["on"], view["by_tool_only"]) == (None, False, False)
        assert (await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": f"https://www.beacon.li/x/{uuid.uuid4().hex[:6]}"})).status_code == 200
    assert FAKE.upserts == []


async def test_a_slug_that_exists_in_framer_is_a_plain_failure_with_the_helpers_words(api, db_session, monkeypatch):
    _collections()
    await _on(api, db_session, ARTICLES.slot)

    async def refuse(collection_id, crm_id, fields):
        from gtm.integrations.brevo import ToolError

        raise ToolError("Framer couldn't put the item in the collection: An item with that address already exists in Framer and was not made by the CRM, so nothing was written.")

    monkeypatch.setattr(FAKE, "upsert_draft", refuse)
    pid, _ = await _approved(api, db_session, "article", "Blog articles", slug="an-old-article")
    row = await _row(db_session, pid)
    assert row.state == "failed" and "already exists in Framer" in row.note and "unexpected" not in row.note


async def test_the_studio_route_is_off_while_any_framer_channel_is_on(api, db_session):
    from gtm.modules.sourcing.models import StudioJobSlotRecord

    studio = await db_session.get(StudioJobSlotRecord, publish.SLOT)
    if studio is None:
        studio = StudioJobSlotRecord(key=publish.SLOT)
        db_session.add(studio)
    studio.kind, studio.enabled, studio.webhook_sealed = "workflow", True, "sealed"
    await db_session.commit()
    assert await publish.slot_on(db_session) is True
    await _on(api, db_session, ARTICLES.slot)
    assert await publish.slot_on(db_session) is False
    await db_session.execute(text("UPDATE content_publish_slots SET enabled = false"))
    await db_session.commit()
    assert await publish.slot_on(db_session) is True


async def test_the_check_reads_each_channels_live_address(api, db_session):
    _collections()
    await _on(api, db_session, ARTICLES.slot)
    pid, mine = await _approved(api, db_session, "article", "Blog articles", title="Why onboarding stalls", slug="why-onboarding-stalls")
    FAKE.items[pid]["draft"] = False
    FAKE.pages["https://www.beacon.li/blog/why-onboarding-stalls"] = (200, "<title>Meta T</title>")
    assert await _refresh(api, mine) == {"checked": 1, "changed": 1}
    row = await _row(db_session, pid)
    assert (row.state, row.url) == ("live", "https://www.beacon.li/blog/why-onboarding-stalls")
