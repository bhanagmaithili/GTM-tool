"""The FAQ stack together (transcript cap + tl;dv fallback, Partnerships, model extractor): one daily step over a Sales call and a Partnerships call, the model switch off then on with a FAKE client (no real model call), the spend cap, the 15-day memory, the outbound cap and what the Suggestions note says."""
from __future__ import annotations

import json
from types import SimpleNamespace

from sqlalchemy import delete, func, select

from gtm.modules.dealcycle.vocabulary import MAX_NOTES_CHARS, NOTES_STORE_CHARS
from gtm.modules.faq import model_extract as me
from gtm.modules.faq import model_prompt, notify, service, suggest
from gtm.modules.faq import meetings_source as source
from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.outreach import settings as outreach_settings
from gtm.platform import ai, workspace
from tests.gtm.test_gtm_faq_bell import bells
from tests.gtm.test_gtm_faq_meetings import A, Q, call, recording, segments, transcript
from tests.gtm.test_gtm_faq_model import PAIRS, FakeModel, suggestions, turn_on
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

FILLER = "\r\nGuest Beta: filler words go here and here. "


async def a_new_day(session):
    """The daily step runs once a day: forget today's run and clear what it proposed, so the next scenario starts clean (the memory and the spend stay)."""
    await outreach_settings.save_state(session, {suggest.LAST_RUN: None})
    await session.execute(delete(FaqSuggestionRecord))
    await session.flush()


async def stack(session, rep):
    """A Sales call whose notes were cut at the cap (tl;dv has the whole of it) and a Partnerships call with complete notes; both ask the same three questions."""
    cut = (transcript((0, 1)) + FILLER * 1200)[:MAX_NOTES_CHARS]
    sales = await call(session, owner=rep.user_id, text_=cut)
    await recording(session, sales, segments((0, 1, 2)))
    await call(session, owner=rep.user_id, text_=transcript((2, 0, 1)), workspace="partner")


async def meetings_extras(session):
    return (await suggest.last_extras(session))["meetings"]


