"""London gaps: marketing sets the passes in the package, the vendor Order document kind, and nothing else widened. Sends nothing."""
from __future__ import annotations

from datetime import datetime

import pytest

from gtm.modules.events import documents, stages
from gtm.modules.events import vocabulary as v
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_events_accounts import make_event, who
from tests.gtm.events_go import grant_go
from tests.gtm.test_gtm_events_foundation import NOW, actor_of, approved_finance, new_event

ROLES_THAT_MAY = ("marketing", "marketing_head", "admin", "sales_head")
ROLES_THAT_MAY_NOT = ("ae", "sdr")


async def test_marketing_and_admin_set_the_passes_included_and_nobody_else_can(api, db_session):
    event = await make_event(db_session)
    url = f"/api/v2/events/{event}/passes/included"
    for number, role in enumerate(ROLES_THAT_MAY, start=1):
        _, token = await who(db_session, role, f"P{role}")
        done = await api.put(url, json={"passes_included": number}, headers=token)
        assert done.status_code == 200, role
        assert done.json()["included"] == number and done.json()["can_set_included"] is True
    for role in ROLES_THAT_MAY_NOT:
        _, token = await who(db_session, role, f"Q{role}")
        assert (await api.put(url, json={"passes_included": 9}, headers=token)).status_code == 403, role
        read = (await api.get(f"/api/v2/events/{event}/passes", headers=token)).json()
        assert read["can_set_included"] is False and read["included"] == len(ROLES_THAT_MAY)  # reading is unchanged; the refused write changed nothing


async def test_marketing_still_cannot_decide_finance_or_set_the_approver_chain(api, db_session):
    for role in ("marketing", "marketing_head"):
        event = await make_event(db_session, name=f"Summit {role}")
        _, token = await who(db_session, role, f"M{role}")
        ask = await api.post(f"/api/v2/events/{event}/approvals", json={"kind": "finance", "amount_cents": 100, "currency": "USD"}, headers=token)
        assert ask.status_code == 201, role
        approval = ask.json()["approvals"][0]
        assert approval["can_decide"] is False
        decided = await api.post(f"/api/v2/events/approvals/{approval['id']}/decide", json={"decision": "approve"}, headers=token)
        assert decided.status_code == 403, (role, decided.text)
        assert (await api.put("/api/v2/events/config", json={"tasks_enabled": True}, headers=token)).status_code == 403
        assert (await api.put("/api/v2/events/config", json={"approval_chain": {"finance": [{"role": "marketing"}]}}, headers=token)).status_code == 403
        assert (await api.put("/api/v2/events/settings", json={"weekly_enabled": True}, headers=token)).status_code == 403
        assert (await api.put("/api/v2/events/settings/accounts", json={"unowned_alert_weeks": 4, "unconfirmed_meetings_days": 2, "task_escalation": {"marketing": [], "sales": []}, "pass_approvers": {"head_of_sales": [], "final": []}}, headers=token)).status_code == 403


async def test_an_order_is_a_document_kind_and_never_the_agreement(api, db_session):
    assert "order" in v.DOC_KINDS and v.DOC_KINDS[:5] == ("quote", "agreement", "insurance", "manual", "floorplan")
    admin_id, token = await who(db_session)
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id)
    await grant_go(db_session, event)
    for status in ("Qualified", "Quoted", "Approved"):
        await stages.move(db_session, event, status, admin_id, NOW)
    await approved_finance(db_session, event, admin)
    made = await api.post(f"/api/v2/events/{event.id}/documents", json={"kind": "order", "filename": "Order form.pdf", "url": "https://drive.example/order"}, headers=token)
    assert made.status_code == 201 and made.json()["kind"] == "order"
    assert await documents.has_agreement(db_session, event.id) is False
    assert await stages.confirmed_gate(db_session, event) == ["the agreement attached"]
    with pytest.raises(Unprocessable, match="agreement attached"):
        await stages.move(db_session, event, "Confirmed", admin_id, NOW)
    await documents.link(db_session, event.id, kind="agreement", filename="A.pdf", url="https://drive.example/a", drive_file_id=None, content_type=None, user_id=admin_id, by_name=None, now=NOW)
    assert await documents.has_agreement(db_session, event.id) is True
    with pytest.raises(Unprocessable, match="order"):
        await documents.link(db_session, event.id, kind="receipt", filename="R.pdf", url="https://drive.example/r", drive_file_id=None, content_type=None, user_id=admin_id, by_name=None, now=datetime(2026, 11, 15))


async def test_nothing_is_removed_or_gated_away_from_any_role(api, db_session):
    """Removed means moved: every role that could do these things before still can; no screen or tab was removed."""
    event = await make_event(db_session)
    _, rep = await who(db_session, "ae", "Ada")
    _, admin = await who(db_session, "admin", "Boss")
    _, marketing = await who(db_session, "marketing", "Mia")
    assert (await api.get(f"/api/v2/events/{event}/passes", headers=rep)).status_code == 200
    assert (await api.post(f"/api/v2/events/{event}/passes", json={"person": "Pia Park", "sponsored": True}, headers=rep)).status_code == 201  # reps still nominate
    assert (await api.put(f"/api/v2/events/{event}/passes/included", json={"passes_included": 2}, headers=admin)).status_code == 200  # admin still sets it
    assert (await api.get(f"/api/v2/events/{event}/detail", headers=marketing)).json()["can_edit"] is True
    kinds = (await api.post(f"/api/v2/events/{event}/documents", json={"kind": "quote", "filename": "Q.pdf", "url": "https://drive.example/q"}, headers=marketing)).json()["kind"]
    assert kinds == "quote"
