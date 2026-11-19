"""The Standard reads the same live records as the grid: measure by the shared binding, publish and status through every slot the CRM has, inputs from facts, backlog, notes and numbers, start from a connected tool."""
from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content.tool_publish_models import PublishSlotRecord, ToolPublishRecord
from gtm.modules.marketing_backlog.models import BacklogItemRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE


async def _channel(session, lead, name, tool=None):
    motion = await session.scalar(text("SELECT id FROM mp_motion WHERE key = 'be-found'"))
    if motion is None:
        m = MotionRecord(key="be-found", letter="A", name="Be found", lead_user_ids=[str(lead)], sort_order=1, program_value="be-found")
        session.add(m)
        await session.flush()
        motion = m.id
    c = ChannelRecord(motion_id=motion, name=name, owner_user_id=lead, tool=tool, state="planned")
    session.add(c)
    await session.commit()
    return c.id


async def _points(api, headers, name):
    page = (await api.get(f"{BASE}/motions/be-found?period=month", headers=headers)).json()
    row = next(c for c in page["channels"] if c["name"] == name)
    return {p["key"]: p for p in row["standard"]["points"]}


async def test_measure_uses_the_same_binding_as_the_grid_so_a_site_level_number_counts(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, "AI answers (AEO)", "BeaconTrack")
    await _channel(db_session, lead, "Creators")
    db_session.add(MetricValueRecord(metric_key="aeo_prompts_tracked", value=Decimal("44"), as_of=utc_now_naive() - timedelta(days=3), source="BeaconTrack sync"))
    await db_session.commit()
    aeo = (await _points(api, ceo, "AI answers (AEO)"))["measure"]
    assert aeo["state"] == "yes" and "mapped to this channel by rule" in aeo["why"] and "BeaconTrack" in aeo["why"]
    creators = (await _points(api, ceo, "Creators"))["measure"]
    assert creators["state"] == "no" and "the CRM keeps no count of its own for it" in creators["why"]


async def test_publish_and_status_read_every_slot_not_only_websites_and_say_which(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, "Newsletter", "Brevo")
    await _channel(db_session, lead, "Creators")
    piece = ContentPieceRecord(kind="newsletter", title="November issue", channel="Newsletter", program="be-found", status="approved", approved_at=utc_now_naive())
    db_session.add(piece)
    await db_session.commit()
    pts = await _points(api, ceo, "Newsletter")
    assert pts["publish"]["state"] == "no" and "marketing.email_publish" in pts["publish"]["why"] and "switched off" in pts["publish"]["why"]  # built, off: not 'not built'
    none = await _points(api, ceo, "Creators")
    assert none["publish"]["state"] == "not_built" and none["status"]["state"] == "not_built" and "No publish slot in the CRM takes this channel's content kinds" in none["publish"]["why"]
    slot = await db_session.get(PublishSlotRecord, "marketing.email_publish") or PublishSlotRecord(key="marketing.email_publish")
    slot.enabled = True
    db_session.add(slot)
    row = ToolPublishRecord(piece_id=piece.id, slot="marketing.email_publish", state="staged", checked_at=utc_now_naive() - timedelta(hours=2), url="https://app.brevo.example/draft/1")
    db_session.add(row)
    await db_session.commit()
    pts = await _points(api, ceo, "Newsletter")
    assert pts["publish"]["state"] == "no" and "staged in" in pts["publish"]["why"] and "marketing.email_publish" in pts["publish"]["why"]
    assert pts["status"]["state"] == "yes" and "marketing.email_publish" in pts["status"]["why"]
    row.state, row.acted_by_id = "live", lead
    await db_session.commit()
    pts = await _points(api, ceo, "Newsletter")
    assert pts["publish"]["state"] == "yes" and "a person made it live" in pts["publish"]["why"] and "marketing.email_publish" in pts["publish"]["why"]


