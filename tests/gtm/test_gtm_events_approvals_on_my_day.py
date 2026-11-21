"""An event approval waiting on someone shows on that person's My day and bell: only theirs, once, and not after it is answered. Decides and sends nothing."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.tasks.alert_rules import _approvals_on_the_bell
from gtm.modules.events import approval_mine, approvals, config
from gtm.modules.myday import marketing_items as items
from gtm.platform import workspace
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, actor_of, new_event
from tests.gtm.test_gtm_marketing_my_day import NOW_UTC


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


async def _scene(db_session, *, mode="sequence"):
    first, second = (
        await make_user(db_session, role="admin", name="Finance Person"),
        await make_user(db_session, role="ceo", name="Chief"),
    )
    bystander = await make_user(db_session, role="marketing", name="Bystander")
    await config.save(
        db_session,
        second,
        approval_chain={"finance": [{"user_id": str(first)}, {"user_id": str(second)}]},
        approval_mode={"finance": mode},
        tasks_enabled=None,
        now=NOW,
    )
    event = await new_event(db_session, second)
    asker = await actor_of(db_session, await make_user(db_session, role="marketing"), "marketing")
    row = await approvals.request(
        db_session,
        event,
        asker,
        kind="finance",
        amount_cents=10_000_000,
        currency="usd",
        description="Sponsorship",
        note=None,
        now=NOW,
    )
    await db_session.commit()
    return row, first, second, bystander, event


async def _my_day(db_session, user):
    return [i for i in await items.my_items(db_session, user, "UTC", NOW_UTC) if i.source_kind == "event_approval"]


async def _bell(db_session, user, space="marketing"):
    rows = await db_session.execute(
        text(
            "SELECT dedup_key, accepted_at FROM notifications WHERE user_id = :u AND type = 'approval_waiting' AND workspace = :w"
        ),
        {"u": user, "w": space},
    )
    return rows.all()


async def test_the_approver_sees_it_and_others_do_not(db_session):
    row, first, second, bystander, event = await _scene(db_session)
    mine = await _my_day(db_session, first)
    assert [(i.source_id, i.open_as, i.open_id, i.link) for i in mine] == [
        (str(row.id), "event", str(event.id), f"/approvals/{row.id}")
    ]
    assert "Finance approval" in mine[0].title and "USD 100,000" in mine[0].title
    assert await _my_day(db_session, second) == []  # a sequence: the second approver's turn comes after the first
    assert await _my_day(db_session, bystander) == []
    told, closed = await _approvals_on_the_bell(db_session)
    await db_session.commit()
    assert (told, closed) == (2, 0)
    assert (
        len(await _bell(db_session, first)) == 1
        and await _bell(db_session, second) == []
        and await _bell(db_session, bystander) == []
    )


async def test_the_bell_is_told_once_and_the_row_closes_when_it_moves_on(db_session):
    row, first, second, _, _ = await _scene(db_session)
    await _approvals_on_the_bell(db_session)
    assert await _approvals_on_the_bell(db_session) == (0, 0)  # no duplicate on the next run
    await approvals.decide(
        db_session, row.id, await actor_of(db_session, first), decision="approve", reason=None, now=NOW
    )
    await db_session.commit()
    told, closed = await _approvals_on_the_bell(db_session)
    await db_session.commit()
    assert (told, closed) == (2, 2)  # the first approver's row closes, the second approver is told
    assert all(accepted is not None for _, accepted in await _bell(db_session, first))
    assert [accepted for _, accepted in await _bell(db_session, second)] == [None]
    assert await _my_day(db_session, first) == [] and len(await _my_day(db_session, second)) == 1
    await approvals.decide(
        db_session, row.id, await actor_of(db_session, second, "ceo"), decision="approve", reason=None, now=NOW
    )
    await db_session.commit()
    assert await _approvals_on_the_bell(db_session) == (0, 2)
    assert await _my_day(db_session, second) == []
    assert await _approvals_on_the_bell(db_session) == (0, 0)


async def test_all_mode_tells_everyone_unanswered_and_a_withdrawn_request_leaves(db_session):
    row, first, second, _, _ = await _scene(db_session, mode="all")
    assert {u for u, *_ in await approval_mine.to_tell(db_session)} == {first, second}
    assert (await _approvals_on_the_bell(db_session))[0] == 4
    await approvals.withdraw(
        db_session, row.id, await actor_of(db_session, await make_user(db_session, role="ceo"), "ceo")
    )
    await db_session.commit()
    assert (await _approvals_on_the_bell(db_session)) == (0, 4)
    assert await _my_day(db_session, first) == []


async def test_a_request_that_comes_back_after_more_information_is_told_again(db_session):
    row, first, _, _, _ = await _scene(db_session)
    await _approvals_on_the_bell(db_session)
    await approvals.decide(
        db_session, row.id, await actor_of(db_session, first), decision="more_info", reason="Which vendor?", now=NOW
    )
    await db_session.commit()
    assert await _approvals_on_the_bell(db_session) == (0, 2)  # it waits on the asker now
    assert await _my_day(db_session, first) == []
    await approvals.answer_more_info(
        db_session,
        row.id,
        await actor_of(db_session, row.requested_by_id, "marketing"),
        note="Encore",
        now=NOW,
    )
    await db_session.commit()
    assert await _approvals_on_the_bell(db_session) == (2, 0)
    assert len(await _my_day(db_session, first)) == 1


async def test_it_reaches_the_marketing_bell_even_when_the_alert_rule_already_told_the_sales_bell(db_session):
    from app.services.notifications import create_notification
    from gtm.modules.alerts.catalog import BY_KEY
    from gtm.modules.inbox import service as inbox

    row, first, _, _, _ = await _scene(db_session)
    # What the alert rule's job wrote before: its own key, stamped with the workspace the job ran in (Sales), so a person looking at Marketing saw nothing.
    await create_notification(
        db_session,
        user_id=first,
        type="approval_waiting",
        title="Approval waiting",
        dedup_key=f"alert:approval_waiting:{row.id}:0",
        push=False,
        workspace="sales",
    )
    await db_session.commit()
    assert (await inbox.counts(db_session, first)).action == 0  # the session is on Marketing: nothing there yet
    assert await _approvals_on_the_bell(db_session) == (
        1,
        0,
    )  # the Sales row is not repeated; the Marketing one is made
    await db_session.commit()
    assert len(await _bell(db_session, first, "marketing")) == 1 and [
        k for k, _ in await _bell(db_session, first, "sales")
    ] == [f"alert:approval_waiting:{row.id}:0"]
    assert (await inbox.counts(db_session, first)).action == 1
    assert await _approvals_on_the_bell(db_session) == (0, 0)
    assert BY_KEY["approval_waiting"].push is False  # the rule itself is bell only now
