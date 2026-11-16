"""The leak report reads and prints counts by cause; it writes nothing and shows no secret."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from gtm.tools import marketing_leak_report as tool
from tests.gtm.factories import make_account, make_user


async def _routing(db_session, approvers, members=()):
    from gtm.modules.intake.routing import DEFAULT_HOURS, RoutingRecord

    db_session.add(RoutingRecord(id=1, approver_ids=list(approvers), members=list(members), default_hours=dict(DEFAULT_HOURS), us_countries=["United States"], pickup_hours=4,
                                 escalate_hours=1, pickup_rule_on=False, last_pick={}))  # fmt: skip
    await db_session.flush()



async def test_the_report_counts_the_leak_by_cause_without_writing(db_session):
    now = utc_now_naive()
    sdr = await make_user(db_session, role="sdr")
    await make_account(db_session, name="Loose", lead_origin="marketing", marketing_added_at=now - timedelta(days=2))
    await make_account(db_session, name="Untouched", lead_origin="marketing", marketing_added_at=now - timedelta(days=2), sdr_id=sdr)
    await _routing(db_session, [sdr], [{"user_id": str(sdr), "rotation": True, "covers": "us"}])
    before = (await db_session.execute(text("SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM notifications)"))).one()

    out = await tool.report(db_session, 30)

    assert out["cohort"]["added"] == 2 and out["cohort"]["unassigned"] == 1 and out["cohort"]["assigned_untouched"] == 1
    assert out["routing"]["pickup_rule_on"] is False
    assert out["routing"]["rotation_members_by_territory"] == {"us": 1, "outside_us": 0}
    assert out["inbox"]["active_integration_keys"] == 0 and out["inbox"]["inbound_leads_by_status"] == {}
    assert set(out["automation"]["slots"]) == {"sourcing.qualify", "marketing.qualify", "marketing.location", "outreach drafter"}
    assert all(value is False for value in out["automation"]["switches"].values())
    assert before == (await db_session.execute(text("SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM notifications)"))).one()
    assert "key_hash" not in json.dumps(out) and "webhook" not in json.dumps(out)
