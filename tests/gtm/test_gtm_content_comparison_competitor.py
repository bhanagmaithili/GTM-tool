"""Row 2, Comparison pages: the author names the competitor before Send for review, behind an OFF admin switch. Studio is never called; nothing is sent or posted."""
from __future__ import annotations

import uuid

from gtm.modules.content import competitor
from gtm.modules.content.tool_publish_framer_channels import COMPARISON
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_pieces import _marketer

PIECES = "/api/v2/content-pieces"
SETTINGS = "/api/v2/content-sequences/settings"  # the Sequences settings (admin switches)


async def _admin(db_session):
    admin_id = await make_user(db_session, role="admin")
    return {**bearer(token_for(admin_id, "admin")), workspace.HEADER: "marketing"}


async def _piece(api, headers, approver, kind="comparison_page", **extra):
    made = await api.post(PIECES, headers=headers, json={"title": "Beacon vs Acme", "kind": kind, "body": "A fair comparison.", "approver_id": str(approver), **extra})
    assert made.status_code == 201, made.text
    return made.json()


async def test_the_rule_is_off_by_default_and_a_comparison_page_is_sent_for_review_as_before(api, db_session):
    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    piece = await _piece(api, mine, head)
    assert piece["competitor"] is None
    assert (await api.get(SETTINGS, headers=await _admin(db_session))).json()["comparison_competitor_on"] is False
    sent = await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert sent.status_code == 200 and sent.json()["status"] == "in_review"


async def test_switched_on_a_comparison_page_cannot_be_sent_without_a_competitor_and_the_message_says_why(api, db_session):
    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    admin = await _admin(db_session)
    assert (await api.put(SETTINGS, headers=admin, json={"comparison_competitor_on": True})).json()["comparison_competitor_on"] is True
    piece = await _piece(api, mine, head)
    refused = await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert refused.status_code == 422 and competitor.MESSAGE in refused.text
    assert (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["status"] == "draft"
    blank = await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"competitor": "   "})
    assert blank.json()["competitor"] is None
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 422
    named = await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"competitor": "  Acme   Corp "})
    assert named.json()["competitor"] == "Acme Corp"
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).json()["status"] == "in_review"


async def test_a_competitor_set_through_the_tool_publish_details_counts_for_the_rule(api, db_session):
    """Pipeline's Framer card writes the same details key; the rule reads whatever is there."""
    from gtm.modules.content.tool_publish_models import ToolPublishRecord

    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    await api.put(SETTINGS, headers=await _admin(db_session), json={"comparison_competitor_on": True})
    piece = await _piece(api, mine, head)
    db_session.add(ToolPublishRecord(piece_id=uuid.UUID(piece["id"]), slot=COMPARISON.slot, state="none", details={"competitor": "Rival Co"}))
    await db_session.flush()
    assert (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["competitor"] == "Rival Co"
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200
    cleared = await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"competitor": ""})
    assert cleared.status_code == 409  # in review now: only a draft or a sent-back piece is edited


async def test_the_rule_is_for_comparison_pages_only(api, db_session):
    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    await api.put(SETTINGS, headers=await _admin(db_session), json={"comparison_competitor_on": True})
    for kind in ("post", "page", "article"):
        piece = await _piece(api, mine, head, kind=kind)
        assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200, kind


async def test_a_competitor_can_be_given_when_the_piece_is_made_and_only_the_author_changes_it(api, db_session):
    _, mine = await _marketer(db_session)
    _, others = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    piece = await _piece(api, mine, head, competitor="Acme")
    assert piece["competitor"] == "Acme"
    assert (await api.patch(f"{PIECES}/{piece['id']}", headers=others, json={"competitor": "Hijack"})).status_code == 403
    assert (await api.post(PIECES, headers=mine, json={"title": "x" * 3, "kind": "comparison_page", "competitor": "y" * 121})).status_code == 422


async def test_the_brief_carries_the_competitor_of_a_comparison_page_and_no_key_for_other_pieces(api, db_session):
    from sqlalchemy import select

    from gtm.modules.content.models import ContentPieceRecord
    from gtm.modules.content.tool_publish_models import ToolPublishRecord
    from gtm.modules.content_sequences import pipeline

    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    named = await db_session.get(ContentPieceRecord, (await _piece(api, mine, head, competitor="Acme"))["id"])
    plain = await db_session.get(ContentPieceRecord, (await _piece(api, mine, head, kind="post"))["id"])
    stored = await db_session.scalar(select(ToolPublishRecord.details).where(ToolPublishRecord.piece_id == named.id))
    assert stored == {"competitor": "Acme"}  # the same store and key Pipeline's Framer adapter reads
    with_it = await pipeline.payload(db_session, named, asset_type="comparison_page", channel="Comparison pages", program=None, theme="Beacon vs Acme")
    without = await pipeline.payload(db_session, plain, asset_type="post", channel=None, program=None, theme="x")
    assert with_it["competitor"] == "Acme"
    assert "competitor" not in without


async def test_the_switch_is_for_admins_and_leaks_nowhere(api, db_session):
    _, mine = await _marketer(db_session)
    assert (await api.put(SETTINGS, headers=mine, json={"comparison_competitor_on": True})).status_code == 403
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.put(SETTINGS, headers=headers, json={"comparison_competitor_on": True})).status_code == 403, role
            assert (await api.get(f"{PIECES}/counts", headers=headers)).status_code == 403, role


def test_the_competitor_is_kept_under_the_comparison_slot_pipeline_publishes_with():
    assert competitor.SLOT == COMPARISON.slot == "marketing.framer_comparison"
    assert competitor.DETAIL in dict(COMPARISON.details)
