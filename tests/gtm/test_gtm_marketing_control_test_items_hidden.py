"""[TEST] pieces, tasks and sequences are never counted by the grid or the Standard, or listed on the motion page (the rule My day uses), for every kind of channel: one row-level case per kind."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content.tool_publish_models import PublishSlotRecord, ToolPublishRecord
from gtm.modules.content_sequences.models import ContentSequenceRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person, _task
from tests.gtm.test_gtm_marketing_control_edit import BASE
from tests.gtm.test_gtm_marketing_control_standard_live import _channel

# (channel as the plan names it, the content kind its template makes, the publish slot that takes it, or None when no slot does)
CASES = [
    ("Comparison pages (5 new)", "comparison_page", "marketing.framer_comparison"),
    ("Blog articles", "article", "marketing.framer_articles"),
    ("Newsletter", "newsletter", "marketing.email_publish"),
    ("LinkedIn company page", "post", "marketing.social_publish"),
    ("LinkedIn founder and leader posts", "founder_post", "marketing.social_publish"),
    ("YouTube", "video", "marketing.youtube_publish"),
    ("Analysts and PR", "pitch", "marketing.mail_draft"),
    ("Case studies", "case_study", None),  # no tool path: Not built (listed for Rakesh)
    ("Review sites (G2, Capterra, Gartner Peer Insights)", "listing", None),  # no tool path: Not built (listed for Rakesh)
]


async def _live(api, headers, name):
    page = (await api.get(f"{BASE}/motions/be-found?period=month", headers=headers)).json()
    return next(c for c in page["channels"] if c["name"] == name)


@pytest.mark.parametrize(("name", "kind", "slot"), CASES)
async def test_a_test_piece_changes_nothing_on_the_row_or_the_standard_whatever_the_kind(api, db_session, name, kind, slot):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, name)
    now = utc_now_naive()
    real = ContentPieceRecord(kind=kind, title="A real piece", channel=name, program="be-found", status="approved", approved_at=now)
    db_session.add(real)
    await db_session.commit()
    row = await _live(api, ceo, name)
    points = {p["key"]: p for p in row["standard"]["points"]}
    if slot is None:
        assert points["publish"]["state"] == "not_built" and "No publish slot in the CRM takes this channel's content kinds" in points["publish"]["why"]
    else:
        assert points["publish"]["state"] == "no" and slot in points["publish"]["why"]  # the slot is named whichever channel it serves
    assert "1 piece approved" in row["live"]["output_text"]
    before = points["publish"]["state"]
    # A test piece, approved and (where a slot exists) live in the tool: it must not move anything.
    test = ContentPieceRecord(kind=kind, title="[TEST] walk, do not post", channel=name, program="be-found", status="approved", approved_at=now, publish_state="live", live_url="https://example.test/x", publish_checked_at=now)
    db_session.add(test)
    await db_session.flush()
    if slot:
        db_session.add(PublishSlotRecord(key=slot, enabled=True)) if await db_session.get(PublishSlotRecord, slot) is None else None
        db_session.add(ToolPublishRecord(piece_id=test.id, slot=slot, state="live", checked_at=now, live_at=now, acted_by_id=lead))
    await db_session.commit()
    row = await _live(api, ceo, name)
    points = {p["key"]: p for p in row["standard"]["points"]}
    assert points["publish"]["state"] == before and points["status"]["state"] != "yes"  # a live test piece never ticks publish or status
    assert row["live"]["output_text"] == "1 piece approved"  # nor is it counted as made


async def test_a_test_task_and_a_test_sequence_are_not_counted_or_listed(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, "Blog articles")
    await _task(db_session, lead, "[TEST] walk the page", utc_now_naive() - timedelta(days=4))  # overdue, but a test
    await _task(db_session, lead, "A real task", utc_now_naive() + timedelta(days=4))
    db_session.add(ContentSequenceRecord(name="TEST-VERIFY sequence", channel="Blog articles", program="be-found", piece_kind="article", status="approved", owner_id=lead, interval_days=14, start_date=date(2026, 11, 20)))
    await db_session.commit()
    page = (await api.get(f"{BASE}/motions/be-found?period=month", headers=ceo)).json()
    titles = [i["title"] for i in page["items"]]
    assert titles == ["A real task"]  # the motion page does not list the test task
    row = next(c for c in page["channels"] if c["name"] == "Blog articles")
    assert row["counts"]["overdue"] == 0 and row["live"]["state"] != "at_risk"  # its overdue date does not make the channel At risk
    assert row["live"]["owner_records"] is None or "TEST" not in row["live"]["owner_records"]
    assert row["live"]["sequences"] == []  # the test sequence is not a sequence of the channel
    overview = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    assert not any("TEST" in i["title"] for i in overview["overdue"] + overview["needs_approval"])


async def test_the_review_program_row_reads_the_reviews_published_count_the_crm_keeps(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, "Review program")
    live = (await _live(api, ceo, "Review program"))["live"]
    assert live["result"]["text"].startswith("Reviews published (review asks done)") and "counted live from the CRM's own records" in live["result"]["source"]
