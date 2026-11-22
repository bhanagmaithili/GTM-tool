"""A comparison page slot has no piece when its draft is asked for, so the rival and the research about them are typed in the slot brief (competitor, competitor_notes). The gate that said 'name the competitor ...' and 'paste public research ...' reads them, and the payload carries them. Studio is never called."""
from __future__ import annotations

from gtm.modules.content_plan import slots
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_sequences import research_inputs, slot_competitor
from tests.gtm.test_gtm_content_channel_slot_e2e import _channel_slot

NOTES = "Acme pricing page (https://acme.example/pricing): per-seat plans from $29.\n\nAcme docs (https://acme.example/docs): SSO on the Business plan."


async def _comparison_slot(db_session):
    owner, _, row, run = await _channel_slot(db_session)
    row.setup = {**row.setup, "template": {**row.setup["template"], "piece_kind": "comparison_page"}}
    run.slot_state, run.agent_state, run.brief, run.piece_id = "to_plan", None, {}, None
    await db_session.flush()
    return run


async def test_a_comparison_slot_without_the_fields_is_refused_in_words_and_with_them_it_passes_the_gate(db_session):
    run = await _comparison_slot(db_session)
    said = await research_inputs.gap_message(db_session, run, None, "comparison_page")
    assert said and "name the competitor" in said and "Research notes" in said  # the existing refusal, no piece to read
    run.brief = {"competitor": "Acme", "competitor_notes": NOTES}
    await db_session.flush()
    assert await research_inputs.gap_message(db_session, run, None, "comparison_page") is None  # the brief answers both
    run.brief = {"competitor": "Acme"}
    await db_session.flush()
    only = await research_inputs.gap_message(db_session, run, None, "comparison_page")
    assert only and "name the competitor" not in only and "Research notes" in only  # each missing part is still named on its own


async def test_the_payload_carries_the_rival_and_the_notes_as_competitor_research(db_session):
    run = await _comparison_slot(db_session)
    run.brief = {"competitor": "Acme", "competitor_notes": NOTES}
    await db_session.flush()
    got = await research_inputs.for_run(db_session, run, None, "comparison_page")
    assert got["competitor"] == "Acme"
    assert [i["summary"] for i in got["competitor_research"]] == NOTES.split("\n\n") and got["competitor_research"][0]["url"] == "https://acme.example/pricing"  # one block per source
    other = await research_inputs.for_run(db_session, run, None, "article")
    assert "competitor" not in other and other["competitor_research"] == []  # only a comparison page asks for it


async def test_the_brief_saves_the_fields_and_only_a_comparison_slot_asks_for_them(db_session):
    run = await _comparison_slot(db_session)
    item = await slots.save_brief(db_session, run.id, SlotBrief(topic="Beacon vs Acme", competitor="  Acme  ", competitor_notes=NOTES))
    assert item.needs_competitor is True
    assert slot_competitor.of_brief(run)[0] == "Acme" and slot_competitor.of_brief(run)[1] == NOTES.strip()


async def test_a_post_channel_slot_never_asks_for_a_rival(db_session):
    _, _, _, plain = await _channel_slot(db_session)
    plain.slot_state, plain.agent_state, plain.brief, plain.piece_id = "to_plan", None, {}, None
    await db_session.flush()
    assert (await slots.one(db_session, plain.id)).needs_competitor is False  # a post channel never shows them
