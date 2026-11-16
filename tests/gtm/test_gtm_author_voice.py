"""Author voice (B13-1) and the byline check (B13-5): a voice is samples and topics per person, changed by them or an admin, passed to the drafting agents as the additive key author_voice
(the byline person's for a founder post, else the author's; None when nothing is recorded); the byline check is read at view time and says what is wrong with a founder post's byline. Nothing is sent."""
from __future__ import annotations

import uuid
from datetime import datetime

from gtm.modules.author_voice import byline_check, service
from gtm.modules.author_voice.models import AuthorVoiceRecord
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import pipeline
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_client_facts import _marketer

URL = "/api/v2/author-voices"
VOICE = {"topics": ["hiring", " pricing ", ""], "samples": [{"title": "On hiring", "text": "We hire slowly."}], "notes": "Plain, short sentences."}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), workspace.HEADER: "marketing"}


async def _piece(session, **over) -> ContentPieceRecord:
    piece = ContentPieceRecord(id=uuid.uuid4(), kind="founder_post", title="Why we hire slowly", body="b", **over)
    session.add(piece)
    await session.flush()
    return piece


async def test_a_person_with_no_voice_reads_empty_and_saves_their_own_with_blank_topics_dropped(api, db_session):
    me, mine = await _marketer(db_session)
    empty = (await api.get(f"{URL}/{me}", headers=mine)).json()
    assert (empty["topics"], empty["samples"], empty["updated_at"]) == ([], [], None)
    saved = (await api.put(f"{URL}/{me}", headers=mine, json=VOICE)).json()
    assert saved["topics"] == ["hiring", "pricing"] and saved["samples"][0]["title"] == "On hiring" and saved["updated_at"]


async def test_only_the_person_or_an_admin_changes_a_voice_and_at_most_five_samples_are_kept(api, db_session):
    me, mine = await _marketer(db_session)
    other, theirs = await _marketer(db_session)
    _, admin = await _admin(db_session)
    assert (await api.put(f"{URL}/{me}", headers=theirs, json=VOICE)).status_code == 403
    assert (await api.put(f"{URL}/{me}", headers=admin, json=VOICE)).status_code == 200
    too_many = {**VOICE, "samples": [{"text": f"sample {i}"} for i in range(6)]}
    assert (await api.put(f"{URL}/{me}", headers=mine, json=too_many)).status_code == 422  # the schema refuses more than five


async def test_a_voice_is_for_the_marketing_team_only(api, db_session):
    seller = await make_user(db_session, role="ae")
    headers = {**bearer(token_for(seller, "ae")), workspace.HEADER: "marketing"}
    assert (await api.get(f"{URL}/{seller}", headers=headers)).status_code == 403


async def test_the_agent_gets_the_byline_persons_voice_for_a_founder_post_else_the_authors_and_none_when_nothing_is_recorded(db_session):
    founder, writer = await make_user(db_session, role="admin"), await make_user(db_session, role="admin")
    now = datetime(2026, 11, 17)
    db_session.add_all([AuthorVoiceRecord(user_id=founder, topics=["hiring"], samples=[{"title": "", "text": "We hire slowly.", "url": None}], notes="Plain.", updated_at=now)])
    await db_session.flush()
    for_founder = await _piece(db_session, byline_id=founder, author_id=writer)
    got = await pipeline.payload(db_session, for_founder, asset_type="founder_post", channel=None, program=None, theme="t", notes=None)
    assert got["author_voice"]["user_id"] == str(founder) and got["author_voice"]["samples"][0]["text"] == "We hire slowly."
    by_writer = await _piece(db_session, author_id=writer)
    assert (await pipeline.payload(db_session, by_writer, asset_type="post", channel=None, program=None, theme="t", notes=None))["author_voice"] is None
    assert "approved_facts" in got and "competitor_claims" in got  # every existing key is still there


async def test_the_byline_check_says_what_is_wrong_and_does_not_apply_to_other_kinds(db_session):
    founder = await make_user(db_session, role="admin")
    none = await byline_check.check(db_session, await _piece(db_session))
    assert not none.ok and [i.rule for i in none.issues] == ["no_byline"] and none.issues[0].blocking
    unvoiced = await byline_check.check(db_session, await _piece(db_session, byline_id=founder))
    assert unvoiced.ok and [(i.rule, i.blocking) for i in unvoiced.issues] == [("no_voice", False)]
    mismatched = await _piece(db_session, byline_id=founder, chain=[{"label": "Byline check", "role": "byline", "approver_id": str(uuid.uuid4())}], chain_step=0)
    assert "byline_step_mismatch" in [i.rule for i in (await byline_check.check(db_session, mismatched)).issues]
    other = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="t", body="b")
    db_session.add(other)
    await db_session.flush()
    assert (await byline_check.check(db_session, other)).applies is False


async def test_the_byline_check_endpoint_reads_a_piece(api, db_session):
    _, mine = await _marketer(db_session)
    piece = await _piece(db_session)
    await db_session.commit()
    got = (await api.get(f"/api/v2/content-pieces/{piece.id}/byline-check", headers=mine)).json()
    assert got["applies"] and not got["ok"] and got["issues"][0]["rule"] == "no_byline"
    assert (await api.get(f"/api/v2/content-pieces/{uuid.uuid4()}/byline-check", headers=mine)).status_code == 404
    assert service.MAX_SAMPLES == 5
