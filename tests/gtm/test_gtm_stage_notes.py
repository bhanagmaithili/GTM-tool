"""The mandatory stage note: what it asks, what it changes, and what agents are told."""
from __future__ import annotations

import io
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select, text
from starlette.datastructures import UploadFile

from app.api.v1.endpoints import deals as classic
from app.core.exceptions import ValidationError
from gtm.modules.deals import stage_notes
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.deals.stage_notes import StageNoteIn, StageNoteRecord
from gtm.modules.deals.vocabulary import ENTITY
from gtm.modules.intent import results, watchlist
from gtm.modules.intent.models import IntentAlertRecord, IntentWatchRecord
from gtm.modules.intent.vocabulary import is_watching
from gtm.modules.sourcing import past_context
from gtm.modules.sourcing.models import CommentAudioRecord, StudioRunRecord
from gtm.platform import picklists
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


@pytest.fixture(autouse=True)
def _meddpicc_asks_nothing(monkeypatch):
    """What a stage asks of MEDDPICC before a move has its own tests (test_gtm_meddpicc_moves.py)."""
    from unittest.mock import AsyncMock

    from app.api.v1.endpoints import deals as classic_deals

    monkeypatch.setattr(classic_deals, "_check_meddpicc", AsyncMock())

TODAY = date.today()
NOW = datetime.utcnow()
TEXT = "They went quiet after the pricing call last week."
DEFAULT_STAGES = {"closed_lost", "not_a_fit", "cold", "on_hold", "nurture", "reprospect", "churned", "closed_won"}


def note(**fields: Any) -> StageNoteIn:
    return StageNoteIn(**{"note": TEXT, "reason_category": "timing", "keep_watching": "yes", **fields})


async def deal_at(session, domain: str = "acme.com", stage: str = "demo_done", **columns: Any):
    name = domain.split(".")[0].title()
    company = await make_account(session, name=name, domain=domain)
    deal = await make_deal(session, company, name=f"{name} - Beacon", stage=stage, stage_entered_at=NOW - timedelta(days=30), **columns)
    return company, deal


async def move(session, user_id, deal_id, **fields: Any):
    tasks = MagicMock()
    user = SimpleNamespace(id=user_id, name="Rep", email="rep@beacon.li", role="admin", is_admin=True)
    return await classic.move_stage(deal_id, classic.DealStageMoveRequest(**fields), session, user, tasks)


async def notes_on(session, deal_id) -> list[StageNoteRecord]:
    return list((await session.scalars(select(StageNoteRecord).where(StageNoteRecord.deal_id == deal_id).order_by(StageNoteRecord.created_at).execution_options(populate_existing=True))).all())


async def fresh(session, deal_id) -> DealRecord:
    return await session.get(DealRecord, deal_id, populate_existing=True)


@pytest.fixture(autouse=True)
def no_transcription_queue(monkeypatch):
    queued: list[str] = []
    from app.tasks import sourcing as tasks

    monkeypatch.setattr(tasks.transcribe_sourcing_voice, "delay", lambda audio_id: queued.append(audio_id))
    monkeypatch.setattr(classic, "record_deal_stage_milestone", AsyncMock())
    return queued


async def test_the_default_stages_need_a_note(db_session):
    assert await stage_notes.stages_needing_note(db_session) == DEFAULT_STAGES


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"note": "Too short"}, "at least 30"),
        ({"note": "   " + "x" * 29 + "   "}, "at least 30"),
        ({"note": None}, "at least 30"),
        ({"reason_category": None}, "Pick a reason"),
        ({"reason_category": "because"}, "Pick a reason"),
        ({"reason_category": "deal_won"}, "Pick a reason"),
        ({"reason_category": "lost_to_competitor"}, "which competitor"),
        ({"keep_watching": None}, "keep watching"),
        ({"keep_watching": "until"}, "day in the future"),
        ({"keep_watching": "until", "watch_until": TODAY}, "day in the future"),
    ],
)  # fmt: skip
async def test_what_a_note_has_to_have(db_session, fields, problem):
    user = await make_user(db_session, role="ae")
    with pytest.raises(Unprocessable, match=problem):
        await stage_notes.check(db_session, user, "cold", note(**fields), TODAY)


