"""X-11 leaves Sales My day and the tasks queue as they were: the same top-level fields, the same item fields, and no Marketing-only field leaks in."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_prospect, make_user, token_for

MARKETING_ONLY = {"source_kind", "source_id", "tag", "tag_label", "open_as", "open_id", "group", "counts", "tags", "team"}


async def _rows(api, db_session):
    me = await make_user(db_session, role="ae")
    prospect = await make_prospect(db_session, await make_account(db_session, name="Shape Co"), first_name="Ada", last_name="Quinn")
    now = utc_now_naive()
    await insert_row(db_session, "tasks", title="Call back", created_at=now, updated_at=now, due_at=now + timedelta(hours=1), assigned_to_id=me, entity_type="contact", entity_id=prospect)
    token = bearer(token_for(me, "ae"))
    queue = (await api.get("/api/v2/tasks/queue?tz=UTC", headers=token)).json()
    day = (await api.get("/api/v2/my-day?tz=UTC", headers=token)).json()
    return queue, day


async def test_the_tasks_queue_and_the_sales_my_day_have_no_marketing_fields(api, db_session):
    queue, day = await _rows(api, db_session)
    assert "items" in queue and "tasks" in day
    assert queue["items"] and all(MARKETING_ONLY.isdisjoint(row) for row in queue["items"] + day["tasks"])
    assert MARKETING_ONLY.isdisjoint(queue) and MARKETING_ONLY.isdisjoint(day)


async def test_the_shapes_are_the_same_as_on_main(api, db_session):
    queue, day = await _rows(api, db_session)
    assert set(queue["items"][0]) >= {"id", "title", "kind", "status", "due_at", "recommended_action", "record", "assignee"}
    assert set(day) >= {"tasks"}