async def test_inputs_count_facts_backlog_research_notes_and_bound_numbers_and_say_which(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    cid = await _channel(db_session, lead, "Blog articles")
    await _channel(db_session, lead, "Creators")
    assert (await _points(api, ceo, "Creators"))["inputs"]["state"] == "no"
    db_session.add(BacklogItemRecord(channel_id=cid, title="An idea", dedupe_key="an idea", status="accepted"))
    await db_session.commit()
    pts = await _points(api, ceo, "Blog articles")
    assert pts["inputs"]["state"] == "yes" and "1 backlog idea suggested, accepted or scheduled for it" in pts["inputs"]["why"]
    piece = ContentPieceRecord(kind="article", title="With notes", channel="Blog articles", program="be-found", fact_ids=[str(uuid.uuid4())])
    db_session.add(piece)
    await db_session.flush()
    db_session.add(ToolPublishRecord(piece_id=piece.id, slot="marketing.framer_articles", state="none", details={"research_notes": "a source"}))
    await db_session.commit()
    why = (await _points(api, ceo, "Blog articles"))["inputs"]["why"]
    assert "its pieces cite approved facts" in why and "research notes on 1 piece" in why


async def test_a_channel_run_by_a_connected_tool_with_a_sync_starts_and_the_draft_reason_is_true(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, "Newsletter", "Brevo")
    assert (await _points(api, ceo, "Newsletter"))["start"]["state"] == "no"
    await db_session.execute(text("CREATE TABLE IF NOT EXISTS marketing_tool_connections (tool text primary key, enabled boolean, last_synced_at timestamptz, last_status text)"))
    await db_session.execute(text("DELETE FROM marketing_tool_connections"))
    await db_session.execute(text("INSERT INTO marketing_tool_connections (tool, enabled, last_synced_at, last_status) VALUES ('brevo', true, :t, 'ok')"), {"t": utc_now_naive()})
    await db_session.commit()
    pts = await _points(api, ceo, "Newsletter")
    assert pts["start"]["state"] == "yes" and "Brevo is on and last synced" in pts["start"]["why"]
    assert pts["draft"]["state"] == "no" and "not stored" not in pts["draft"]["why"]  # the draft point never claims Checker verdicts are unstored on a build that stores them


async def test_the_publish_read_is_bounded_old_live_rows_are_left_out_and_every_not_live_row_is_read(api, db_session):
    from sqlalchemy import event

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _channel(db_session, lead, "Newsletter", "Brevo")
    now = utc_now_naive()
    old = ContentPieceRecord(kind="newsletter", title="Old issue", channel="Newsletter", program="be-found", status="posted", approved_at=now - timedelta(days=900))
    new = ContentPieceRecord(kind="newsletter", title="New issue", channel="Newsletter", program="be-found", status="approved", approved_at=now)
    db_session.add_all([old, new])
    await db_session.flush()
    long_ago = now - timedelta(days=900)
    db_session.add_all([ToolPublishRecord(piece_id=old.id, slot="marketing.email_publish", state="live", live_at=long_ago, checked_at=long_ago, acted_by_id=lead),
                        ToolPublishRecord(piece_id=new.id, slot="marketing.email_publish", state="staged", checked_at=long_ago)])  # not live: always read, however old
    await db_session.commit()
    await db_session.execute(text("UPDATE content_tool_publishes SET updated_at = :t, created_at = :t"), {"t": long_ago})
    await db_session.commit()
    seen: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()

    def spy(conn, cursor, statement, *args):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", spy)
    try:
        pts = await _points(api, ceo, "Newsletter")
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert pts["publish"]["state"] == "no" and "staged in" in pts["publish"]["why"]  # the 900-day-old live row is not read; the old staged one is
    tool_sql = [q for q in seen if "FROM content_tool_publishes t JOIN content_pieces p" in q and "t.slot, t.state" in q]
    assert tool_sql and all("t.state <> 'live' OR t.updated_at >=" in q for q in tool_sql), "the tool-publish read must carry a date bound on live rows"
