"""Bell D5 in production shape: a SLOT-MADE (run with no sequence) TEST piece on a new-flow 'Community answers' channel rings the approver on Send for review and the publisher on the final Approve, through the REAL HTTP endpoints. Read only: nothing is posted, sent or paid."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from tests.gtm import studio_answers as fx
from tests.gtm import test_gtm_content_null_sequence_flow as nf
from tests.gtm.test_gtm_content_bell import _bells
from tests.gtm.test_gtm_content_sequence_agent import _marketer


async def _world(api, db_session, monkeypatch, channel):
    monkeypatch.setattr(nf, "CHANNEL", channel)
    run, _ = await nf._slot(api, db_session, monkeypatch)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    author, author_h = await _marketer(db_session)
    row = await nf.flag.channel_of(db_session, nf.flag.norm(channel))
    tpl = (row.setup or {}).get("template") or {}
    row.setup = {**row.setup, "template": {**tpl, "approver_ids": [str(raghav)]}}
    await db_session.flush()
    assert await agent.start_due(db_session, nf.DAY, nf.NOW) == 1
    from gtm.modules.sourcing.models import StudioRunRecord

    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.GOOD_V10), error=None, now=nf.NOW)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.title, piece.author_id, piece.owner_id = "TEST bell community handover", author, author
    publisher = await db_session.scalar(select(RunStep.user_id).where(RunStep.run_id == run.id, RunStep.kind == "publish"))
    await db_session.commit()
    return piece, author_h, raghav, raghav_h, publisher


async def test_a_slot_made_test_piece_on_community_answers_rings_approver_then_publisher_through_the_real_endpoints(api, db_session, monkeypatch):
    piece, author_h, raghav, raghav_h, publisher = await _world(api, db_session, monkeypatch, "Community answers")
    sent = await api.post(f"/api/v2/content-pieces/{piece.id}/submit", headers=author_h)
    assert sent.status_code == 200, sent.text
    mine = [(r.type, r.title) for r in await _bells(db_session, raghav)]
    approver_now = (await db_session.execute(text("SELECT approver_id FROM content_pieces WHERE id=:i"), {"i": str(piece.id)})).scalar()
    assert approver_now == raghav, f"approver on the piece is {approver_now}, expected {raghav}"
    assert mine == [("piece_to_review", "TEST bell community handover is waiting for your approval")]
    done = await api.post(f"/api/v2/content-pieces/{piece.id}/approve", headers=raghav_h)
    assert done.status_code == 200, done.text
    assert [(r.type, r.title) for r in await _bells(db_session, publisher)] == [("piece_approved_make_live", "TEST bell community handover is approved, make it live")]
