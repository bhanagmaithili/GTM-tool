"""Events E5: the Results tab. Goals per event, actuals worked out from what exists without counting anything twice, per-currency money, groups, unmatched scans,
the events.review slot (OFF) and its button's endpoint."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text

from gtm.modules.events import approvals
from gtm.modules.events import results_review as review
from gtm.modules.events.accounts_booth import _meetings
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.events.results_models import EventGoalHistoryRecord, EventReviewRecord
from gtm.modules.events.spend_lines_models import EventSpendLineRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_events_during import V1, an_event, body
from tests.gtm.test_gtm_sequences import CALL, live

NOW = datetime(2026, 12, 1, 15, 0)


def url(event, tail="/results"):
    return f"{V1}/{event.id}{tail}"


async def head(session, role):
    return bearer(token_for(await make_user(session, role=role), role))


async def meeting(session, event, account=None, kind="event_meeting", status="scheduled"):
    mid = uuid.uuid4()
    await session.execute(_meetings.insert().values(id=mid, title="Booth meeting", company_id=account, scheduled_at=NOW, ends_at=NOW + timedelta(minutes=30), status=status, meeting_type=kind, event_id=event.id,
                                                    is_internal=False, manually_linked=True, created_at=NOW, updated_at=NOW, workspace="sales"))  # fmt: skip
    return mid


async def lead(api, session, event, token, **fields):
    made = await api.post(f"{V1}/{event.id}/leads", json=body(**fields), headers=token)
    assert made.status_code == 201, made.text
    return uuid.UUID(made.json()["lead_id"])


# ---- first sheet test: goals for London, one event meeting, counted against the goal ----

async def test_enter_goals_for_london_log_one_event_meeting_and_see_it_counted_against_the_goal(api, db_session):
    admin, rep = await head(db_session, "admin"), await head(db_session, "ae")
    event = await an_event(db_session, name="Gainsight Pulse London")
    account = await make_account(db_session, name="Northwind", domain="northwind.example")
    await db_session.commit()
    empty = (await api.get(url(event), headers=rep)).json()
    assert empty["goals"]["meetings"] is None and empty["meetings"] == {"goal": None, "actual": 0, "delta": None} and empty["can_edit_goals"] is False
    goals = {"meetings": 5, "demos": 2, "pipeline_amount": "50000", "pipeline_currency": "gbp", "cost_target": "3000", "cost_currency": "GBP"}
    assert (await api.put(url(event, "/goals"), json=goals, headers=rep)).status_code == 403  # others read
    saved = await api.put(url(event, "/goals"), json=goals, headers=admin)
    assert saved.status_code == 200, saved.text
    assert saved.json()["goals"]["pipeline_currency"] == "GBP" and saved.json()["meetings"] == {"goal": 5, "actual": 0, "delta": -5}
    await meeting(db_session, event, account)
    await db_session.commit()
    out = (await api.get(url(event), headers=rep)).json()
    assert out["meetings"] == {"goal": 5, "actual": 1, "delta": -4} and out["actuals"]["meetings"] == 1 and out["can_edit_goals"] is False
    assert out["pipeline"]["goal_cents"] == 5_000_000 and out["pipeline"]["currency"] == "GBP" and out["pipeline"]["actual_cents"] == 0
    assert "never added across currencies" in out["counting_note"]


async def test_goals_are_validated_cleared_with_an_empty_field_and_every_edit_has_history(api, db_session):
    admin = await head(db_session, "admin")
    event = await an_event(db_session)
    await db_session.commit()
    for bad in ({"pipeline_amount": "100"}, {"cost_target": "1", "cost_currency": "US"}, {"meetings": -1}, {"pipeline_amount": "5", "pipeline_currency": "U1D"}, {"unknown": 1}):
        assert (await api.put(url(event, "/goals"), json=bad, headers=admin)).status_code == 422, bad
    await api.put(url(event, "/goals"), json={"meetings": 4}, headers=admin)
    await api.put(url(event, "/goals"), json={"meetings": 4}, headers=admin)  # no change: no history line
    out = (await api.put(url(event, "/goals"), json={"demos": 1}, headers=admin)).json()  # the whole set: meetings is cleared
    assert out["goals"]["meetings"] is None and out["goals"]["demos"] == 1
    texts = [h["text"] for h in out["history"]]
    assert len(texts) == 2 and "meetings 4.00" not in texts[1] and "meetings 4 (was not set)" in texts[1] and "meetings not set (was 4)" in texts[0]
    assert await db_session.scalar(select(func.count()).select_from(EventGoalHistoryRecord)) == 2


# ---- no double counting ----

async def test_a_meeting_that_is_also_a_demo_counts_once_per_measure_and_a_cancelled_one_not_at_all(api, db_session):
    rep = await head(db_session, "ae")
    event = await an_event(db_session)
    north, south = await make_account(db_session, name="Northwind", domain="northwind.example"), await make_account(db_session, name="Southwind", domain="southwind.example")
    await meeting(db_session, event, north)  # a booth meeting
    await meeting(db_session, event, north, kind="demo", status="completed")  # a demo meeting for the same account
    await meeting(db_session, event, south, status="cancelled")  # not counted
    first = await lead(api, db_session, event, rep, company="Northwind", email="a@northwind.example")
    await db_session.execute(text("UPDATE event_lead_details SET outcome = 'demo_scheduled' WHERE lead_id = :i"), {"i": first})  # the same account's lead says demo too
    await db_session.commit()
    out = (await api.get(url(event), headers=rep)).json()["actuals"]
    assert out["meetings"] == 2 and out["meetings_held"] == 1  # booth + demo meeting, each once
    assert out["demos"] == 1  # the lead's demo, the demo meeting and the booth meeting's account are ONE demo account
    assert out["leads"]["total"] == 1


async def test_deals_count_once_and_amounts_stay_per_currency(api, db_session):
    rep, admin = await head(db_session, "ae"), await head(db_session, "admin")
    event = await an_event(db_session)
    north, south = await make_account(db_session, name="Northwind", domain="northwind.example"), await make_account(db_session, name="Southwind", domain="southwind.example")
    one = await make_deal(db_session, north, name="Northwind - Beacon", value=40000, currency_code="GBP")
    two = await make_deal(db_session, south, name="Southwind - Beacon", value=1000, currency_code="USD")
    await make_deal(db_session, south, name="Open, not from a lead", value=999, currency_code="USD")
    for deal, email in ((one, "a@northwind.example"), (one, "b@northwind.example"), (two, "c@southwind.example")):
        lead_id = await lead(api, db_session, event, rep, company="Whoever", email=email)
        await db_session.execute(text("UPDATE event_lead_details SET deal_id = :d, end_status = 'converted to deal' WHERE lead_id = :i"), {"d": deal, "i": lead_id})
    await db_session.commit()
    out = (await api.get(url(event), headers=rep)).json()
    assert out["actuals"]["deals"]["count"] == 2  # two leads pointing at one deal are one deal
    assert {a["currency"]: a["amount_cents"] for a in out["actuals"]["deals"]["amounts"]} == {"GBP": 4_000_000, "USD": 100_000}
    await api.put(url(event, "/goals"), json={"pipeline_amount": "50000", "pipeline_currency": "GBP"}, headers=admin)
    pipeline = (await api.get(url(event), headers=rep)).json()["pipeline"]
    assert pipeline["actual_cents"] == 4_000_000 and pipeline["delta_cents"] == -1_000_000 and len(pipeline["actual"]) == 2  # compared in GBP only; USD shown beside it
    ends = {b["key"]: b["count"] for b in out["actuals"]["leads"]["by_end_status"]}
    assert ends["converted to deal"] == 3 and ends["not interested"] == 0 and {b["key"]: b["count"] for b in out["actuals"]["leads"]["by_rating"]}["hot"] == 3


async def test_cost_is_spend_lines_plus_approved_requests_no_line_points_at_and_never_summed_across_currencies(api, db_session):
    rep, admin = await head(db_session, "ae"), await head(db_session, "admin")
    event = await an_event(db_session, name="Summit")
    await db_session.commit()
    # lines: GBP 800 linked to a GBP 800 approved request (one money), USD 100 free
    request = await _approved_request(db_session, event, 80_000, "GBP")
    other = await _approved_request(db_session, event, 20_000, "GBP")
    waiting = await _approved_request(db_session, event, 9_900, "USD", status=approvals.WAITING)
    db_session.add_all([
        EventSpendLineRecord(id=uuid.uuid4(), event_id=event.id, description="Hotel", amount=800, currency="GBP", approval_id=request, created_at=NOW, updated_at=NOW),
        EventSpendLineRecord(id=uuid.uuid4(), event_id=event.id, description="Goodies", amount=100, currency="USD", created_at=NOW, updated_at=NOW),
    ])
    await db_session.commit()
    spend = (await api.get(url(event), headers=rep)).json()["actuals"]["spend"]
    cost = {a["currency"]: a["amount_cents"] for a in spend["cost"]}
    assert cost == {"GBP": 100_000, "USD": 10_000}  # GBP: the 800 line + the 200 request nobody pointed a line at; the linked 800 request is not added again
    assert {a["currency"]: a["amount_cents"] for a in spend["pending"]} == {"USD": 9_900} and spend["cost_per_meeting"] is None  # two currencies, no meetings
    assert other and waiting
    await meeting(db_session, event)
    await meeting(db_session, event)
    await db_session.execute(text("DELETE FROM event_spend_lines WHERE currency = 'USD'"))
    await db_session.commit()
    per = (await api.get(url(event), headers=rep)).json()["actuals"]["spend"]["cost_per_meeting"]
    assert per == {"currency": "GBP", "amount_cents": 50_000}  # one currency, two meetings
    await api.put(url(event, "/goals"), json={"cost_target": "900", "cost_currency": "GBP"}, headers=admin)
    assert (await api.get(url(event), headers=rep)).json()["cost"]["delta_cents"] == 10_000


async def _approved_request(session, event, cents, currency, status=approvals.APPROVED):
    request_id = uuid.uuid4()
    session.add(EventApprovalRecord(id=request_id, event_id=event.id, kind="expense", status=status, chain=[], amount_cents=cents, currency=currency, description="Request"))
    await session.flush()
    return request_id


# ---- groups, replies, tier 1, unmatched ----

async def test_groups_carry_meetings_demos_and_replies_and_tier_1_stays_hidden_until_an_abm_tier_field_exists(api, db_session):
    rep = await head(db_session, "ae")
    event = await an_event(db_session)
    owner = await make_user(db_session, role="ae")
    new = await make_account(db_session, name="Newco", domain="newco.example")
    active = await make_account(db_session, name="Activeco", domain="activeco.example", assigned_to_id=owner)
    await make_deal(db_session, active, name="Activeco - Beacon", stage="demo_done")
    stranger = await make_account(db_session, name="Stranger", domain="stranger.example")
    for account in (new, active):
        db_session.add(EventAccountRecord(id=uuid.uuid4(), event_id=event.id, account_id=account, raw_name="x", match_kind="domain", review_state="approved", attending=True))
    await meeting(db_session, event, new)
    await meeting(db_session, event, active, kind="demo")
    await meeting(db_session, event, stranger)  # an account that is not on the list
    person = await make_prospect(db_session, active, first_name="Ann")
    sequence = uuid.UUID(await live(api, rep, [CALL]))
    db_session.add(EnrollmentRecord(contact_id=person, sequence_id=sequence, workspace="sales", enrolled_by=owner, enrolled_at=utc_now_naive(), status="active", event_id=event.id, replied_at=utc_now_naive()))
    await db_session.commit()
    out = (await api.get(url(event), headers=rep)).json()
    rows = {g["group"]: g for g in out["groups"]}
    assert rows["already_prospected"]["accounts"] == 1 and rows["already_prospected"]["meetings"] == 1  # a meeting makes a new company worked: the group is worked out now
    assert rows["active_deal"]["accounts"] == 1 and rows["active_deal"]["meetings"] == 1 and rows["active_deal"]["demos"] == 1 and rows["active_deal"]["replies"] == 1
    assert rows["not_on_the_list"]["meetings"] == 1
    assert out["tier1_available"] is True and all(g["tier1"]["accounts"] == 0 for g in out["groups"])  # abm_tier exists (M4): the column shows, and nobody here is Tier 1


async def test_scans_with_no_account_are_listed_with_the_plain_note_and_there_is_no_create_route(api, db_session):
    rep, admin = await head(db_session, "ae"), await head(db_session, "admin")
    event = await an_event(db_session)
    await make_account(db_session, name="Northwind", domain="northwind.example")
    await lead(api, db_session, event, rep, company="Northwind", email="a@northwind.example")
    nobody = await lead(api, db_session, event, rep, company="Ghost Co", email="g@ghost.example", rating="warm")
    await db_session.commit()
    out = (await api.get(url(event), headers=rep)).json()["unmatched"]
    assert out["count"] == 1 and out["items"][0]["lead_id"] == str(nobody) and out["items"][0]["name"] == "Ghost Co"
    assert out["note"] == "Not in the CRM: ask Sourcing or an AE to add it."
    accounts_before = await db_session.scalar(text("SELECT count(*) FROM companies"))
    for tail in ("/accounts/create", "/results/create-account", "/unmatched/create"):
        assert (await api.post(url(event, tail), json={}, headers=admin)).status_code in (404, 405)
    assert await db_session.scalar(text("SELECT count(*) FROM companies")) == accounts_before


async def test_results_are_read_only_and_a_finance_account_cannot_open_them(api, db_session):
    finance = await head(db_session, "finance")
    event = await an_event(db_session)
    await db_session.commit()
    assert (await api.get(url(event), headers=finance)).status_code == 403
    assert (await api.get(f"{V1}/{uuid.uuid4()}/results", headers=await head(db_session, "ae"))).status_code == 404
    before = await db_session.scalar(text("SELECT count(*) FROM event_goal_history"))
    await api.get(url(event), headers=await head(db_session, "ae"))
    assert await db_session.scalar(text("SELECT count(*) FROM event_goal_history")) == before


# ---- lessons: events.review (OFF) ----

async def edition(session, name, start, *, owner=None) -> EventRecord:
    row = EventRecord(id=uuid.uuid4(), name=name, date_start=start, date_end=start + timedelta(days=2), location="London", city="London", edition_year=start.year, created_by_id=owner)
    session.add(row)
    await session.flush()
    return row


async def test_the_review_slot_is_seeded_off_listed_by_slot_status_and_the_button_endpoint_says_why(api, db_session):
    admin = await head(db_session, "admin")
    slot = await db_session.get(StudioJobSlotRecord, "events.review")
    assert slot is not None and slot.kind == "agent" and slot.enabled is False and slot.studio_id is None
    rows = (await api.get(f"{V1}/slot-status", headers=admin)).json()
    assert {"slot": "events.review", "ready": False, "reason": "Agent not set up"} in rows
    last, this = await edition(db_session, "Pulse London", date(2025, 11, 3)), await edition(db_session, "pulse london", date(2026, 12, 1))
    await db_session.commit()
    assert (await api.post(url(this, "/review/run"), headers=await head(db_session, "ae"))).status_code == 403
    off = await api.post(url(this, "/review/run"), headers=admin)
    assert off.status_code == 409 and "events.review" in off.text
    assert await db_session.scalar(select(func.count()).select_from(StudioRunRecord).where(StudioRunRecord.job_slot == "events.review")) == 0
    page = (await api.get(url(this), headers=admin)).json()["lessons"]
    assert page["previous"]["id"] == str(last.id) and page["status"] == "none" and page["summary"] is None


async def test_no_earlier_edition_is_a_plain_422_even_when_the_slot_is_on(api, db_session):
    admin = await head(db_session, "admin")
    alone = await edition(db_session, "Only Once", date(2026, 12, 1))
    slot = await db_session.get(StudioJobSlotRecord, "events.review")
    slot.enabled, slot.studio_id = True, "agent-1"
    await db_session.commit()
    res = await api.post(url(alone, "/review/run"), headers=admin)
    assert res.status_code == 422 and "earlier edition" in res.text


async def test_the_review_sends_the_earlier_editions_goals_and_actuals_and_stores_only_a_draft(api, db_session):
    admin, rep = await head(db_session, "admin"), await head(db_session, "ae")
    last, this = await edition(db_session, "Pulse London", date(2025, 11, 3)), await edition(db_session, "Pulse London", date(2026, 12, 1))
    account = await make_account(db_session, name="Northwind", domain="northwind.example")
    await meeting(db_session, last, account)
    await lead(api, db_session, last, rep, company="Northwind", email="a@northwind.example")
    await api.put(url(last, "/goals"), json={"meetings": 3, "cost_target": "1000", "cost_currency": "GBP"}, headers=admin)
    slot = await db_session.get(StudioJobSlotRecord, "events.review")
    slot.enabled, slot.studio_id = True, "agent-1"
    await db_session.commit()
    started = await api.post(url(this, "/review/run"), headers=admin)
    assert started.status_code == 202, started.text
    assert (await api.post(url(this, "/review/run"), headers=admin)).status_code == 409  # already running
    run = await db_session.get(StudioRunRecord, uuid.UUID(started.json()["run_id"]))
    assert run.request["event_id"] == str(this.id) and run.job_slot == "events.review"
    sent = await review.build(db_session, run, NOW)
    data = json.loads(sent["data"])
    assert sent["event_id"] == str(last.id) and data["event"]["id"] == str(last.id) and data["previous_of"]["id"] == str(this.id)
    assert data["goals"]["meetings_target"] == 3 and data["actuals"]["meetings"] == 1 and data["actuals"]["leads"]["total"] == 1 and len(data["leads"]) == 1 and data["truncated_by_crm"] is False
    events_before = (await db_session.scalar(select(func.count()).select_from(EventRecord)), await db_session.scalar(select(func.count()).select_from(EventLeadDetailRecord)))
    answer = {"summary": "Good booth, thin follow-up.", "vs_goal": {"meetings": {"target": 3, "actual": 1, "delta": -2}}, "what_worked": ["Booth demos"], "what_didnt": ["Follow-up"], "recommendation": "change", "reasons": ["Cost"], "next_year_notes": "Book earlier."}
    await review.finish(db_session, run, status="succeeded", output=answer, error=None, now=NOW)
    await review.finish(db_session, run, status="succeeded", output={**answer, "summary": "second"}, error=None, now=NOW)  # taken in once
    await db_session.commit()
    stored = (await db_session.scalars(select(EventReviewRecord))).all()
    assert len(stored) == 1 and stored[0].event_id == this.id and stored[0].reviewed_event_id == last.id and stored[0].summary == "Good booth, thin follow-up." and stored[0].recommendation == "change"
    assert events_before == (await db_session.scalar(select(func.count()).select_from(EventRecord)), await db_session.scalar(select(func.count()).select_from(EventLeadDetailRecord)))  # nothing else changed
    page = (await api.get(url(this), headers=rep)).json()["lessons"]
    assert page["status"] == "succeeded" and page["summary"] == "Good booth, thin follow-up." and page["what_worked"] == ["Booth demos"] and page["recommendation"] == "change" and page["vs_goal"]["meetings"]["delta"] == -2


async def test_the_slot_is_wired_into_the_studio_runner(db_session):
    from gtm.modules.events import slots

    assert slots.BUILD["events.review"] is review.build and slots.FINISH["events.review"] is review.finish
    assert runs  # imported through the same module the dispatcher reads
