"""A step with no words of its own that the AI doesn't write (12 Nov): its draft used to sit empty with nothing said. Now the card says why,
and an empty draft is never approved."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from gtm.modules.outreach import actions, making
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences.schemas import StepIn
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach_sending import moment, new_step, reachable, scene, sessions_of, workspace_in_utc  # noqa: F401

_d = OutreachDraftRecord


async def _draft(session, enrollment) -> _d:
    return (await session.scalars(select(_d).where(_d.enrollment_id == enrollment.id).order_by(_d.step_index))).first()


async def test_a_step_with_no_words_and_no_ai_says_so_and_cannot_be_approved_empty(db_session):
    rep, _, enrollment = await scene(db_session, [StepIn(kind="email", ai_draft=False, thread_reply=False, subject="About {{company}}", goal="Say hello", ai_instructions="Mention their funding round")])
    # Saved with instructions for a writer and AI writing off: nothing ever writes it.
    draft = await _draft(db_session, enrollment)
    assert draft.body is None and draft.error == making.NO_WORDS
    with pytest.raises(Unprocessable, match="nothing to send yet"):
        await actions.approve(db_session, rep, draft.id, moment())


async def test_a_step_with_its_own_words_or_one_the_ai_writes_carries_no_such_note(db_session):
    _, _, own = await scene(db_session, [StepIn(kind="email", ai_draft=False, thread_reply=False, subject="About {{company}}", body="Hi {{first_name}}")])
    _, _, written = await scene(db_session, [new_step()])
    assert (await _draft(db_session, own)).error is None and (await _draft(db_session, own)).body
    assert (await _draft(db_session, written)).error is None
