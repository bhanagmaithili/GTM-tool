"""Sanity's walk of the Control panel (items 50 to 55): one task reads one way everywhere, no raw decimals, no test pieces, and a sequence that is on track says why its channel is not."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_channel_target import _approved, _marketer
from tests.gtm.test_gtm_content_sequences import BASE as SEQ, MARKETING
from tests.gtm.test_gtm_marketing_control import _person, _task
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan
from gtm.platform.errors import Unprocessable  # noqa: F401
from tests.gtm.factories import bearer, make_user, token_for


async def test_the_overview_headline_shows_a_whole_number_without_raw_decimals(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    motion_id = await db_session.scalar(__import__("sqlalchemy").text("SELECT id FROM mp_motion WHERE key = 'be-found'"))
    db_session.add(TileRecord(motion_id=motion_id, label="AI answers naming Beacon, 30 days", source_kind="manual", value=Decimal("188.0000"), sort_order=1))
    await db_session.commit()
    page = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    headline = next(m for m in page["motions"] if m["key"] == "be-found")["headline"]
    assert headline == "AI answers naming Beacon, 30 days: 188"


async def test_the_overview_hides_test_pieces_and_prints_a_tasks_title_the_way_my_day_does(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    db_session.add_all([ContentPieceRecord(kind="article", title="[TEST] Case studies walk, do not post", channel="Blog articles", program="be-found", status="in_review"),
                        ContentPieceRecord(kind="article", title="A real piece", channel="Blog articles", program="be-found", status="in_review")])
    await _task(db_session, lead, "Approve C1 to C4 and K1 for the page", utc_now_naive() - timedelta(days=2))
    await db_session.commit()
    page = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    waiting = [r["title"] for r in page["needs_approval"]]
    assert "A real piece" in waiting and not any("[TEST]" in t for t in waiting)
    from gtm.modules.myday.marketing_words import plain_title

    late = [r["title"] for r in page["overdue"]]
    assert late and all(t == plain_title(t) or "C1" not in t for t in late)  # no coded title survives that My day would clean
    assert plain_title("Approve C1 to C4 and K1 for the page") in late


async def test_a_sequence_that_is_on_track_says_why_its_channel_is_not(api, db_session):
    owner, mine = await _marketer(db_session)
    head_id, head = await _marketer(db_session, "marketing_head")
    ceo_user = await make_user(db_session, role="ceo")
    ceo = {**bearer(token_for(ceo_user, "ceo")), **MARKETING}
    await _plan(db_session, owner)
    await _approved(api, db_session, mine, {**head, "user": head_id}, owner)
    await _task(db_session, owner, "Fix the old page", utc_now_naive() - timedelta(days=3))
    rows = (await api.get(f"{SEQ}/rows", headers=ceo)).json()["rows"]
    row = next(r for r in rows if r["channel"] == "Blog articles")
    if row["state"] in ("late", "paused", "draft"):
        assert row["channel_note"] is None  # a late sequence already says it is late: no second note
    else:
        assert "overdue task that is not a step of this sequence" in (row["channel_note"] or "")  # the sequence is fine: the page says why the channel reads At risk
