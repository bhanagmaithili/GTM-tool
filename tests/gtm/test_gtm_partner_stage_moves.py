"""Deal won is offered on Signed in the partner pipeline as on Closed won in Sales, and nowhere else (Partnerships build, 14 Nov 2026)."""
from __future__ import annotations

from datetime import date

import pytest

from gtm.modules.deals import stage_notes
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import make_user

TODAY = date(2026, 11, 14)
NOTE = "They signed the partner agreement today and the first joint account is named."


def _given(reason):
    return stage_notes.StageNoteIn(note=NOTE, reason_category=reason, keep_watching="yes")


@pytest.mark.parametrize("stage", ["closed_won", "p_signed"])
async def test_deal_won_is_accepted_at_a_won_stage(db_session, stage):
    user = await make_user(db_session)
    kept = await stage_notes.check(db_session, user, stage, _given("deal_won"), TODAY)
    assert kept is not None and kept.reason_category == "deal_won"


@pytest.mark.parametrize("stage", ["p_pilot_live", "p_active", "demo_done", "qualified_lead"])
async def test_deal_won_is_refused_anywhere_else(db_session, stage):
    user = await make_user(db_session)
    with pytest.raises(Unprocessable):
        await stage_notes.check(db_session, user, stage, _given("deal_won"), TODAY)
