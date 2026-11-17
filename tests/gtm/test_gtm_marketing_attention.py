"""The Needs your attention card's feed: Control panel action items past their due date and approvals waiting more than two days; marketing head and admins only."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.marketing_plan.models import MotionRecord
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/marketing/attention"


async def _person(session, role, name=None):
    user = await make_user(session, role=role, **({"name": name} if name else {}))
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _task(session, owner, title, status="open", due=None, program="be-found", updated=None):
    now = utc_now_naive()
    tid = uuid.uuid4()
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, due_at, assigned_to_id, created_by_id, action_payload, program, approver_id, created_at, updated_at, workspace) "
        "VALUES (:id, 'marketing', :id, 'manual', :t, :s, 'medium', 'manual', :due, :o, :o, '{}'::jsonb, :p, :o, :n, :u, 'marketing')"),
        {"id": tid, "t": title, "s": status, "due": due, "o": owner, "p": program, "n": now, "u": updated or now})
    return str(tid)


async def _seed(session):
    head, head_h = await _person(session, "marketing_head", "Raghav Test")
    owner, _ = await _person(session, "marketing", "Asha Test")
    session.add(MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1))
    await session.flush()
    return head, head_h, owner


async def test_overdue_item_and_approval_over_two_days_are_listed_others_are_not(api, db_session):
    _, head_h, owner = await _seed(db_session)
    now = utc_now_naive()
    late = await _task(db_session, owner, "Late blog", due=now - timedelta(days=3))
    await _task(db_session, owner, "Not yet due", due=now + timedelta(days=3))
    await _task(db_session, owner, "Done long ago", status="completed", due=now - timedelta(days=9))
    await _task(db_session, owner, "Dismissed", status="dismissed", due=now - timedelta(days=9))
    noprog = await _task(db_session, owner, "No program, overdue", due=now - timedelta(days=3), program=None)
    old_wait = await _task(db_session, owner, "Old approval", status="needs_approval", due=now + timedelta(days=5), updated=now - timedelta(days=3))
    await _task(db_session, owner, "Fresh approval", status="needs_approval", updated=now - timedelta(days=1))
    body = (await api.get(URL, headers=head_h)).json()
    assert body["count"] == 3  # X-11: a task filed under no motion is overdue too (no program blind spot)
    by_id = {i["task_id"]: i for i in body["items"]}
    assert set(by_id) == {late, old_wait, noprog}
    assert by_id[noprog]["motion_key"] is None
    assert body["items"][0]["task_id"] == old_wait or body["items"][0]["days"] >= body["items"][1]["days"]  # longest-waiting first
    assert by_id[late]["reason"] == "overdue" and by_id[late]["motion_key"] == "be-found" and by_id[late]["days"] == 3
    assert by_id[late]["owner"]["name"] == "Asha Test"
    assert by_id[old_wait]["reason"] == "approval" and by_id[old_wait]["days"] == 3 and by_id[old_wait]["waiting_since"] is not None
    assert body["control_panel"] is False  # the head here holds no marketing_admin grant


async def test_a_approval_waiting_one_day_is_not_listed(api, db_session):
    _, head_h, owner = await _seed(db_session)
    await _task(db_session, owner, "Yesterday's approval", status="needs_approval", updated=utc_now_naive() - timedelta(days=1))
    assert (await api.get(URL, headers=head_h)).json() == {"count": 0, "items": [], "control_panel": False}


async def test_an_approval_waiting_exactly_two_days_and_a_bit_is_listed(api, db_session):
    _, head_h, owner = await _seed(db_session)
    await _task(db_session, owner, "Two days and a bit", status="needs_approval", updated=utc_now_naive() - timedelta(days=2, minutes=5))
    assert (await api.get(URL, headers=head_h)).json()["count"] == 1


async def test_a_done_item_is_not_listed(api, db_session):
    _, head_h, owner = await _seed(db_session)
    await _task(db_session, owner, "Finished", status="completed", due=utc_now_naive() - timedelta(days=5))
    assert (await api.get(URL, headers=head_h)).json()["count"] == 0


async def test_admins_see_it_and_everyone_else_is_refused(api, db_session):
    _, _, owner = await _seed(db_session)
    await _task(db_session, owner, "Late blog", due=utc_now_naive() - timedelta(days=3))
    _, admin_h = await _person(db_session, "admin")
    _, ceo_h = await _person(db_session, "ceo")
    assert (await api.get(URL, headers=admin_h)).json()["count"] == 1
    ceo = (await api.get(URL, headers=ceo_h)).json()
    assert ceo["count"] == 1 and ceo["control_panel"] is True
    for role in ("marketing", "ae", "sdr"):
        _, headers = await _person(db_session, role)
        assert (await api.get(URL, headers=headers)).status_code == 403, role


async def test_the_head_outside_the_marketing_workspace_is_refused(api, db_session):
    head, _, _ = await _seed(db_session)
    assert (await api.get(URL, headers=bearer(token_for(head, "marketing_head")))).status_code == 403


async def test_finance_is_refused_and_is_not_on_its_allow_list(api, db_session):
    from gtm.platform.finance_access import ALLOW_FINANCE

    assert not any("attention" in a.endpoint or "attention" in a.path for a in ALLOW_FINANCE)
    finance = await make_user(db_session, role="finance")
    assert (await api.get(URL, headers={**bearer(token_for(finance, "finance")), **MARKETING})).status_code == 403
