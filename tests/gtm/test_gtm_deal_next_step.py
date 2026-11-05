"""Make it the next step (P0, 4 Nov): the deal note's next best action saved as the deal's next step, alone."""
from __future__ import annotations

import httpx
import pytest

from gtm.modules.dealcycle.models import DealStateRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

ACTION = "Ask Dana who else signs off before Tuesday's demo, and send the security pack they asked for on the call"


@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=True), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


async def test_saving_only_the_next_step_on_a_deal_with_a_note_works_and_gets_a_due_date(db_session, v1_api):
    ae = await make_user(db_session, role="ae", name="Bhavya")
    account = await make_account(db_session, name="ABBYY", domain="abbyy.example", assigned_to_id=ae)
    deal = await make_deal(db_session, account, name="ABBYY - Beacon", stage="demo_done", assigned_to_id=ae, value=100000)
    db_session.add(DealStateRecord(deal_id=deal, deal_note={"stands": "Demo done.", "next_action": ACTION}))
    await db_session.commit()
    answer = await v1_api.patch(f"/api/v1/deals/{deal}", json={"next_step": ACTION}, headers=bearer(token_for(ae, "ae")))
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["next_step"] == ACTION and body["next_step_due_at"]



async def test_make_it_the_next_step_works_on_a_deal_whose_qualification_an_old_read_left_as_an_array(db_session, v1_api, api):
    """Rakesh, 5 Nov: "internal error". The MEDDPICC score read .get on a qualification the old read writer had left as an array."""
    import json

    from sqlalchemy import text

    ae = await make_user(db_session, role="ae", name="Pravalika")
    account = await make_account(db_session, name="OneTrust", domain="onetrust.example", assigned_to_id=ae)
    deal = await make_deal(db_session, account, name="OneTrust - Beacon", stage="demo_done", assigned_to_id=ae)
    old = [None, {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {"notes": "Slow go-lives."}}}, {"meddpicc_evidence": {"key": "a"}}]
    await db_session.execute(text("UPDATE deals SET qualification = CAST(:q AS jsonb) WHERE id = :id"), {"q": json.dumps(old), "id": deal})
    await db_session.commit()
    answer = await v1_api.patch(f"/api/v1/deals/{deal}", json={"next_step": ACTION}, headers=bearer(token_for(ae, "ae")))
    assert answer.status_code == 200, answer.text
    assert answer.json()["next_step"] == ACTION
    stored = await db_session.scalar(text("SELECT qualification FROM deals WHERE id = :id"), {"id": deal})
    assert stored == old or (isinstance(stored, dict) and stored["meddpicc"] == {"identify_pain": 1})  # left alone, or healed whole
    v2 = await api.get(f"/api/v2/deals/{deal}", headers=bearer(token_for(ae, "ae")))
    assert v2.status_code == 200, v2.text
    assert [d["level"] for d in v2.json()["meddpicc"]["dimensions"] if d["key"] == "identify_pain"] == [1]
