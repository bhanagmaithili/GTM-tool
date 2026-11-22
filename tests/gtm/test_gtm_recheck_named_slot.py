"""Re-check through a NAMED agent slot (marketing.agent.checker-short-formats): the 'Checking now' lock, the ten-minute unlock and the History note see it exactly as they see a run on the old pipeline slot (C7). Studio is never called."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content_sequences import recheck
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_content_recheck import PIECES, _detail, _edited, _rechecks

NAMED = "marketing.agent.checker-short-formats"


async def _on_named_slot(api, db_session):
    mine, _, pid, row = await _edited(api, db_session)
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=mine)).status_code == 200
    run = (await _rechecks(db_session))[0]
    run.job_slot = NAMED  # the channel's checker step names the short-formats Checker: its run sits on that agent's own slot
    await db_session.flush()
    return mine, pid, row, run


async def test_a_recheck_on_the_named_slot_counts_as_running_and_the_panel_says_checking(api, db_session):
    mine, pid, row, run = await _on_named_slot(api, db_session)
    assert await recheck.running(db_session, row, run.queued_at) is True
    seen = await _detail(api, mine, pid)
    assert (seen["rechecking"], seen["can_recheck"]) == (True, False)
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=mine)).status_code != 200 and len(await _rechecks(db_session)) == 1  # the same text is never queued twice


async def test_a_named_slot_recheck_with_no_callback_unlocks_after_ten_minutes_and_says_so_once(api, db_session):
    mine, pid, row, run = await _on_named_slot(api, db_session)
    run.queued_at = run.queued_at - recheck.GIVE_UP - recheck.GIVE_UP.__class__(minutes=1)
    await db_session.flush()
    lapsed = await _detail(api, mine, pid)
    assert (lapsed["rechecking"], lapsed["can_recheck"], lapsed["recheck_note"]) == (False, True, recheck.TIMED_OUT)
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=mine)).status_code == 200  # a person tries again
    again = await _detail(api, mine, pid)
    assert sum(1 for e in again["events"] if (e["body"] or "").startswith("Re-check: the check did not answer")) == 1
    kept = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == NAMED))).one()
    assert kept.request["timed_out"] is True and (await db_session.scalars(select(Event).where(Event.piece_id == row.id))).first() is not None


async def test_the_recheck_piece_carries_title_and_body_that_the_v2_checker_input_reads(api, db_session):
    _, _, _, row = await _edited(api, db_session)
    piece = recheck.piece_input(row)
    assert piece["body"] == row.body and "title" in piece  # v2_inputs maps body to the contract's piece.body_md; nothing else is sent under piece