async def test_a_good_note_is_tidied(db_session):
    user = await make_user(db_session, role="ae")
    found = await stage_notes.check(
        db_session, user, "closed_lost", note(note=f"  {TEXT}  ", reason_category="lost_to_competitor", competitor=" Rocketlane ", keep_watching="no", watch_until=TODAY + timedelta(days=9), reengage_trigger="  If they drop Rocketlane "), TODAY,
    )  # fmt: skip
    assert (found.note, found.competitor, found.watch_until, found.reengage_trigger) == (TEXT, "Rocketlane", None, "If they drop Rocketlane")
    other = await stage_notes.check(db_session, user, "cold", note(competitor="Stray"), TODAY)
    assert other.competitor is None
    assert (await stage_notes.check(db_session, user, "closed_won", note(reason_category="deal_won"), TODAY)).reason_category == "deal_won"


async def test_a_recording_stands_in_for_typing_but_only_your_own(db_session):
    user = await make_user(db_session, role="ae")
    other = await make_user(db_session, role="ae")
    audio = CommentAudioRecord(content_type="audio/webm", size_bytes=3, data=b"abc", uploaded_by_id=user, created_at=NOW)
    db_session.add(audio)
    await db_session.flush()
    found = await stage_notes.check(db_session, user, "cold", note(note=None, audio_id=audio.id), TODAY)
    assert found.audio_id == audio.id and found.note is None
    with pytest.raises(Unprocessable, match="isn't yours"):
        await stage_notes.check(db_session, other, "cold", note(note=None, audio_id=audio.id), TODAY)