async def test_the_whole_stack_through_the_daily_step(db_session, monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    await stack(db_session, rep)

    # 1. Switch OFF: the rules read it; the model is never called and nothing is logged.
    assert await suggest.run(db_session, now()) == 3
    assert fake.sent == [] and await db_session.scalar(select(func.count()).select_from(ai.AiCall)) == 0
    rows = await suggestions(db_session)
    assert {r.question for r in rows} == set(Q) and {r.asked_count for r in rows} == {2} and {r.added_via for r in rows} == {"meeting_mixed"} and {r.workspace for r in rows} == {"both"}, "a Sales call and a Partnerships call make one suggestion marked mixed: both reviewer sets"
    extras = await meetings_extras(db_session)
    assert extras == {"calls": 2, "no_turns": 0, "cut": 0, "notes_text": 1, "tldv": 1, "cut_at_cap": 1, "partner_calls": 1}, "the cut notes were replaced by tl;dv, once, and nothing says 'still cut'"
    checked = (await service.page(db_session, admin)).last_checked
    meetings = checked.sources[1]
    assert (meetings.calls, meetings.notes_text, meetings.tldv, meetings.cut_at_cap, meetings.cut, meetings.partner_calls, meetings.method, meetings.note) == (2, 1, 1, 1, 0, 1, "rules", None)

    # 2. Switch ON with a fake client: the model gets the SAME text the rules read (the tl;dv turns for the cut call), and its pairs flow through the shared cleaning, grouping and cap.
    await a_new_day(db_session)
    await turn_on(db_session, monkeypatch, fake)
    assert await suggest.run(db_session, now()) == 3
    assert len(fake.sent) == 2 and any(Q[2] in text for text in fake.sent), "the call whose notes were cut is sent as its tl;dv turns, which hold the third question the cut notes lost"
    assert all(len(text) <= model_prompt.MAX_CHARS + len(model_prompt.user_message("")) for text in fake.sent)
    rows = await suggestions(db_session)
    assert {r.question for r in rows} == set(Q) and {r.asked_count for r in rows} == {2}
    extras = await meetings_extras(db_session)
    assert (extras["method"], extras["calls"], extras["notes_text"], extras["tldv"], extras["cut_at_cap"], extras["partner_calls"]) == ("model", 2, 1, 1, 1, 1)
    assert extras["note"].startswith("model: Haiku 5.5, 2 calls, ~$0.0030 today")
    assert await db_session.scalar(select(func.count()).select_from(ai.AiCall).where(ai.AiCall.feature == me.FEATURE)) == 2

    # 3. The 15-day memory: the same calls again are not sent, yet the per-source counts and the pairs are the same.
    await a_new_day(db_session)
    sent = len(fake.sent)
    assert await suggest.run(db_session, now()) == 3
    extras = await meetings_extras(db_session)
    assert len(fake.sent) == sent and "2 from memory" in extras["note"]
    assert (extras["calls"], extras["notes_text"], extras["tldv"], extras["cut_at_cap"]) == (2, 1, 1, 1), "memory does not change what was read from where"

    # 4. The spend cap reached and nothing in memory: the rules read, and the reason is in the counts.
    await a_new_day(db_session)
    await outreach_settings.save_state(db_session, {me.CACHE_KEY: {}})
    ai.log_call(db_session, user_id=None, feature=me.FEATURE, model="claude-haiku-5-5", usage=SimpleNamespace(input_tokens=5_000_000, output_tokens=0), latency_ms=1, outcome="ok")
    await db_session.flush()
    assert await suggest.run(db_session, now()) == 3
    assert len(fake.sent) == sent, "no call past the cap"
    extras = await meetings_extras(db_session)
    assert extras["method"] == "model" and "cap reached ($0.50 a day)" in extras["note"] and "rules used for 2 calls (cap reached x2)" in extras["note"]
    assert (extras["calls"], extras["notes_text"], extras["tldv"], extras["cut_at_cap"]) == (2, 1, 1, 1)

    # 5. Switched OFF again: the rules read in full, whatever the model remembers.
    await a_new_day(db_session)
    await me.set_settings(db_session, False, None)
    assert await suggest.run(db_session, now()) == 3
    extras = await meetings_extras(db_session)
    assert extras.get("method", "rules") == "rules" and "note" not in extras and len(fake.sent) == sent
    assert [r.title for r in await bells(db_session, admin.user_id)] == ["3 new FAQ suggestions to review"]


async def test_a_text_stored_at_the_new_cap_still_goes_out_capped(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    long = (transcript((0, 1, 2)) + FILLER * 4000)[:NOTES_STORE_CHARS]
    assert len(long) == NOTES_STORE_CHARS > MAX_NOTES_CHARS
    await call(db_session, owner=rep.user_id, text_=long)
    await turn_on(db_session, monkeypatch, fake)
    reading = await source.read(db_session, now())
    assert (reading.calls, reading.notes_text, reading.cut) == (1, 1, 1), "no tl;dv copy: read from the notes and counted as still cut"
    assert len(fake.sent) == 1 and len(fake.sent[0]) <= model_prompt.MAX_CHARS + len(model_prompt.user_message(""))
    assert model_prompt.MAX_CHARS == MAX_NOTES_CHARS == 40_000


async def test_a_partnerships_suggestion_shows_for_sales_and_partnerships_and_reaches_the_reviewers(db_session):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    other = await rep_actor(db_session)  # an ae: not a reviewer
    await call(db_session, owner=rep.user_id, text_=transcript(), workspace="partner")
    await call(db_session, owner=rep.user_id, text_=transcript((2, 0, 1)), workspace="partner")
    try:
        assert await suggest.run(db_session, now()) == 3
        assert {r.added_via for r in await suggestions(db_session)} == {"meeting_partner"}
        for ws, expected in ((workspace.SALES, 3), (workspace.PARTNER, 3), (workspace.MARKETING, 0)):  # 'both' suggestions list on the Sales and Partnerships pages, no longer on Marketing's (it uses no FAQs; approved FAQs marked 'both' still show there)
            workspace.scope(db_session, ws)
            assert len((await service.page(db_session, admin)).suggestions) == expected, ws
        assert admin.user_id in await notify.reviewers(db_session) and other.user_id not in await notify.reviewers(db_session)
        assert len(await bells(db_session, admin.user_id)) == 1 and await bells(db_session, other.user_id) == []
    finally:
        workspace.scope(db_session, workspace.SALES)


async def test_a_failed_model_call_is_retried_and_does_not_hide_the_rules_counts(db_session, monkeypatch):
    fake = FakeModel(json.dumps({"pairs": "nope"}))
    rep = await rep_actor(db_session)
    await stack(db_session, rep)
    await turn_on(db_session, monkeypatch, fake)
    assert await suggest.run(db_session, now()) == 3, "bad json: the rules read both calls"
    extras = await meetings_extras(db_session)
    assert "bad json x2" in extras["note"] and (extras["calls"], extras["tldv"], extras["cut_at_cap"]) == (2, 1, 1)
    await a_new_day(db_session)
    fake.reply = json.dumps({"pairs": PAIRS})
    assert await suggest.run(db_session, now()) == 3 and len(fake.sent) == 4, "not remembered, so asked again"


async def test_the_note_text_comes_from_the_persisted_counts(db_session):
    rep = await rep_actor(db_session)
    await stack(db_session, rep)
    await suggest.run(db_session, now())
    saved = (await outreach_settings.state_of(db_session))[suggest.LAST_SOURCES]["meetings"]
    assert all(isinstance(saved[k], int) for k in suggest.COUNT_KEYS) and "partner" not in saved, "counts are kept; the call ids are not"
    assert A[0]  # fixtures in use
