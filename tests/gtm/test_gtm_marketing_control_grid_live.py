"""The channel grid reads every column from the live records: owner, actual output, works-in with rows, tool, measured by, result and state. Stored values stay the fallback and are never changed."""
from __future__ import annotations

from datetime import date, timedelta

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
    assert live["owner"] is None and live["output_text"] is None and live["output_count"] == 0
    assert live["tool"]["text"] is None and "No tool is named" in live["tool"]["missing"]
    assert live["measured_by"]["text"] is None and "Nothing is bound" in live["measured_by"]["missing"]
    assert live["result"]["text"] is None and live["result"]["missing"]
    assert row["owner"]["name"] == "Harika"  # the stored owner is untouched and stays the fallback


async def test_the_owner_comes_from_the_approved_content_sequence_and_the_stored_owner_is_shown_when_it_differs(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing", name="Harika")
    runner, _ = await _person(db_session, "marketing", name="Vinay")
    await _plan(db_session, lead)
    db_session.add(ContentSequenceRecord(name="Blog run", channel="Blog articles", program="be-found", piece_kind="article", status="approved", owner_id=runner, interval_days=14, start_date=date(2026, 11, 20)))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert live["owner"]["name"] == "Vinay" and "Blog run" in live["owner_source"] and live["owner_plan"]["name"] == "Harika"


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
    assert "not connected" in (await _live(api, ceo))["live"]["tool"]["text"]
    await _set(db_session, tool="Framer")
    assert "no connection in the CRM" in (await _live(api, ceo))["live"]["tool"]["text"]


async def test_measured_by_and_result_read_the_numbers_bound_to_the_channel(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    cid = await _plan(db_session, lead)
    db_session.add(MetricValueRecord(metric_key="search_console_clicks", channel_id=cid, value=42, as_of=utc_now_naive(), source="Search Console", unit="clicks"))
    await db_session.commit()
    live = (await _live(api, ceo))["live"]
    assert "search console clicks" in live["measured_by"]["text"] and live["measured_by"]["as_of"]
    assert live["result"]["text"].startswith("42 clicks") and live["result"]["source"] == "Search Console" and live["result"]["as_of"]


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