def test_a_workspaces_saved_rules_get_the_flag_too():
    import importlib.util
    from pathlib import Path

    path = next(Path(__file__).resolve().parents[2].glob("alembic/versions/189_*.py"))
    spec = importlib.util.spec_from_file_location("migration_189", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    saved = [{"value": "cold", "label": "Gone cold", "flags": {"requires_close_reason": True}}, {"value": "poc_done", "label": "POC Done", "flags": {"requires_value": True}}, {"value": "closed_won", "label": "Won"}]
    rules = {option["value"]: option for option in migration.with_note_flags(saved)}
    assert rules["cold"] == {"value": "cold", "label": "Gone cold", "flags": {"requires_close_reason": True, "needs_note": True}}  # What it chose stays.
    assert rules["poc_done"] == saved[1]
    assert rules["closed_won"]["flags"] == {"needs_note": True}
    assert set(rules) == DEFAULT_STAGES | {"poc_done"}
    assert rules["reprospect"]["flags"] == {"needs_note": True}


async def test_a_stage_with_no_rule_asks_nothing(db_session):
    user = await make_user(db_session, role="ae")
    assert await stage_notes.check(db_session, user, "demo_done", None, TODAY) is None


async def test_a_move_cant_be_saved_without_its_note(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    with pytest.raises(ValidationError, match="needs a note"):
        await move(db_session, user, deal, stage="cold", reason="timing")
    assert (await fresh(db_session, deal)).stage == "demo_done"
    assert await notes_on(db_session, deal) == []


async def test_a_move_keeps_its_note_and_the_close_reason_comes_from_it(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    until = TODAY + timedelta(days=60)
    await move(db_session, user, deal, stage="closed_lost", stage_note=note(reason_category="lost_to_competitor", competitor="GuideCX", keep_watching="until", watch_until=until, reengage_trigger="If they drop GuideCX"))
    found = await fresh(db_session, deal)
    assert found.stage == "closed_lost" and found.qualification["close_reason"] == "lost_to_competitor" and found.qualification["close_reason_detail"] == TEXT
    assert (found.keep_watching, found.watch_until) == ("until", until)
    saved = (await notes_on(db_session, deal))[0]
    assert (saved.from_stage, saved.to_stage, saved.author_id, saved.note, saved.reason_category, saved.competitor, saved.keep_watching, saved.watch_until, saved.reengage_trigger, saved.transcript_status) == (
        "demo_done", "closed_lost", user, TEXT, "lost_to_competitor", "GuideCX", "until", until, "If they drop GuideCX", None,
    )  # fmt: skip


async def test_a_win_needs_no_close_reason_of_its_own(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    await move(db_session, user, deal, stage="closed_won", stage_note=note(reason_category="deal_won"))
    found = await fresh(db_session, deal)
    assert found.stage == "closed_won" and (found.qualification or {}).get("close_reason") is None
    assert (await notes_on(db_session, deal))[0].reason_category == "deal_won"


async def test_a_stage_outside_the_close_stages_keeps_the_reason_on_the_note_only(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    await move(db_session, user, deal, stage="nurture", stage_note=note())
    assert not ((await fresh(db_session, deal)).qualification or {}).get("close_reason")
    assert (await notes_on(db_session, deal))[0].reason_category == "timing"


async def test_zippy_is_exempt_and_the_history_says_so(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    await move(db_session, user, deal, stage="cold", reason="timing", via="zippy")
    assert (await fresh(db_session, deal)).stage == "cold"
    assert await notes_on(db_session, deal) == []
    history = await db_session.scalar(select(StageHistoryRecord).where(StageHistoryRecord.deal_id == deal, StageHistoryRecord.to_stage == "cold"))
    assert history.source == "zippy"


async def test_an_admin_can_change_which_stages_need_one(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    rows = await picklists.options(db_session, ENTITY, "stage_rules")
    changed = [option.model_copy(update={"flags": {**option.flags, "needs_note": option.value == "poc_done"}}) for option in rows]
    await db_session.execute(text("INSERT INTO picklists (entity, field, options) VALUES (:entity, 'stage_rules', CAST(:options AS jsonb)) ON CONFLICT (entity, field) DO UPDATE SET options = excluded.options"), {"entity": ENTITY, "options": json.dumps([option.model_dump() for option in changed])})
    await db_session.flush()
    assert await stage_notes.stages_needing_note(db_session) == {"poc_done"}
    with pytest.raises(ValidationError, match="needs a note"):
        await move(db_session, user, deal, stage="poc_done")
    await move(db_session, user, deal, stage="cold", reason="timing")  # No longer asked, though the close reason still is.
    assert (await fresh(db_session, deal)).stage == "cold"


async def test_a_bulk_move_needs_one_note_and_every_deal_gets_it(db_session):
    user = await make_user(db_session, role="admin")
    _, first = await deal_at(db_session, "one.com")
    _, second = await deal_at(db_session, "two.com")
    caller = SimpleNamespace(id=user, name="Rep", email="rep@beacon.li", role="admin", is_admin=True)
    with pytest.raises(ValidationError, match="needs a note"):
        await classic.bulk_update_deals(classic.BulkDealUpdate(deal_ids=[first, second], stage="cold", reason="timing"), db_session, caller, MagicMock())
    assert (await fresh(db_session, first)).stage == "demo_done"
    await classic.bulk_update_deals(classic.BulkDealUpdate(deal_ids=[first, second], stage="cold", stage_note=note(keep_watching="no")), db_session, caller, MagicMock())
    for deal in (first, second):
        found = await fresh(db_session, deal)
        assert (found.stage, found.keep_watching, found.qualification["close_reason"]) == ("cold", "no", "timing")
        assert (await notes_on(db_session, deal))[0].note == TEXT


async def test_editing_the_stage_on_the_deal_needs_a_note_too(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    caller = SimpleNamespace(id=user, name="Rep", email="rep@beacon.li", role="admin", is_admin=True)
    from app.models.deal import DealUpdate

    with pytest.raises(ValidationError, match="needs a note"):
        await classic.update_deal(deal, DealUpdate(stage="cold", reason="timing"), db_session, caller, MagicMock())
    with pytest.raises(ValidationError, match="isn't right"):
        await classic.update_deal(deal, DealUpdate(stage="cold", stage_note={"keep_watching": "perhaps"}), db_session, caller, MagicMock())
    await classic.update_deal(deal, DealUpdate(stage="cold", stage_note=note().model_dump(mode="json")), db_session, caller, MagicMock())
    assert (await fresh(db_session, deal)).stage == "cold"
    assert len(await notes_on(db_session, deal)) == 1


async def test_a_spoken_note_is_kept_written_out_and_shares_one_recording_across_a_bulk_move(db_session, no_transcription_queue):
    from app.api.v1.endpoints.sourcing import stage_note_audio

    user = await make_user(db_session, role="admin")
    caller = SimpleNamespace(id=user, name="Rep", email="rep@beacon.li", role="admin", is_admin=True)
    uploaded = await stage_note_audio(db_session, caller, UploadFile(io.BytesIO(b"sound"), filename="note.webm", headers={"content-type": "audio/webm"}))
    audio_id = uploaded["audio_id"]
    _, first = await deal_at(db_session, "one.com")
    _, second = await deal_at(db_session, "two.com")
    await classic.bulk_update_deals(classic.BulkDealUpdate(deal_ids=[first, second], stage="cold", stage_note=note(note=None, audio_id=audio_id)), db_session, caller, MagicMock())
    assert no_transcription_queue == [str(audio_id)]
    saved = (await notes_on(db_session, first))[0]
    assert (saved.note, saved.transcript_status, saved.audio_id) == (None, "pending", audio_id)

    assert await stage_notes.finish_transcript(db_session, audio_id, "  They chose to wait until next year.  ", None) == 2
    for deal in (first, second):
        saved = (await notes_on(db_session, deal))[0]
        assert (saved.note, saved.transcript_status, saved.audio_id) == ("They chose to wait until next year.", "done", audio_id)
    assert await stage_notes.audio_of(db_session, saved.id) == ("audio/webm", b"sound")


async def test_a_transcript_that_fails_keeps_the_recording_and_says_so(db_session):
    user = await make_user(db_session, role="admin")
    audio = CommentAudioRecord(content_type="audio/webm", size_bytes=3, data=b"abc", uploaded_by_id=user, created_at=NOW)
    db_session.add(audio)
    await db_session.flush()
    _, deal = await deal_at(db_session)
    await move(db_session, user, deal, stage="cold", stage_note=note(audio_id=audio.id))
    saved = (await notes_on(db_session, deal))[0]
    assert saved.note == TEXT and saved.transcript_status == "pending"
    await stage_notes.finish_transcript(db_session, audio.id, None, "Transcription isn't set up here.")
    saved = (await notes_on(db_session, deal))[0]
    assert (saved.note, saved.transcript_status, saved.transcript_error, saved.audio_id) == (TEXT, "failed", "Transcription isn't set up here.", audio.id)


async def test_typed_words_stay_beside_a_transcript_and_a_lost_one_gives_up(db_session):
    user = await make_user(db_session, role="admin")
    audio = CommentAudioRecord(content_type="audio/webm", size_bytes=3, data=b"abc", uploaded_by_id=user, created_at=NOW)
    db_session.add(audio)
    await db_session.flush()
    _, deal = await deal_at(db_session)
    await move(db_session, user, deal, stage="cold", stage_note=note(audio_id=audio.id))
    await stage_notes.fail_stale_transcripts(db_session, datetime.utcnow() + timedelta(minutes=30))
    assert (await notes_on(db_session, deal))[0].transcript_status == "pending"
    await stage_notes.finish_transcript(db_session, audio.id, "And spoken.", None)
    assert (await notes_on(db_session, deal))[0].note == f"{TEXT}\n\nAnd spoken."

    _, other = await deal_at(db_session, "other.com")
    await move(db_session, user, other, stage="cold", stage_note=note(audio_id=audio.id))
    await stage_notes.fail_stale_transcripts(db_session, datetime.utcnow() + timedelta(hours=3))
    assert (await notes_on(db_session, other))[0].transcript_status == "failed"


@pytest.mark.parametrize(
    ("keep", "until", "watching"),
    [("yes", None, True), (None, None, True), ("no", None, False), ("until", TODAY, True), ("until", TODAY + timedelta(days=1), True), ("until", TODAY - timedelta(days=1), False)],
)
def test_who_is_watched(keep, until, watching):
    assert is_watching(keep, until, TODAY) is watching


async def watch_of(session, domain: str = "acme.com") -> IntentWatchRecord | None:
    return await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == domain).execution_options(populate_existing=True))


async def test_no_takes_a_deal_off_the_watchlist_and_clears_its_alert_until_someone_changes_it(api, db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session, "acme.com", "cold", high_intent=True, high_intent_payload={"title": "New VP"})
    db_session.add(IntentAlertRecord(idempotency_key="a", domain="acme.com", deal_id=deal, title="New VP", status="open", triggers=[], payload={}, created_at=NOW))
    await db_session.flush()
    await watchlist.reconcile(db_session, NOW)
    assert await watch_of(db_session) is not None

    await db_session.execute(text("UPDATE deals SET keep_watching = 'no' WHERE id = :id"), {"id": deal})
    await watchlist.reconcile(db_session, NOW)
    assert await watch_of(db_session) is None
    assert (await fresh(db_session, deal)).high_intent is False
    alert = await db_session.scalar(select(IntentAlertRecord).where(IntentAlertRecord.deal_id == deal).execution_options(populate_existing=True))
    assert (alert.status, alert.resolved_note) == ("resolved", "Marked not to watch")

    await db_session.commit()
    headers = bearer(token_for(user, role="admin"))
    changed = await api.put(f"/api/v2/deals/{deal}/watching", json={"keep_watching": "yes"}, headers=headers)
    assert changed.status_code == 200 and changed.json()["keep_watching"] == "yes"
    await watchlist.reconcile(db_session, NOW)
    assert await watch_of(db_session) is not None


async def test_until_a_date_stops_after_that_day(db_session):
    _, deal = await deal_at(db_session, "acme.com", "cold", keep_watching="until", watch_until=TODAY + timedelta(days=5))
    await watchlist.reconcile(db_session, NOW)
    assert await watch_of(db_session) is not None
    assert deal
    await watchlist.reconcile(db_session, NOW + timedelta(days=4))
    assert await watch_of(db_session) is not None
    await watchlist.reconcile(db_session, NOW + timedelta(days=6))
    assert await watch_of(db_session) is None


async def test_moving_back_into_active_work_watches_it_again(db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session, "acme.com", "cold", keep_watching="no")
    await move(db_session, user, deal, stage="nurture", stage_note=note(keep_watching="no"))
    assert (await fresh(db_session, deal)).keep_watching == "no"
    await move(db_session, user, deal, stage="demo_done")
    found = await fresh(db_session, deal)
    assert (found.keep_watching, found.watch_until) == ("yes", None)


async def test_no_alert_lands_on_a_deal_nobody_wants_watched_whatever_comes_back(db_session):
    _, deal = await deal_at(db_session, "acme.com", "cold", keep_watching="no")
    _, past = await deal_at(db_session, "past.com", "cold", keep_watching="until", watch_until=TODAY - timedelta(days=1))
    _, fine = await deal_at(db_session, "fine.com", "cold")
    run = StudioRunRecord(job_slot="intent.tracking", status="running", is_test=False, queued_at=NOW, counts={}, skipped=[])
    event = lambda domain, deal_id: {"event": "intent.high_trigger", "idempotency_key": f"high:{domain}", "domain": domain, "deal_id": str(deal_id), "intent_score": 9, "triggers": [], "alert": {"title": "New VP", "kind": "buying_signal"}}  # noqa: E731
    tally = await results.apply(db_session, run, {"events": [event("acme.com", deal), event("past.com", past), event("fine.com", fine)]}, NOW)
    assert tally["high_intent_alerts"] == 1
    assert (await fresh(db_session, fine)).high_intent is True
    assert (await fresh(db_session, deal)).high_intent is False
    assert (await fresh(db_session, past)).high_intent is False


async def test_a_check_is_refused_on_a_deal_nobody_wants_watched(api, db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session, "acme.com", "cold", keep_watching="no")
    await db_session.commit()
    response = await api.post("/api/v2/intent/check", json={"deal_id": str(deal)}, headers=bearer(token_for(user, role="admin")))
    assert response.status_code == 409 and "not to watch" in response.text


async def test_agents_get_the_latest_five_notes(db_session):
    from gtm.modules.intent import payload

    user = await make_user(db_session, role="admin")
    company, deal = await deal_at(db_session, "acme.com", "cold")
    await watchlist.reconcile(db_session, NOW)
    for index in range(7):
        stage_notes.add(db_session, deal, "cold", "nurture", user, note(note=f"Round {index} of talking to them went nowhere.", reengage_trigger="New VP of PS", keep_watching="until", watch_until=TODAY + timedelta(days=9)), NOW + timedelta(minutes=index))
    await db_session.flush()
    expected = await stage_notes.for_agents(db_session, {company})
    assert len(expected[company]) == 5 and expected[company][0]["note"].startswith("Round 6")
    assert set(expected[company][0]) >= {"to_stage", "date", "reason_category", "note", "keep_watching", "reengage_trigger"}
    assert (expected[company][0]["to_stage"], expected[company][0]["keep_watching"], expected[company][0]["reengage_trigger"]) == ("nurture", "until", "New VP of PS")

    assert (await past_context.build(db_session, {company}))[company]["stage_notes"] == expected[company]
    watch = await watch_of(db_session)
    run = StudioRunRecord(job_slot="intent.tracking", status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "scan", "watch_ids": [str(watch.id)]})
    item = json.loads((await payload.build(db_session, run, NOW))["data"])["items"][0]
    assert item["stage_notes"] == json.loads(json.dumps(expected[company]))


async def test_the_deal_page_shows_every_note_and_the_card_the_latest(api, db_session):
    user = await make_user(db_session, role="admin", name="Ada Admin")
    _, deal = await deal_at(db_session)
    await move(db_session, user, deal, stage="cold", stage_note=note())
    await move(db_session, user, deal, stage="nurture", stage_note=note(note="Now on a slower drip while the budget is decided.", reengage_trigger="Budget signed"))
    await db_session.commit()
    headers = bearer(token_for(user, role="admin"))
    listed = (await api.get(f"/api/v2/deals/{deal}/stage-notes", headers=headers)).json()
    assert [row["to_stage"] for row in listed] == ["nurture", "cold"]
    assert (listed[0]["from_stage"], listed[0]["author"]["name"], listed[0]["reengage_trigger"], listed[0]["has_audio"]) == ("cold", "Ada Admin", "Budget signed", False)
    detail = (await api.get(f"/api/v2/deals/{deal}", headers=headers)).json()
    assert detail["latest_note"]["note"].startswith("Now on a slower drip") and detail["latest_note"]["author"] == "Ada Admin"
    board = (await api.get("/api/v2/deals", headers=headers)).json()
    assert next(item for item in board["items"] if item["id"] == str(deal))["latest_note"]["to_stage"] == "nurture"
    assert (await api.get(f"/api/v2/deals/stage-notes/{listed[0]['id']}/audio", headers=headers)).status_code == 404


async def test_changing_watching_is_checked(api, db_session):
    user = await make_user(db_session, role="admin")
    _, deal = await deal_at(db_session)
    await db_session.commit()
    headers = bearer(token_for(user, role="admin"))
    assert (await api.put(f"/api/v2/deals/{deal}/watching", json={"keep_watching": "until"}, headers=headers)).status_code == 422
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    assert (await api.put(f"/api/v2/deals/{deal}/watching", json={"keep_watching": "until", "watch_until": yesterday}, headers=headers)).status_code == 422
    later = (TODAY + timedelta(days=30)).isoformat()
    saved = await api.put(f"/api/v2/deals/{deal}/watching", json={"keep_watching": "until", "watch_until": later}, headers=headers)
    assert (saved.json()["keep_watching"], saved.json()["watch_until"]) == ("until", later)
    cleared = await api.put(f"/api/v2/deals/{deal}/watching", json={"keep_watching": "no", "watch_until": later}, headers=headers)
    assert (cleared.json()["keep_watching"], cleared.json()["watch_until"]) == ("no", None)
