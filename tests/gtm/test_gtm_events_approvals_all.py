"""Event finance approvals, phase 1: the "all of" mode (every approver answers, any order), comments, and the roles that may ask or answer. Sends nothing."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.events import approvals, config
from gtm.modules.events.models import EventApprovalDecisionRecord
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_foundation import NOW, actor_of, approved_finance, new_event


async def setup_two(db_session, *, mode="all", kind="finance"):
    """Two named approvers (a finance person and the CEO), the chain saved as data, and an event with a marketing asker."""
    first, second = await make_user(db_session, role="admin", name="Finance Person"), await make_user(db_session, role="ceo", name="Chief")
    await config.save(db_session, second, approval_chain={kind: [{"user_id": str(first)}, {"user_id": str(second)}]}, approval_mode={kind: mode}, tasks_enabled=None, now=NOW)
    event = await new_event(db_session, second)
    asker = await actor_of(db_session, await make_user(db_session, role="marketing"), "marketing")
    row = await approvals.request(db_session, event, asker, kind=kind, amount_cents=3_350_000, currency="usd", description="Sponsorship", note=None, now=NOW)
    return row, await actor_of(db_session, first), await actor_of(db_session, second, "ceo"), asker


async def decisions(db_session, row):
    return list((await db_session.scalars(select(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.approval_id == row.id).order_by(EventApprovalDecisionRecord.decided_at))).all())


@pytest.mark.parametrize("first_goes_first", [True, False])
async def test_both_approvers_are_needed_in_any_order(db_session, first_goes_first):
    row, one, two, _ = await setup_two(db_session)
    assert (row.mode, row.step, len(row.chain)) == ("all", 0, 2)
    assert {str(u) for u in await approvals.current_approvers(db_session, row)} == {str(one.user_id), str(two.user_id)}
    early, late = (one, two) if first_goes_first else (two, one)
    assert approvals.may_decide(row, early, await decisions(db_session, row)) and approvals.may_decide(row, late, await decisions(db_session, row))
    await approvals.decide(db_session, row.id, early, decision="approve", reason=None, now=NOW)
    assert (row.status, row.step, row.outcome) == ("waiting", 1, None)  # one yes is not enough
    assert [str(u) for u in await approvals.current_approvers(db_session, row)] == [str(late.user_id)]
    assert approvals.may_decide(row, early, await decisions(db_session, row)) is False
    await approvals.decide(db_session, row.id, late, decision="go", reason=None, now=NOW)
    assert (row.status, row.step, row.outcome) == ("approved", 2, "go")  # the outcome is the last positive word
    assert await approvals.current_approvers(db_session, row) == []


async def test_one_no_ends_it_at_once(db_session):
    row, one, two, _ = await setup_two(db_session)
    await approvals.decide(db_session, row.id, one, decision="approve", reason=None, now=NOW)
    await approvals.decide(db_session, row.id, two, decision="reject", reason="Over budget", now=NOW)
    assert (row.status, row.outcome) == ("rejected", "reject")
    with pytest.raises(Unprocessable):
        await approvals.decide(db_session, row.id, one, decision="approve", reason=None, now=NOW)


async def test_more_info_pauses_it_and_the_answer_keeps_the_earlier_yes(db_session):
    row, one, two, asker = await setup_two(db_session)
    await approvals.decide(db_session, row.id, one, decision="approve", reason=None, now=NOW)
    await approvals.decide(db_session, row.id, two, decision="more_info", reason="Which vendor?", now=NOW)
    assert row.status == "more_info" and await approvals.current_approvers(db_session, row) == []
    await approvals.answer_more_info(db_session, row.id, asker, note="The organiser", now=NOW)
    assert (row.status, row.step) == ("waiting", 1)
    assert [str(u) for u in await approvals.current_approvers(db_session, row)] == [str(two.user_id)]  # the earlier yes still counts
    await approvals.decide(db_session, row.id, two, decision="approve", reason=None, now=NOW)  # asking for more information did not use up their answer
    assert row.status == "approved"


async def test_a_person_cannot_satisfy_two_steps_or_decide_twice(db_session):
    both = await make_user(db_session, role="admin")
    other = await make_user(db_session, role="ceo")
    await config.save(db_session, both, approval_chain={"finance": [{"user_id": str(both)}, {"role": "admin"}, {"user_id": str(other)}]}, approval_mode={"finance": "all"}, tasks_enabled=None, now=NOW)
    row = await approvals.request(db_session, await new_event(db_session, both), await actor_of(db_session, both), kind="finance", amount_cents=None, currency=None, description=None, note=None, now=NOW)
    me = await actor_of(db_session, both)
    await approvals.decide(db_session, row.id, me, decision="approve", reason=None, now=NOW)  # matches the named step and the admin role step: uses the named one
    assert [d.step for d in await decisions(db_session, row)] == [0]
    with pytest.raises(Forbidden, match="already answered"):
        await approvals.decide(db_session, row.id, me, decision="approve", reason=None, now=NOW)
    assert row.status == "waiting" and row.step == 1
    admin2 = await actor_of(db_session, await make_user(db_session, role="admin"))  # a second admin satisfies the role step
    await approvals.decide(db_session, row.id, admin2, decision="approve", reason=None, now=NOW)
    assert row.status == "waiting"
    await approvals.decide(db_session, row.id, await actor_of(db_session, other, "ceo"), decision="approve", reason=None, now=NOW)
    assert row.status == "approved" and [d.step for d in await decisions(db_session, row)] == [0, 1, 2]


async def test_a_sequential_chain_and_no_chain_behave_as_before(db_session):
    row, one, two, _ = await setup_two(db_session, mode="sequence", kind="commercial")
    assert row.mode == "sequence"
    with pytest.raises(Forbidden):
        await approvals.decide(db_session, row.id, two, decision="go", reason=None, now=NOW)  # not their turn
    await approvals.decide(db_session, row.id, one, decision="go", reason=None, now=NOW)
    assert (row.status, row.step) == ("waiting", 1)
    await approvals.decide(db_session, row.id, two, decision="go", reason=None, now=NOW)
    assert row.status == "approved"
    # No chain saved: one step, any admin, even if the mode says "all".
    await config.save(db_session, one.user_id, approval_chain={}, approval_mode={"expense": "all"}, tasks_enabled=None, now=NOW)
    plain = await approvals.request(db_session, await new_event(db_session, one.user_id, name="Second Summit"), one, kind="expense", amount_cents=100, currency=None, description="Gifts", note=None, now=NOW)
    assert (plain.chain, plain.mode) == ([], "all") and approvals.may_decide(plain, one) and not approvals.may_decide(plain, await actor_of(db_session, await make_user(db_session, role="marketing_head"), "marketing_head"))
    await approvals.decide(db_session, plain.id, one, decision="approve", reason=None, now=NOW)
    assert (plain.status, plain.step) == ("approved", 1)


async def test_the_mode_is_a_snapshot_taken_when_asked(db_session):
    row, one, _two, _ = await setup_two(db_session)
    await config.save(db_session, one.user_id, approval_chain=None, approval_mode={"finance": "sequence"}, tasks_enabled=None, now=NOW)
    assert row.mode == "all"
    assert (await config.get(db_session))["approval_mode"] == {"finance": "sequence"}
    with pytest.raises(Unprocessable):
        await config.save(db_session, one.user_id, approval_chain=None, approval_mode={"nonsense": "all"}, tasks_enabled=None, now=NOW)
    with pytest.raises(Unprocessable):
        await config.save(db_session, one.user_id, approval_chain=None, approval_mode={"finance": "any"}, tasks_enabled=None, now=NOW)


async def test_a_comment_never_changes_the_status_or_counts_as_an_answer(db_session):
    row, one, two, asker = await setup_two(db_session)
    await approvals.comment(db_session, row.id, asker, text=" Quote is in Documents ", now=NOW)
    await approvals.comment(db_session, row.id, one, text="Thanks", now=NOW)  # an approver's own comment does not use their answer
    assert (row.status, row.step) == ("waiting", 0)
    with pytest.raises(Unprocessable):
        await approvals.comment(db_session, row.id, asker, text="  ", now=NOW)
    with pytest.raises(Unprocessable):
        await approvals.decide(db_session, row.id, one, decision="comment", reason="x", now=NOW)
    assert approvals.may_decide(row, one, await decisions(db_session, row))
    await approvals.decide(db_session, row.id, one, decision="approve", reason=None, now=NOW)
    await approvals.decide(db_session, row.id, two, decision="approve", reason=None, now=NOW)
    await approvals.comment(db_session, row.id, asker, text="Thank you both", now=NOW)  # after it is finished too
    assert (row.status, row.step) == ("approved", 2)
    assert [(d.decision, d.reason) for d in await decisions(db_session, row)][:2] == [("comment", "Quote is in Documents"), ("comment", "Thanks")]


async def test_the_api_shows_asked_by_who_is_needed_comments_and_the_roles(api, db_session):
    row, one, two, _asker = await setup_two(db_session)
    marketing, head = await make_user(db_session, role="marketing"), await make_user(db_session, role="marketing_head")
    m_headers, h_headers = bearer(token_for(marketing, role="marketing")), bearer(token_for(head, role="marketing_head"))
    first_headers, second_headers = bearer(token_for(one.user_id, role="admin")), bearer(token_for(two.user_id, role="ceo"))
    event_id = row.event_id
    view = lambda body: next(a for a in body["approvals"] if a["id"] == str(row.id))  # noqa: E731
    shown = view((await api.get(f"/api/v2/events/{event_id}/detail", headers=m_headers)).json())
    assert (shown["mode"], shown["steps"], shown["step"], shown["can_decide"], shown["requested_by"]["name"] is not None) == ("all", 2, 0, False, True)
    assert {p["name"] for p in shown["waiting_on"]} == {"Finance Person", "Chief"} and shown["currency"] == "USD"
    for headers in (m_headers, h_headers):  # marketing and the marketing head can comment, never answer a finance request
        commented = await api.post(f"/api/v2/events/approvals/{row.id}/comment", json={"text": "Quote attached"}, headers=headers)
        assert commented.status_code == 200 and view(commented.json())["status"] == "waiting"
        assert (await api.post(f"/api/v2/events/approvals/{row.id}/decide", json={"decision": "approve"}, headers=headers)).status_code == 403
        assert view(commented.json())["can_decide"] is False
    assert [d["decision"] for d in view(commented.json())["decisions"]] == ["comment", "comment"]
    assert (await api.post(f"/api/v2/events/approvals/{row.id}/comment", json={"text": ""}, headers=m_headers)).status_code == 422
    ae = bearer(token_for(await make_user(db_session, role="ae"), role="ae"))
    assert (await api.post(f"/api/v2/events/approvals/{row.id}/comment", json={"text": "hi"}, headers=ae)).status_code == 403  # same people as may ask
    for headers in (m_headers, h_headers):  # and neither sets the mode or the chain
        assert (await api.put("/api/v2/events/config", json={"approval_mode": {"finance": "sequence"}}, headers=headers)).status_code == 403
        assert (await api.put("/api/v2/events/config", json={"approval_chain": {"finance": []}}, headers=headers)).status_code == 403
    ask = await api.post(f"/api/v2/events/{event_id}/approvals", json={"kind": "expense", "amount_cents": 100, "currency": "gbp", "description": "Gifts"}, headers=m_headers)
    assert ask.status_code == 201 and ask.json()["approvals"][-1]["currency"] == "GBP"
    agreed = await api.post(f"/api/v2/events/approvals/{row.id}/decide", json={"decision": "approve"}, headers=first_headers)
    assert view(agreed.json())["can_decide"] is False and [p["name"] for p in view(agreed.json())["waiting_on"]] == ["Chief"] and view(agreed.json())["step"] == 1
    done = await api.post(f"/api/v2/events/approvals/{row.id}/decide", json={"decision": "go"}, headers=second_headers)
    assert view(done.json())["status"] == "approved"
    set_ = await api.put("/api/v2/events/config", json={"approval_mode": {"finance": "all"}}, headers=second_headers)
    assert set_.status_code == 403 or set_.json()["approval_mode"] == {"finance": "all"}  # setup stays with sourcing setup, as before


async def test_an_already_approved_london_style_row_is_untouched_by_the_new_column(db_session):
    admin = await actor_of(db_session, await make_user(db_session, role="admin"))
    event = await new_event(db_session, admin.user_id)
    row = await approved_finance(db_session, event, admin)
    assert (row.mode, row.status, row.step, row.outcome) == ("sequence", "approved", 1, "approve")
    assert await approvals.has_finance_approval(db_session, event.id) is True
    # A row written before the column existed gets the default 'sequence' from the database itself.
    await db_session.execute(text("UPDATE event_approvals SET mode = DEFAULT WHERE id = :id"), {"id": row.id})
    await db_session.refresh(row)
    assert row.mode == "sequence"
