# ruff: noqa: F811
"""Money-safety: changing the amount or currency of a waiting request after someone said yes voids those yes answers (they stay as history).

Nothing real is sent: the email path uses a fake sender."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.events import approvals, config
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalDecisionRecord
from gtm.modules.events.stages import confirmed_gate
from gtm.modules.notifications.models import NotificationSendRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_approval_request import BASE, activity, bare_event, deliver_with_fake_sender, sends  # noqa: F401
from tests.gtm.test_gtm_events_finance_role import NOW, full, person  # noqa: F401  (full is a fixture)


async def setup(db_session, mode, *, enabled=False):
    satish = await make_user(db_session, role="finance", name="Satish", email="satish@beacon.test")
    rakesh = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.test")
    asker = await make_user(db_session, role="marketing", name="Mia", email="mia@beacon.test")
    await config.save(db_session, rakesh, approval_chain={"finance": [{"user_id": str(satish)}, {"user_id": str(rakesh)}]}, approval_mode={"finance": mode}, tasks_enabled=None, now=NOW, approval_email_enabled=enabled, approval_email_cc=[])
    event = await bare_event(db_session, asker)
    mine = bearer(token_for(asker, "marketing"))
    made = await full_client.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 3_350_000, "currency": "USD", "description": "Sponsorship"}, headers=mine)
    assert made.status_code == 201, made.text
    row = next(a for a in made.json()["approvals"] if a["description"] == "Sponsorship")
    return {"satish": bearer(token_for(satish, "finance")), "rakesh": bearer(token_for(rakesh, "ceo")), "mine": mine, "id": row["id"], "event": event, "names": (satish, rakesh)}


full_client = None


async def yes(c, who, ctx):
    return await c.post(f"/api/v2/events/finance/approvals/{ctx["id"]}/decide", json={"decision": "approve"}, headers=ctx[who])


async def page(c, ctx):
    return (await c.get(f"{BASE}/{ctx['id']}", headers=ctx["mine"])).json()


async def start(full, db_session, mode, **kw):
    global full_client
    full_client = full
    return await setup(db_session, mode, **kw)


def needed(p):
    return sorted(x["name"] for x in p["still_needed"])


async def test_all_mode_a_yes_then_an_amount_edit_resets_and_both_answer_again(full, db_session):
    ctx = await start(full, db_session, "all")
    assert (await yes(full, "satish", ctx)).status_code == 200, "decide"
    assert needed(await page(full, ctx)) == ["Rakesh"]
    edited = await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 4_000_000}, headers=ctx["mine"])
    assert edited.status_code == 200, edited.text
    p = edited.json()
    assert p["status"] == "waiting" and needed(p) == ["Rakesh", "Satish"] and [d for d in p["decisions"] if d["decision"] == "approve"] == []
    lines = [h["text"] for h in p["history"] if h["kind"] == "change"]
    assert "amount changed from 33,500.00 USD to 40,000.00 USD: approvals reset" in lines
    assert any(h["kind"] == "decision" and h["decision"] == "approve" for h in p["history"])  # the old yes is still history
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.decision == "approve"))) == 1  # not deleted
    assert (await yes(full, "satish", ctx)).status_code == 200  # may answer again
    assert needed(await page(full, ctx)) == ["Rakesh"]
    assert (await yes(full, "satish", ctx)).status_code == 403  # but still not twice
    assert (await yes(full, "rakesh", ctx)).status_code == 200
    assert (await page(full, ctx))["status"] == "approved"


async def test_the_confirmed_gate_is_false_after_a_reset_until_approved_again(full, db_session):
    ctx = await start(full, db_session, "all")
    await yes(full, "satish", ctx)
    await full.patch(f"{BASE}/{ctx['id']}", json={"currency": "eur"}, headers=ctx["mine"])
    assert "a finance approval" in await confirmed_gate(db_session, ctx["event"])
    await yes(full, "satish", ctx)
    await yes(full, "rakesh", ctx)
    assert "a finance approval" not in await confirmed_gate(db_session, ctx["event"])


async def test_sequence_mode_step_one_yes_then_an_edit_goes_back_to_step_zero(full, db_session):
    ctx = await start(full, db_session, "sequence")
    assert (await yes(full, "rakesh", ctx)).status_code == 403  # not Rakesh's turn
    assert (await yes(full, "satish", ctx)).status_code == 200
    row = await db_session.get(approvals.EventApprovalRecord, __import__("uuid").UUID(ctx["id"]))
    await db_session.refresh(row)
    assert row.step == 1
    assert (await full.patch(f"{BASE}/{ctx['id']}", json={"currency": "eur"}, headers=ctx["mine"])).status_code == 200
    await db_session.refresh(row)
    assert (row.step, row.status) == (0, "waiting")
    p = await page(full, ctx)
    assert needed(p) == ["Satish"] and p["can_decide"] is False
    assert (await yes(full, "rakesh", ctx)).status_code == 403
    assert (await yes(full, "satish", ctx)).status_code == 200  # Satish may answer again
    assert (await yes(full, "rakesh", ctx)).status_code == 200
    assert (await page(full, ctx))["status"] == "approved"


async def test_vendor_or_description_edits_do_not_reset(full, db_session):
    ctx = await start(full, db_session, "all")
    await yes(full, "satish", ctx)
    p = (await full.patch(f"{BASE}/{ctx['id']}", json={"vendor": "Venue Co", "description": "Bigger package"}, headers=ctx["mine"])).json()
    assert needed(p) == ["Rakesh"] and len([d for d in p["decisions"] if d["decision"] == "approve"]) == 1
    assert await activity(db_session, await db_session.get(approvals.EventApprovalRecord, __import__("uuid").UUID(ctx["id"])), "reset") == []


async def test_an_amount_edit_with_no_yes_adds_no_reset_line_and_a_no_op_does_not_reset(full, db_session):
    ctx = await start(full, db_session, "all")
    p = (await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 1_000}, headers=ctx["mine"])).json()
    row = await db_session.get(approvals.EventApprovalRecord, __import__("uuid").UUID(ctx["id"]))
    assert await activity(db_session, row, "reset") == [] and len(await activity(db_session, row, "change")) == 1
    assert not any("approvals reset" in (h["text"] or "") for h in p["history"])
    await yes(full, "satish", ctx)
    await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 1_000, "currency": "usd"}, headers=ctx["mine"])  # same values: nothing changes
    assert await activity(db_session, row, "reset") == [] and needed(await page(full, ctx)) == ["Rakesh"]


async def test_a_second_reset_only_sets_aside_the_new_yes_answers_and_more_info_is_reset_too(full, db_session):
    ctx = await start(full, db_session, "all")
    await yes(full, "satish", ctx)
    await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 1}, headers=ctx["mine"])
    await yes(full, "satish", ctx)
    assert (await full.post(f"/api/v2/events/finance/approvals/{ctx["id"]}/decide", json={"decision": "more_info", "reason": "Which quote?"}, headers=ctx["rakesh"])).status_code == 200
    assert (await page(full, ctx))["status"] == "more_info"
    p = (await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 2}, headers=ctx["mine"])).json()
    assert p["status"] == "waiting" and needed(p) == ["Rakesh", "Satish"]
    row = await db_session.get(approvals.EventApprovalRecord, __import__("uuid").UUID(ctx["id"]))
    assert len(await activity(db_session, row, "reset")) == 2


async def test_an_approved_request_cannot_be_edited_and_finance_cannot_edit(full, db_session):
    ctx = await start(full, db_session, "all")
    assert (await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 5}, headers=ctx["satish"])).status_code == 403
    await yes(full, "satish", ctx)
    await yes(full, "rakesh", ctx)
    assert (await page(full, ctx))["status"] == "approved"
    assert (await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 5}, headers=ctx["mine"])).status_code == 403
    assert (await page(full, ctx))["amount_cents"] == 3_350_000


async def test_history_shows_who_changed_what(full, db_session):
    ctx = await start(full, db_session, "all")
    await yes(full, "satish", ctx)
    p = (await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 4_000_000}, headers=ctx["mine"])).json()
    mine = [h for h in p["history"] if h["kind"] == "change"]
    assert [h["by"]["name"] for h in mine] == ["Mia", "Mia"] and mine[0]["text"].startswith("Amount: 33,500.00 USD -> 40,000.00 USD")


async def test_email_off_sends_nothing_on_says_approvals_were_reset(full, db_session, monkeypatch):
    ctx = await start(full, db_session, "all", enabled=False)
    await yes(full, "satish", ctx)
    await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 4_000_000}, headers=ctx["mine"])
    assert await sends(db_session) == [] and await deliver_with_fake_sender(db_session, monkeypatch) == []
    assert (await db_session.scalar(select(func.count()).select_from(NotificationSendRecord))) == 0
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord).where(EventApprovalActivityRecord.kind == "email"))) == 0
    rakesh = ctx["names"][1]
    await config.save(db_session, rakesh, approval_chain=None, approval_mode=None, tasks_enabled=None, now=NOW, approval_email_enabled=True)
    await yes(full, "satish", ctx)
    await full.patch(f"{BASE}/{ctx['id']}", json={"amount_cents": 5_000_000}, headers=ctx["mine"])
    mails = await sends(db_session)
    assert mails and all("approvals reset" in m.body for m in mails) and all("Still needed" in m.body or "still needed" in m.body.lower() for m in mails)
    calls = await deliver_with_fake_sender(db_session, monkeypatch)
    assert sorted(c["to"][0] for c in calls) == ["rakesh@beacon.test", "satish@beacon.test"]
