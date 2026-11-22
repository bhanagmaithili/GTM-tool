"""A new-flow piece whose package failed shows the reason on its page and offers Package again, whatever else is true of its run (Pillar piece, run 74fcd51c, 22 Nov 2026: the run said "The approved piece could not be packaged (Not sent to Studio: missing
expected_page_url...)" but the page showed nothing and no Package again, while the Blog piece showed both).

The note and the button used to be hidden by three things that have nothing to do with whether the package failed: a run not made from a started Plan slot (lane.of returns no note unless slot_state is 'triggered'), a channel whose CURRENT agent plan has no
packager (posted_by_hand) even though a package was really tried, and the two readers finding the run in different ways."""
from __future__ import annotations

import pytest

from gtm.modules.content_publish import service as publish
from gtm.modules.content_sequences import package_state, piece_run_actions
from gtm.modules.content_sequences.run_seq import seq_of
from gtm.modules.marketing_plan import agent_defaults
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_posted_by_hand_package import _approved

FAILED = "The approved piece could not be packaged (Not sent to Studio: missing expected_page_url; payload_spec). It is still approved and ready to post by hand."
REASON = f"Not packaged: {FAILED}"


async def _failed(session, channel="Pillar pages"):
    run, piece = await _approved(session, channel)
    run.agent_state, run.agent_message, run.package = "package_failed", FAILED, None
    await session.flush()
    return run, piece


async def _actions(session, run, piece):
    owner = await make_user(session, role="admin", name="Admin")
    from gtm.platform.auth import Actor

    admin = Actor(user_id=owner, email="a@beacon.li", name="Admin", role="admin")
    seq = await seq_of(session, run)
    return seq, await piece_run_actions.block(session, admin, piece, run)


async def test_a_failed_package_on_a_started_slot_shows_its_reason_and_package_again(db_session):
    """The Blog piece's case, which worked: the baseline."""
    run, piece = await _failed(db_session)
    assert await publish.agent_note_of(db_session, piece.id) == REASON
    _seq, actions = await _actions(db_session, run, piece)
    assert actions is not None and actions.can_package_again is True


async def test_a_run_that_was_not_made_from_a_started_slot_still_shows_the_reason(db_session):
    run, piece = await _failed(db_session)
    run.slot_state = None  # made by the runner: "NULL for every run made by the runner"
    await db_session.flush()
    assert await publish.agent_note_of(db_session, piece.id) == REASON


@pytest.mark.parametrize("slot_state", ["to_plan", "in_queue"])
async def test_a_run_whose_slot_was_put_back_still_shows_the_reason(db_session, slot_state):
    run, piece = await _failed(db_session)
    run.slot_state = slot_state
    await db_session.flush()
    assert await publish.agent_note_of(db_session, piece.id) == REASON


async def test_a_package_that_was_really_tried_is_never_hidden_as_posted_by_hand(db_session):
    """The channel's CURRENT plan has no packager (someone emptied it, or the table keys it differently), but the run did try to package: the failure is said and retryable."""
    run, piece = await _failed(db_session)
    await agent_defaults._write(db_session, {"Pillar pages": {"research": None, "draft": "longform", "checker": "checker", "package": None}})  # a saved plan with no packager
    assert await package_state.posted_by_hand(db_session, piece.channel) is True  # what the channel says today
    assert await package_state.posted_by_hand(db_session, piece.channel, run) is False  # what THIS run did
    assert await publish.agent_note_of(db_session, piece.id) == REASON
    _seq, actions = await _actions(db_session, run, piece)
    assert actions is not None and actions.can_package_again is True


async def test_a_posted_by_hand_channel_with_no_package_attempt_still_says_nothing(db_session):
    """Unchanged: a channel with no packager and a run that never tried to package says nothing."""
    run, piece = await _approved(db_session, "YouTube")
    assert await publish.agent_note_of(db_session, piece.id) is None
    _seq, actions = await _actions(db_session, run, piece)
    assert actions is None or actions.can_package_again is False
