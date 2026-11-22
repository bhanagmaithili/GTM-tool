"""A started slot says what its run is really doing: Drafting while a real agent's draft is queued, Packaging while the package is, Needs attention with 'Not packaged: <reason>' when the package failed or was refused, Done only when it really is. The piece exists before the run is queued, so having a piece must not read as Done. The piece page door carries the same words, and Package again works for a refused (not only a failed) package. Studio is never called."""
from __future__ import annotations

import pytest

from gtm.modules.content_plan import lane, slots, write_myself
from gtm.modules.content_publish import service as publish
from gtm.modules.content_sequences import package_state
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_channel_slot_e2e import _channel_slot

REFUSED = "Approved. Not packaged: Pick the agent for this step first."


async def _started(db_session):
    owner, _, _, run = await _channel_slot(db_session)
    run.slot_state, run.agent_state = "to_plan", None
    await db_session.flush()
    now = utc_now_naive()
    await write_myself.write(db_session, run.id, owner, now.date(), now)  # a started slot that already has its piece, like a real draft that was queued
    await db_session.refresh(run)
    return run


@pytest.mark.parametrize(("state", "message", "expect_lane", "expect_note"), [
    ("queued", "Sent to the agent.", "drafting", lane.DRAFTING),
    ("package_queued", "Approved. The agent chosen on this channel is packaging it.", "packaging", lane.PACKAGING),
    ("package_failed", "The approved piece could not be packaged (Studio ran out of output). It is still approved.", "needs_attention", "Not packaged: The approved piece could not be packaged (Studio ran out of output). It is still approved."),
    ("drafted", REFUSED, "needs_attention", "Not packaged: Pick the agent for this step first."),
    ("drafted", "Drafted by the agent.", "done", None),
    ("packaged", "Packaged.", "done", None),
    ("failed", "The draft failed: Studio said no.", "needs_attention", "The draft failed: Studio said no."),
])
async def test_the_lane_follows_the_runs_real_state_even_though_the_piece_exists(db_session, state, message, expect_lane, expect_note):
    run = await _started(db_session)
    assert run.piece_id is not None
    run.agent_state, run.agent_message = state, message
    await db_session.flush()
    item = await slots.one(db_session, run.id)
    assert (item.lane, item.note) == (expect_lane, expect_note)
    assert package_state.not_packaged(run) is (expect_lane == "needs_attention" and state in ("package_failed", "drafted"))


async def test_the_piece_page_door_says_it_in_words_and_never_repeats_needs_attention(db_session):
    run = await _started(db_session)
    for state, message, expect in [("queued", "x", lane.DRAFTING), ("package_queued", "x", lane.PACKAGING), ("drafted", REFUSED, "Not packaged: Pick the agent for this step first."), ("waiting", "Not started: the agent is switched off.", "Not started: the agent is switched off."), ("needs_attention", "Studio's reason.", None), ("drafted", "Drafted.", None)]:
        run.agent_state, run.agent_message = state, message
        await db_session.flush()
        assert await publish.agent_note_of(db_session, run.piece_id) == expect, state


async def test_package_again_is_offered_and_works_for_a_refused_package_not_only_a_failed_one(api, db_session):
    from tests.gtm.test_gtm_content_package_again import _failed_package
    from tests.gtm.test_gtm_content_sequence_agent import BASE

    run, piece_id, mine, *_ = await _failed_package(api, db_session)
    from gtm.modules.content_sequences.models import ContentRunRecord

    row = await db_session.get(ContentRunRecord, __import__("uuid").UUID(run["id"]))
    row.agent_state, row.agent_message = "drafted", REFUSED  # the stage was refused before it started: no package, none in flight
    await db_session.flush()
    detail = (await api.get(f"/api/v2/content-pieces/{piece_id}", headers=mine)).json()
    assert detail["run_actions"]["can_package_again"] is True
    started = await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)
    assert started.status_code == 200 and started.json()["agent_state"] == "package_queued"
    again = (await api.get(f"/api/v2/content-pieces/{piece_id}", headers=mine)).json()
    assert not (again.get("run_actions") or {}).get("can_package_again")  # in flight: not offered twice
