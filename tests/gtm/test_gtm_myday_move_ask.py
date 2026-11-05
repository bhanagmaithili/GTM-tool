"""My day asks an AE to move a deal whose demo was held while it's still in Demo scheduled (P1 "MEDDPICC nudges", Rakesh's
reading, 4 Nov): Move opens the usual stage move, MEDDPICC check and all."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


def ago(**delta) -> datetime:
    return datetime.now(UTC).replace(tzinfo=None) - timedelta(**delta)


async def _meeting(session, account, deal, *, at: datetime, status: str = "completed", internal: bool = False, ends: datetime | None = None) -> uuid.UUID:
    meeting_id = uuid.uuid4()
    await session.execute(
        text("INSERT INTO meetings (id, title, company_id, deal_id, scheduled_at, ends_at, status, meeting_type, is_internal, manually_linked, created_at, updated_at) "
             "VALUES (:id, 'Demo', :company, :deal, :at, :ends, :status, 'demo', :internal, false, :at, :at)"),
        {"id": meeting_id, "company": account, "deal": deal, "at": at, "ends": ends or at + timedelta(hours=1), "status": status, "internal": internal},
    )  # fmt: skip
    await session.commit()
    return meeting_id


async def _asks(api, user, role="ae") -> list[dict]:
    response = await api.get("/api/v2/deal-cycle/mine", headers=bearer(token_for(user, role)))
    assert response.status_code == 200
    return response.json()["to_move"]


async def test_a_held_demo_on_a_deal_still_in_demo_scheduled_asks_its_ae_to_move_it(api, db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Ada"), await make_user(db_session, role="sdr", name="Sam")
    account = await make_account(db_session, name="Acme", domain="acme.example", assigned_to_id=ae)
    deal = await make_deal(db_session, account, name="Acme - Beacon", stage="demo_scheduled", assigned_to_id=ae, sdr_id=sdr)
    await _meeting(db_session, account, deal, at=ago(days=3))
    latest = await _meeting(db_session, account, deal, at=ago(days=1))

    [ask] = await _asks(api, ae)
    assert ask["deal_id"] == str(deal) and ask["meeting_id"] == str(latest)
    assert (ask["stage"], ask["to_stage"]) == ("demo_scheduled", "demo_done") and ask["to_stage_label"]
    assert await _asks(api, sdr, "sdr") == []  # moving the stage is the AE's call


async def test_no_ask_without_a_held_ended_demo_or_once_the_deal_has_moved(api, db_session):
    ae = await make_user(db_session, role="ae", name="Ada")
    account = await make_account(db_session, name="Acme", domain="acme.example", assigned_to_id=ae)
    cases = {
        "No show": {"status": "no_show"},
        "Not logged": {"status": "scheduled"},
        "Internal": {"internal": True},
        "Still on": {"ends": ago(minutes=-30)},
    }
    for name, extra in cases.items():
        deal = await make_deal(db_session, account, name=name, stage="demo_scheduled", assigned_to_id=ae)
        await _meeting(db_session, account, deal, at=ago(minutes=30), **extra)
    moved = await make_deal(db_session, account, name="Moved", stage="demo_done", assigned_to_id=ae)
    await _meeting(db_session, account, moved, at=ago(days=1))
    await make_deal(db_session, account, name="No meeting", stage="demo_scheduled", assigned_to_id=ae)

    assert await _asks(api, ae) == []
