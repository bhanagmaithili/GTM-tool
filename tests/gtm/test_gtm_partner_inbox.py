"""The bell and Inbox page are the workspace's own, with a count of what waits in the other one (Partnerships batch 3, B6 and B7)."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, insert_row, make_user, token_for


async def _note(db, user, title: str, ws: str) -> str:
    return str(await insert_row(db, "notifications", user_id=user, type="reply_received", title=title, workspace=ws))


async def test_each_workspace_lists_its_own_alerts_and_counts_the_other_sides(api, db_session):
    me = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": me})
    sales = await _note(db_session, me, "A sales reply", "sales")
    partner = await _note(db_session, me, "A partner reply", "partner")
    headers = bearer(token_for(me, "ceo"))
    partner_headers = {**headers, workspace.HEADER: "partner"}

    in_sales = (await api.get("/api/v2/inbox?box=action", headers=headers)).json()
    in_partner = (await api.get("/api/v2/inbox?box=action", headers=partner_headers)).json()

    assert [i["id"] for i in in_sales["items"]] == [sales]
    assert [i["id"] for i in in_partner["items"]] == [partner]
    assert (in_sales["counts"]["action"], in_sales["counts"]["other_workspace"]) == (1, 1)
    assert (in_partner["counts"]["action"], in_partner["counts"]["other_workspace"]) == (1, 1)
    bell = (await api.get("/api/v2/inbox/counts", headers=partner_headers)).json()
    assert (bell["action"], bell["other_workspace"]) == (1, 1)


async def test_someone_with_only_sales_alerts_sees_no_other_count(api, db_session):
    me = await make_user(db_session, role="ae", name="Pravalika")
    await _note(db_session, me, "A sales reply", "sales")
    counts = (await api.get("/api/v2/inbox/counts", headers=bearer(token_for(me, "ae")))).json()
    assert (counts["action"], counts["other_workspace"]) == (1, 0)
