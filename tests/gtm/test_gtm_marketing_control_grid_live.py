"""The channel grid reads every column from the live records: owner, actual output, works-in with rows, tool, measured by, result and state. Stored values stay the fallback and are never changed."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences.models import ContentSequenceRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


async def _live(api, headers, name="Blog articles"):
    page = (await api.get(f"{BASE}/motions/be-found?period=month", headers=headers)).json()
    return next(c for c in page["channels"] if c["name"] == name)


async def _set(db_session, **cols):
    sets = ", ".join(f"{k} = :{k}" for k in cols)
    await db_session.execute(text(f"UPDATE mp_channel SET {sets}"), cols)
    await db_session.commit()


async def test_a_bare_channel_shows_nothing_bound_and_says_what_is_missing(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, lead)
    row = await _live(api, ceo)
    live = row["live"]
    assert live["owner"]["name"] == "Harika" and live["owner_source"] == "the plan's owner" and live["output_text"] is None and live["output_count"] == 0  # no records: the plan's owner stands
    assert live["tool"]["text"] is None and "No tool is named" in live["tool"]["missing"]
    assert live["measured_by"]["text"] is None and "No number exists in the CRM for this" in live["measured_by"]["missing"]
    assert live["result"]["text"] is None and live["result"]["missing"]
    assert row["owner"]["name"] == "Harika"  # the stored owner is untouched


async def test_the_plans_named_owner_wins_and_the_records_holder_is_shown_beside_it(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing", name="Harika")
    runner, _ = await _person(db_session, "marketing", name="Vinay")
    await _plan(db_session, lead)
    db_session.add(ContentSequenceRecord(name="Blog run", channel="Blog articles", program="be-found", piece_kind="article", status="approved", owner_id=runner, interval_days=14, start_date=date(2026, 11, 20)))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["owner"]["name"] == "Harika" and live["owner_source"] == "the plan's owner"  # a sequence is often just created by whoever set it up
    assert "Vinay" in live["owner_records"] and "Blog run" in live["owner_records"]
    await _set(db_session, owner_user_id=None)  # no named owner: the records say who
    live = (await _live(api, ceo))["live"]
    assert live["owner"]["name"] == "Vinay" and "Blog run" in live["owner_source"] and live["owner_records"] is None


async def test_actual_output_is_counted_from_pieces_posted_and_approved_this_period(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    now = utc_now_naive()
    db_session.add_all([ContentPieceRecord(kind="article", title="Posted", channel="Blog articles", program="be-found", status="posted", posted_at=now, approved_at=now),
                        ContentPieceRecord(kind="article", title="Approved", channel="Blog articles", program="be-found", status="approved", approved_at=now),
                        ContentPieceRecord(kind="article", title="Old", channel="Blog articles", program="be-found", status="posted", posted_at=now - timedelta(days=90), approved_at=now - timedelta(days=90))])
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["output_count"] == 2 and "1 piece posted" in live["output_text"] and "1 piece approved" in live["output_text"]


async def test_works_it_in_needs_the_code_path_and_rows_of_this_channel(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _set(db_session, works_in="content_sequence")
    live = (await _live(api, ceo))["live"]
    assert live["works_in_status"] == "partly" and "nothing of this channel" in live["works_in_why"]  # built, no sequence of this channel yet
    db_session.add(ContentSequenceRecord(name="Blog run", channel="Blog articles", program="be-found", piece_kind="article", status="draft", interval_days=14, start_date=date(2026, 11, 20)))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["works_in_status"] == "exists" and "1 content sequence" in live["works_in_why"]
    await _set(db_session, works_in=None)
    assert (await _live(api, ceo))["live"]["works_in_status"] is None


async def test_the_tool_says_whether_it_is_connected_and_a_tool_with_no_connection_says_so(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _set(db_session, tool="G2")
    assert "no connection is set up yet" in (await _live(api, ceo))["live"]["tool"]["text"]
    await _set(db_session, tool="Sheet")
    assert "no connection exists for it in the CRM" in (await _live(api, ceo))["live"]["tool"]["text"]
    await _set(db_session, tool="Framer, Search Console")  # every tool the text names gets its own state
    text_ = (await _live(api, ceo))["live"]["tool"]["text"]
    assert "Framer: no connection is set up yet" in text_ and "Search Console: no connection is set up yet" in text_


def test_the_tool_words_name_every_connection_and_the_longer_phrase_wins():
    from gtm.modules.marketing_plan import gates

    assert gates.tool_matches("Framer, Search Console") == [("framer", "framer"), ("search console", "google_sync")]
    assert gates.tool_key("LinkedIn Ads") == "linkedin_ads" and gates.tool_key("LinkedIn") == "linkedin_page" and gates.tool_key("Reddit") == "reddit_api" and gates.tool_key("Reddit Ads") == "reddit_ads"
    assert gates.tool_key("Mega4") is None and gates.tool_key("BeaconTrack") == "beacontrack"


async def test_measured_by_and_result_read_the_numbers_bound_to_the_channel(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    cid = await _plan(db_session, lead)
    db_session.add(MetricValueRecord(metric_key="search_console_clicks", channel_id=cid, value=42, as_of=utc_now_naive(), source="Search Console", unit="clicks"))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert "search console clicks" in live["measured_by"]["text"] and live["measured_by"]["as_of"]
    assert live["result"]["text"] == "search console clicks 42 clicks" and live["result"]["source"] == "entered against this channel, Search Console" and live["result"]["as_of"]


async def test_the_state_is_what_the_facts_give_and_the_recorded_word_is_shown_when_it_differs(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)  # recorded as On track
    row = await _live(api, ceo)
    assert row["live"]["state"] == "not_started" and row["live"]["state_recorded_label"] == "On track" and row["live"]["state_final"] is False
    assert row["state"] == "on_track" and row["group"] == "planned"  # the stored word is kept; the filter group follows the facts
    db_session.add(ContentPieceRecord(kind="article", title="Waiting", channel="Blog articles", program="be-found", status="in_review"))
    await db_session.commit()
    assert (await _live(api, ceo))["live"]["state"] == "waiting_approval"


async def test_a_persons_decision_state_stays_and_the_facts_are_shown_beside_it(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _set(db_session, state="blocked", state_reason="Waiting for client numbers")
    now = utc_now_naive()
    db_session.add(ContentPieceRecord(kind="article", title="Posted", channel="Blog articles", program="be-found", status="posted", posted_at=now, approved_at=now))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["state"] == "blocked" and live["state_final"] is True and live["state_reason"] == "Waiting for client numbers"
    assert live["facts_state_label"].startswith("On track")
    stored = await db_session.scalar(text("SELECT state FROM mp_channel"))
    assert stored == "blocked"  # a read never changes what a person recorded


async def test_stalled_or_at_risk_facts_never_flip_a_channel_a_person_parked_or_blocked(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    db_session.add(ContentSequenceRecord(name="Blog run", channel="Blog articles", program="be-found", piece_kind="article", status="approved", interval_days=14, start_date=date(2026, 11, 20)))  # approved, nothing made: stalled
    await db_session.commit()
    assert (await _live(api, ceo))["live"]["state"] == "stalled"  # unrecorded decision: the facts rule
    for state in ("parked", "blocked", "built_off", "experiment", "needs_build", "see_events"):
        await _set(db_session, state=state, state_reason="Rakesh's call")
        live = (await _live(api, ceo))["live"]
        assert live["state"] == state and live["state_final"] is True and live["state_recorded_label"] is None, state


async def test_a_crm_tool_is_inside_the_crm_not_a_missing_connection(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _set(db_session, tool="CRM Sequences")
    assert "inside the CRM" in (await _live(api, ceo))["live"]["tool"]["text"]


async def test_a_channel_that_runs_outside_the_crm_is_on_track_from_fresh_numbers_and_stalled_from_old_ones(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    cid = await _plan(db_session, lead)
    assert (await _live(api, ceo))["live"]["state"] == "not_started"  # no record of any kind
    db_session.add(MetricValueRecord(metric_key="review_g2_count", channel_id=cid, value=120, as_of=utc_now_naive() - timedelta(days=3), source="typed"))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["state"] == "on_track" and live["state_reason"].startswith("Numbers pulled in, last")
    await db_session.execute(text("UPDATE mp_metric_value SET as_of = :t"), {"t": utc_now_naive() - timedelta(days=60)})
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["state"] == "stalled" and live["state_reason"].startswith("No new numbers since")


async def test_a_connected_tool_sync_counts_as_activity_and_an_approved_sequence_is_not_stalled_while_numbers_arrive(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _set(db_session, tool="G2")
    now = utc_now_naive()
    await db_session.execute(text("CREATE TABLE IF NOT EXISTS marketing_tool_connections (tool text primary key, enabled boolean, last_synced_at timestamptz, last_status text)"))
    await db_session.execute(text("INSERT INTO marketing_tool_connections (tool, enabled, last_synced_at, last_status) VALUES ('g2', true, :t, 'ok') ON CONFLICT (tool) DO UPDATE SET enabled = true, last_synced_at = :t, last_status = 'ok'"), {"t": now.replace(tzinfo=None)})
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["state"] == "on_track" and "Numbers pulled in" in live["state_reason"] and "connected, last sync" in live["tool"]["text"]
    db_session.add(ContentSequenceRecord(name="G2 run", channel="Blog articles", program="be-found", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20)))
    await db_session.commit()
    assert (await _live(api, ceo))["live"]["state"] == "on_track"  # numbers keep arriving: not stalled


async def _channel_named(db_session, name, motion_key="be-found"):
    from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
    from sqlalchemy import select

    motion = await db_session.scalar(select(MotionRecord).where(MotionRecord.key == motion_key))
    db_session.add(ChannelRecord(motion_id=motion.id, name=name, state="planned"))
    await db_session.commit()


async def test_records_are_found_by_channel_name_loosely_and_a_blank_program_does_not_hide_them(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Pillar pages (5)")
    await _channel_named(db_session, "Review sites (G2, Capterra, Gartner Peer Insights)")
    now = utc_now_naive()
    db_session.add_all([
        ContentSequenceRecord(name="Pillar 1", channel="Pillar Pages", program="A Be found", piece_kind="page", status="draft", owner_id=lead, interval_days=14, start_date=date(2026, 11, 20)),  # other case, letter+label program
        ContentPieceRecord(kind="page", title="Pillar 1 piece", channel="Pillar pages", program="be-found", status="approved", approved_at=now),
        ContentPieceRecord(kind="article", title="[TEST] Review sites walk", channel="Review sites (G2, Capterra, Gartner)", program=None, status="in_review"),  # the short name, a blank program
        ContentSequenceRecord(name="Review sites run", channel="Review sites (G2, Capterra, Gartner Peer Insights)", program=None, piece_kind="article", status="draft", interval_days=14, start_date=date(2026, 11, 20)),
    ])
    await db_session.commit()
    pillar = await _live(api, ceo, "Pillar pages (5)")
    assert pillar["live"]["owner"]["name"] == "Harika" and "Pillar 1" in (pillar["live"]["owner_records"] or pillar["live"]["owner_source"]) and "1 piece approved" in pillar["live"]["output_text"]
    reviews = await _live(api, ceo, "Review sites (G2, Capterra, Gartner Peer Insights)")
    assert reviews["live"]["state"] == "waiting_approval"  # the piece filed under the short name counts; the sequence under the exact name too
    assert "Review sites walk" not in (reviews["live"]["output_text"] or "")  # in review, not output


async def test_site_level_numbers_are_mapped_to_a_channel_by_rule_and_the_rule_is_shown(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "AI answers (AEO)")
    await _channel_named(db_session, "Newsletter", "be-found")
    now = utc_now_naive()
    db_session.add_all([MetricValueRecord(metric_key="beacontrack_prompts_mentioned", value=7, as_of=now - timedelta(days=4), source="BeaconTrack sync"),
                        MetricValueRecord(metric_key="brevo_opens", value=310, as_of=now - timedelta(days=1), source="Brevo sync"),
                        MetricValueRecord(metric_key="ga4_campaign_x", value=5, as_of=now, source="Google sync")])  # a campaign-level key: no channel
    await db_session.commit()
    aeo = (await _live(api, ceo, "AI answers (AEO)"))["live"]
    assert aeo["state"] == "not_started" and "BeaconTrack: 1 number" in aeo["measured_by"]["text"]  # a site-level number mapped by rule is shown but is not the channel's own activity and "mapped to this channel by rule" in aeo["measured_by"]["text"]
    assert "beacontrack prompts mentioned 7" in aeo["result"]["text"] and "mapped by rule" in aeo["result"]["source"]
    news = (await _live(api, ceo, "Newsletter"))["live"]
    assert "brevo opens 310" in news["result"]["text"] and "Brevo is the newsletter tool" in news["measured_by"]["text"]
    blog = (await _live(api, ceo))["live"]
    assert blog["result"]["text"] is None  # the campaign key maps to nothing, and Blog has no rule


async def test_a_piece_staged_in_the_tool_counts_as_output_and_tasks_under_no_channel_are_counted_apart(api, db_session):
    from tests.gtm.test_gtm_marketing_control import _task

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    now = utc_now_naive()
    db_session.add(ContentPieceRecord(kind="article", title="Staged", channel="Blog articles", program="be-found", status="approved", publish_state="staged", publish_checked_at=now))
    await db_session.commit()
    assert "1 piece staged in the tool" in (await _live(api, ceo))["live"]["output_text"]  # posted_at is never set by the tool path
    for title, channel in (("Blank", ""), ("Weekly rhythm item", "Weekly rhythm"), ("Filed", "Blog articles"), ("Short name of the channel", "Blog articles (3)")):
        await _task(db_session, lead, title, now + timedelta(days=3), channel=channel)
    await db_session.commit()
    page = (await api.get(f"{BASE}/motions/be-found?period=month", headers=ceo)).json()
    assert page["tasks_no_channel"] == 2  # the blank one and the topic label; the two filed under the channel (one by its short name) are in its row


async def test_a_connected_tool_never_synced_says_so_and_a_switched_off_one_says_switched_off(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await db_session.execute(text("CREATE TABLE IF NOT EXISTS marketing_tool_connections (tool text primary key, enabled boolean, last_synced_at timestamptz, last_status text)"))
    await db_session.execute(text("DELETE FROM marketing_tool_connections"))
    await db_session.execute(text("INSERT INTO marketing_tool_connections (tool, enabled, last_synced_at, last_status) VALUES ('g2', true, NULL, NULL), ('reddit_ads', false, NULL, NULL)"))
    await db_session.commit()
    await _set(db_session, tool="G2")
    assert "connected, never synced" in (await _live(api, ceo))["live"]["tool"]["text"]
    await _set(db_session, tool="Reddit Ads")
    assert "switched off" in (await _live(api, ceo))["live"]["tool"]["text"]


async def test_event_approvals_waiting_in_the_events_module_follow_the_events_own_rule(api, db_session):
    from gtm.modules.events.models import EventApprovalRecord, EventRecord

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    for name in ("Upcoming events shortlist", "Tradeshows: London CCO and CS Summits", "Webinars", "Pre-event outreach (6 sequences)"):
        await _channel_named(db_session, name)
    assert (await _live(api, ceo, "Upcoming events shortlist"))["live"]["state"] == "not_started"
    show = EventRecord(name="CCO Summit London", workspace="marketing", type="tradeshow")
    webinar = EventRecord(name="Go-live webinar", workspace="marketing", type="webinar")
    partner = EventRecord(name="Partner dinner", workspace="partnerships", type="tradeshow")
    db_session.add_all([show, webinar, partner])
    await db_session.flush()
    db_session.add_all([EventApprovalRecord(event_id=show.id, kind="qualification", status="waiting", workspace="marketing"),
                        EventApprovalRecord(event_id=show.id, kind="commercial", status="more_info", workspace="marketing"),  # terms for a trade show: Tradeshows, not the shortlist
                        EventApprovalRecord(event_id=show.id, kind="finance", status="approved", workspace="marketing"),  # answered: does not wait
                        EventApprovalRecord(event_id=webinar.id, kind="expense", status="waiting", workspace="marketing"),  # money for a webinar: Webinars
                        EventApprovalRecord(event_id=partner.id, kind="qualification", status="waiting", workspace="partnerships")])  # Partnerships: never counted
    await db_session.commit()
    shortlist = (await _live(api, ceo, "Upcoming events shortlist"))["live"]
    assert shortlist["state"] == "waiting_approval" and "1 qualification approval" in shortlist["state_reason"] and "commercial" not in shortlist["state_reason"]
    assert "1 commercial approval" in (await _live(api, ceo, "Tradeshows: London CCO and CS Summits"))["live"]["state_reason"]
    assert "1 expense approval" in (await _live(api, ceo, "Webinars"))["live"]["state_reason"]


async def test_a_recorded_waiting_approval_with_nothing_behind_it_says_so(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Pre-event outreach (6 sequences)")
    await _set(db_session, state="waiting_approval")
    live = (await _live(api, ceo, "Pre-event outreach (6 sequences)"))["live"]
    assert live["state"] == "not_started" and "No record of its approval exists yet" in live["state_reason"] and live["state_recorded_label"] == "Waiting approval"


async def test_the_grid_reads_stay_bounded_the_latest_metric_per_key_in_the_query_and_old_closed_pieces_left_out(api, db_session):
    from sqlalchemy import event

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    cid = await _plan(db_session, lead)
    now = utc_now_naive()
    for days, value in ((20, 1), (10, 2), (2, 3)):  # three rows of one key: only the latest is read
        db_session.add(MetricValueRecord(metric_key="review_g2_count", channel_id=cid, value=value, as_of=now - timedelta(days=days), source="typed"))
    db_session.add(ContentPieceRecord(kind="article", title="Ancient", channel="Blog articles", program="be-found", status="approved", approved_at=now - timedelta(days=900)))
    db_session.add(ContentPieceRecord(kind="article", title="Old draft", channel="Blog articles", program="be-found", status="draft"))
    await db_session.commit()
    await db_session.execute(text("UPDATE content_pieces SET updated_at = :t, created_at = :t"), {"t": now - timedelta(days=900)})
    await db_session.commit()
    seen: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()

    def spy(conn, cursor, statement, *args):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", spy)
    try:
        live = (await _live(api, ceo))["live"]
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert live["result"]["text"] == "review g2 count 3"  # the latest of the three
    metric_sql = [q for q in seen if "FROM mp_metric_value" in q and "mp_metric_value.metric_key" in q and "ORDER BY" in q]
    assert metric_sql and all("DISTINCT ON" in q for q in metric_sql), "the latest row per key must be chosen in the query"
    piece_sql = [q for q in seen if "FROM content_pieces" in q and "content_pieces.approved_at" in q and "content_pieces.created_at" in q]
    assert piece_sql and all("WHERE" in q and "content_pieces.updated_at >=" in q for q in piece_sql), "the piece read must carry a date bound"
    await _set(db_session, works_in="review_send")
    assert "1 piece of this channel in Review and send" in (await _live(api, ceo))["live"]["works_in_why"]  # the 900-day-old approved piece is not read; the open draft still is


async def test_a_channel_whose_tool_is_not_connected_and_has_nothing_made_reads_blocked_until_it_is_connected(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await db_session.execute(text("CREATE TABLE IF NOT EXISTS marketing_tool_connections (tool text primary key, enabled boolean, last_synced_at timestamptz, last_status text)"))
    await db_session.execute(text("DELETE FROM marketing_tool_connections"))
    await db_session.execute(text("INSERT INTO marketing_tool_connections (tool, enabled, last_synced_at, last_status) VALUES ('reddit_api', false, NULL, NULL)"))
    await db_session.commit()
    await _set(db_session, tool="Reddit", state="not_started")
    live = (await _live(api, ceo))["live"]
    assert live["state"] == "blocked" and live["state_final"] is False and "Reddit not connected" in live["state_reason"] and live["state_recorded_label"] == "Not started"
    await _set(db_session, tool="Sheet")  # a tool nothing can connect to never blocks
    assert (await _live(api, ceo))["live"]["state"] == "not_started"
    await _set(db_session, tool="Reddit")
    await db_session.execute(text("UPDATE marketing_tool_connections SET enabled = true"))
    await db_session.commit()
    assert (await _live(api, ceo))["live"]["state"] == "not_started"  # connected: a normal state again
    await db_session.execute(text("UPDATE marketing_tool_connections SET enabled = false"))
    db_session.add(ContentPieceRecord(kind="post", title="Made", channel="Blog articles", program="be-found", status="approved", approved_at=utc_now_naive()))
    await db_session.commit()
    assert (await _live(api, ceo))["live"]["state"] == "on_track"  # something was made: not blocked


async def test_a_persons_recorded_decision_stays_even_when_the_tool_is_off(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await db_session.execute(text("CREATE TABLE IF NOT EXISTS marketing_tool_connections (tool text primary key, enabled boolean, last_synced_at timestamptz, last_status text)"))
    await db_session.execute(text("DELETE FROM marketing_tool_connections"))
    await db_session.commit()
    for state in ("parked", "experiment", "built_off"):
        await _set(db_session, tool="Reddit", state=state, state_reason="Rakesh's call")
        live = (await _live(api, ceo))["live"]
        assert live["state"] == state and live["state_final"] is True


async def test_tool_names_print_properly_and_a_serving_connection_is_named(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _set(db_session, tool="LinkedIn, YouTube, GA4")
    text_ = (await _live(api, ceo))["live"]["tool"]["text"]
    assert "LinkedIn:" in text_ and "YouTube:" in text_ and "GA4:" in text_ and "Linkedin" not in text_ and "Youtube" not in text_
    await _set(db_session, tool="Campaign Manager")
    assert "Campaign Manager (the LinkedIn Ads connection):" in (await _live(api, ceo))["live"]["tool"]["text"]


async def test_every_synced_key_family_maps_to_the_channel_it_measures_and_brevo_zeros_are_said_to_be_real(api, db_session):
    from gtm.modules.marketing_plan import metric_map

    expect = {"g2_review_count": "review sites", "review_g2_rating": "review sites", "linkedin_company_followers": "linkedin company page", "linkedin_ads_spend": "linkedin ads", "reddit_ads_clicks": "reddit ads",
              "google_ads_spend": "remarketing", "youtube_views": "youtube", "zoom_webinars_30d": "webinars", "press_mentions_press_monthly": "analysts and pr", "community_answers_weekly": "community answers",
              "linkedin_founder_profile_views": "linkedin founder", "brevo_30d_opens": "newsletter", "aeo_prompts_tracked": "ai answers", "ga4_referral_sessions_g2": "review sites", "search_console_clicks": "technical seo"}
    assert {k: (metric_map.rule_for(k).channel if metric_map.rule_for(k) else None) for k in expect} == expect
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Newsletter")
    now = utc_now_naive()
    db_session.add_all([MetricValueRecord(metric_key=k, value=v, as_of=now - timedelta(days=1), source="Brevo sync") for k, v in (("brevo_30d_sent", 0), ("brevo_30d_delivered", 0), ("brevo_30d_opens", 0), ("brevo_subscribers", 240), ("brevo_30d_clicks", 0))])
    await db_session.commit()
    news = (await _live(api, ceo, "Newsletter"))["live"]["result"]["text"]
    assert news.startswith("brevo subscribers 240") and "these zeros are real" in news


async def test_a_piece_with_any_recent_timestamp_is_read_even_when_its_updated_at_is_old(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    now = utc_now_naive()
    db_session.add(ContentPieceRecord(kind="article", title="Approved lately", channel="Blog articles", program="be-found", status="approved", approved_at=now))
    await db_session.commit()
    await db_session.execute(text("UPDATE content_pieces SET updated_at = :t"), {"t": now - timedelta(days=900)})  # raw updates do not always bump it
    await db_session.commit()
    assert "1 piece approved" in (await _live(api, ceo))["live"]["output_text"]


async def test_a_not_started_channel_with_a_site_level_number_says_exactly_that(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Reddit and communities")
    db_session.add(MetricValueRecord(metric_key="reddit_referral_sessions", value=22, as_of=utc_now_naive() - timedelta(days=4), source="Google sync"))
    await db_session.commit()
    live = (await _live(api, ceo, "Reddit and communities"))["live"]
    assert live["state"] == "not_started" and "Only a site-level number is mapped to it (reddit referral sessions 22)" in live["state_reason"]
    assert "no number" not in live["state_reason"].lower().replace("no sequence, piece, task or tool sync", "")  # never 'no number on record' beside a number
    assert live["result"]["text"] == "reddit referral sessions 22"


async def test_a_place_built_but_not_linked_to_the_channel_says_so_and_agrees_with_the_state(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Pre-event outreach (6 sequences)")
    await _set(db_session, works_in="email_sequences")
    live = (await _live(api, ceo, "Pre-event outreach (6 sequences)"))["live"]
    assert live["works_in_status"] == "partly" and live["works_in_why"] == "Built, but nothing of this channel is linked to a record." and live["state"] == "not_started"
    db_session.add(ContentPieceRecord(kind="post", title="Linked", channel="Pre-event outreach (6 sequences)", program="be-found", status="draft"))
    await db_session.commit()
    live = (await _live(api, ceo, "Pre-event outreach (6 sequences)"))["live"]
    assert live["works_in_status"] == "exists" and "1 record linked to this channel" in live["works_in_why"]


async def test_a_number_shows_the_period_it_is_for_and_when_it_was_synced(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "AI answers (AEO)")
    now = utc_now_naive()
    old, new = MetricValueRecord(metric_key="aeo_prompts_tracked", value=Decimal("40"), as_of=now - timedelta(days=20), source="BeaconTrack sync"), MetricValueRecord(metric_key="aeo_prompts_tracked", value=Decimal("44"), as_of=now - timedelta(days=5), source="BeaconTrack sync")
    db_session.add_all([old, new])
    await db_session.commit()
    result = (await _live(api, ceo, "AI answers (AEO)"))["live"]["result"]
    assert result["text"] == "aeo prompts tracked 44"  # the newest row of the key, not an older one
    assert result["as_of"][:10] == (now - timedelta(days=5)).date().isoformat() and result["synced_at"]


async def test_a_channel_whose_tool_is_the_crm_shows_the_crms_own_count_with_its_label(api, db_session):
    from tests.gtm.factories import make_account

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Hunt list: the Tier 1 forty", "be-found")
    await make_account(db_session, name="Tier one co", abm_tier="tier_1")
    await db_session.commit()
    row = await _live(api, ceo, "Hunt list: the Tier 1 forty")
    live = row["live"]
    assert "Tier 1 accounts approved (Tier 1 field set) 1" in live["result"]["text"] and "counted live from the CRM's own records" in live["result"]["source"]
    assert "CRM records, by rule" in live["measured_by"]["text"]
    assert live["state"] == "not_started" and "Only counts the CRM keeps for it are linked" in live["state_reason"]  # the counts are shown, but no work of its own is on record


async def test_events_channels_count_events_of_their_type_and_the_share_kit_counts_posts_and_shares(api, db_session):
    from gtm.modules.events.models import EventRecord
    from gtm.modules.share_kit.models import ShareClickRecord, ShareKitItemRecord

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Tradeshows: London CCO and CS Summits")
    await _channel_named(db_session, "Employee share kit")
    db_session.add_all([EventRecord(name="Show", workspace="marketing", type="tradeshow"), EventRecord(name="Webinar", workspace="marketing", type="webinar"), EventRecord(name="Partner show", workspace="partnerships", type="tradeshow")])
    item = ShareKitItemRecord(title="Post", status="live")
    db_session.add(item)
    await db_session.flush()
    db_session.add_all([ShareClickRecord(item_id=item.id, team="sales", kind="shared"), ShareClickRecord(item_id=item.id, team="sales", kind="copy")])
    await db_session.commit()
    shows = (await _live(api, ceo, "Tradeshows: London CCO and CS Summits"))["live"]["result"]["text"]
    expected = await db_session.scalar(text("SELECT count(*) FROM events WHERE type = 'tradeshow' AND workspace IN ('sales', 'marketing')"))
    assert shows.startswith(f"events {expected};") and expected >= 1  # trade shows only: the webinar and the Partnerships show are not this channel's
    kit = (await _live(api, ceo, "Employee share kit"))["live"]["result"]["text"]
    assert "posts live in the share kit 1" in kit and "shares by staff, last 30 days 1" in kit  # the copy is not a share


async def test_a_channel_only_a_person_can_measure_says_no_number_exists_in_the_crm(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Creators")
    live = (await _live(api, ceo, "Creators"))["live"]
    assert "No number exists in the CRM for this" in live["result"]["missing"] and "Only a person can measure it" in live["result"]["missing"]


async def test_a_failing_own_records_count_leaves_the_others_and_the_rest_of_the_page_intact(api, db_session, monkeypatch):
    from gtm.modules.events.models import EventRecord
    from gtm.modules.marketing_plan import own_records

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _channel_named(db_session, "Tradeshows: London CCO and CS Summits")
    db_session.add(EventRecord(name="Show", workspace="marketing", type="tradeshow"))
    await db_session.commit()

    async def broken(session, types):
        await session.execute(text("SELECT * FROM a_table_that_does_not_exist"))  # a database error: it aborts the transaction unless a savepoint holds it

    monkeypatch.setitem(own_records._EVENT_COUNTS, "events", broken)  # noqa: SLF001
    page = (await api.get(f"{BASE}/motions/be-found?period=month", headers=ceo)).json()
    live = next(c for c in page["channels"] if c["name"].startswith("Tradeshows"))["live"]
    assert live["result"]["text"].startswith("accounts on event lists")  # the failing count is left out, never a zero; the other count and the page survive
    assert "events " not in live["result"]["text"]
    assert any(c["live"]["state"] for c in page["channels"])


async def test_overdue_tasks_read_as_tasks_not_a_clash_with_a_sequences_this_period(api, db_session):
    from tests.gtm.test_gtm_marketing_control import _task

    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _plan(db_session, lead)
    await _task(db_session, lead, "Late one", utc_now_naive() - timedelta(days=3))
    live = (await _live(api, ceo))["live"]
    assert live["state"] == "at_risk" and live["state_reason"] == "Tasks: 1 overdue."
