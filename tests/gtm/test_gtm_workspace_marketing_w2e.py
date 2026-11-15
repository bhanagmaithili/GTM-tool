"""W2e: Marketing's My day and Tasks show Marketing's own work and never a Sales rep's tasks."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_user, token_for


async def _task(session, title, ws, who):
    now = utc_now_naive()
    company = await make_account(session, name=f"{title} Co")
    return await insert_row(session, "tasks", entity_type="company", entity_id=company, title=title, workspace=ws, assigned_to_id=who, created_at=now, updated_at=now, due_at=now)


async def test_marketing_tasks_queue_lists_only_marketing_tasks_and_sales_keeps_its_own(api, db_session):
    user = await make_user(db_session, role="marketing")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    await _task(db_session, "Plan webinar", "marketing", user)
    await _task(db_session, "Call the buyer", "sales", user)
    token = bearer(token_for(user, "marketing"))

    mine = await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers={**token, workspace.HEADER: "marketing"})
    assert mine.status_code == 200
    assert [t["title"] for t in mine.json()["items"]] == ["Plan webinar"]

    sales = await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=token)
    assert [t["title"] for t in sales.json()["items"]] == ["Call the buyer"]


async def test_the_pickup_numbers_are_zero_outside_marketing(api, db_session):
    user = await make_user(db_session, role="ae")
    answer = await api.get("/api/v2/my-day/pickup", headers=bearer(token_for(user, "ae")))
    assert answer.json() == {"waiting": 0, "overdue": 0}
