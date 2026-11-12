"""A partner deal in a closed or parked stage is never scanned or nudged: the deal cycle reads those stages from the partner stage settings (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.dealcycle import closed, meetings
from gtm.modules.dealcycle.vocabulary import BOOKED, CLOSED
from tests.gtm.test_gtm_deal_cycle import NOW, meeting, run_of, scene


async def test_closed_stages_come_from_the_partner_settings(db_session):
    shut = set(await closed.closed_stages(db_session))
    assert {"p_lost", "p_dormant", "p_not_a_fit", "p_on_hold"} <= shut and set(CLOSED) <= shut
    assert not shut & {"p_identified", "p_pilot_live", "p_signed", "p_active", "demo_scheduled"}
    stages = [{"id": "p_identified", "label": "Identified", "group": "active"}, {"id": "p_parked_for_now", "label": "Parked", "group": "closed"}, {"id": "p_lapsed", "label": "Lapsed", "group": "inactive"}]
    await db_session.execute(text("UPDATE workspace_settings SET partner_stage_settings = CAST(:s AS json) WHERE id = 1"), {"s": __import__("json").dumps(stages)})
    shut = set(await closed.closed_stages(db_session))
    assert {"p_parked_for_now", "p_lapsed"} <= shut and "p_identified" not in shut  # an admin's own closed stage counts too


@pytest.mark.parametrize("stage", ["p_lost", "p_dormant", "p_not_a_fit", "p_on_hold"])
async def test_a_partner_deal_that_closes_is_not_asked_for_a_brief_again(db_session, stage):
    _, _, _, deal = await scene(db_session)
    await meeting(db_session, deal, when=NOW + timedelta(days=4))
    await meetings.scan_booked(db_session, NOW)
    (await run_of(db_session, BOOKED)).status = "no_result"
    deal.stage = stage
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=6)))["briefs"] == 0
    deal.stage = "p_pilot_live"
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=6)))["briefs"] == 1  # the same deal, active: asked again


def test_the_meetings_list_does_not_expect_a_brief_on_a_closed_partner_deal():
    assert {"closed_won", "p_lost", "p_dormant", "p_not_a_fit", "p_on_hold"} <= set(closed.BUILT_IN_CLOSED) and "p_pilot_live" not in closed.BUILT_IN_CLOSED
