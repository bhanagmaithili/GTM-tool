"""Budget and approvals: a writer raises a request, a marketing admin sends it back (with a comment) or approves it, one that takes the year over the annual plan waits for the CEO, an approved one is done by hand and marked done with the new figure."""
from __future__ import annotations

from decimal import Decimal

from gtm.modules.marketing_budget import service
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_control import MARKETING, _person

BASE = "/api/v2/marketing-budget"


async def _people(db_session):
    _, ceo = await _person(db_session, "ceo", name="Rakesh")
    _, raghav = await _person(db_session, "marketing_head", grant=True, name="Raghav")
    _, avinash = await _person(db_session, "marketing", name="Avinash")
    _, vaisakh = await _person(db_session, "marketing", name="Vaisakh")
    outsider = await make_user(db_session, role="sales_rep")  # no marketing workspace power at all
    rep = {**bearer(token_for(outsider, "sales_rep")), **MARKETING}
    return ceo, raghav, avinash, vaisakh, rep


def test_the_fiscal_year_is_counted_from_its_start_month():
    assert service.fiscal_year_of("2026-12", 4) == "FY26-27" and service.fiscal_year_of("2027-03", 4) == "FY26-27" and service.fiscal_year_of("2027-04", 4) == "FY27-28"
    assert service.months_of("FY26-27", 4)[0] == "2026-04" and service.months_of("FY26-27", 4)[-1] == "2027-03"
    assert service.months_of("FY26-27", 1)[0] == "2026-01"


async def test_a_request_goes_draft_review_sent_back_review_approved_done_and_the_month_becomes_the_new_figure(api, db_session):
    ceo, raghav, avinash, vaisakh, rep = await _people(db_session)
    assert (await api.get(f"{BASE}/overview", headers=rep)).status_code == 403
    assert (await api.put(f"{BASE}/plan", json={"fiscal_year": "FY26-27", "annual_total": "100000"}, headers=avinash)).status_code == 403  # the plan is a marketing admin's
    await api.put(f"{BASE}/plan", json={"fiscal_year": "FY26-27", "annual_total": "100000"}, headers=raghav)
    assert (await api.put(f"{BASE}/lines", json={"channel": "Google Ads", "month": "2026-12", "amount": "5000"}, headers=raghav)).json()["year_total"] == "5000.00"
    made = (await api.post(f"{BASE}/requests", json={"channel": "Google Ads", "month": "2026-12", "to_amount": "6500", "reason": "Search demand is up"}, headers=avinash)).json()
    assert made["status"] == "draft" and made["from_amount"] == "5000.00" and made["to_amount"] == "6500.00"
    rid = made["id"]
    assert (await api.post(f"{BASE}/requests", json={"channel": "Google Ads", "month": "2026-12", "to_amount": "5000", "reason": "same"}, headers=avinash)).status_code == 422  # that is the budget already
    assert (await api.post(f"{BASE}/requests/{rid}/submit", headers=vaisakh)).status_code == 403  # only the writer sends it
    assert (await api.post(f"{BASE}/requests/{rid}/submit", headers=avinash)).json()["status"] == "to_review"
    assert (await api.post(f"{BASE}/requests/{rid}/approve", json={}, headers=avinash)).status_code == 403  # a writer cannot approve
    assert (await api.post(f"{BASE}/requests/{rid}/send-back", json={"comment": " "}, headers=raghav)).status_code == 422  # a comment is required
    back = (await api.post(f"{BASE}/requests/{rid}/send-back", json={"comment": "Which keywords?"}, headers=raghav)).json()
    assert back["status"] == "sent_back" and back["comments"][-1]["kind"] == "send_back" and back["comments"][-1]["author"] == "Raghav"
    assert (await api.put(f"{BASE}/requests/{rid}", json={"reason": "Brand terms are up 40%"}, headers=avinash)).json()["reason"] == "Brand terms are up 40%"
    await api.post(f"{BASE}/requests/{rid}/submit", headers=avinash)
    noted = (await api.post(f"{BASE}/requests/{rid}/comments", json={"comment": "Check the CPC"}, headers=vaisakh)).json()
    assert noted["open_comments"] == 1
    ask = await api.post(f"{BASE}/requests/{rid}/approve", json={}, headers=raghav)
    assert ask.status_code == 409 and "1 comment is still open: approve anyway?" in str(ask.json())
    comment_id = noted["comments"][-1]["id"]
    assert (await api.post(f"{BASE}/requests/{rid}/comments/{comment_id}/resolve", headers=raghav)).json()["open_comments"] == 0
    ok = (await api.post(f"{BASE}/requests/{rid}/approve", json={}, headers=raghav)).json()
    assert ok["status"] == "ready_to_do" and ok["above_plan"] is False
    assert (await api.get(f"{BASE}/requests", params={"tab": "ready_to_do"}, headers=vaisakh)).json()["counts"]["ready_to_do"] == 1
    assert (await api.post(f"{BASE}/requests/{rid}/done", json={"new_amount": "6400"}, headers=vaisakh)).status_code == 403  # nobody is named for budget changes yet: admins only
    users = (await api.get("/api/v2/lead-scoring/roles", headers=raghav)).json()["users"]
    named = await api.put("/api/v2/lead-scoring/roles", json={"people": {"budget_change": [next(u["id"] for u in users if u["name"] == "Vaisakh")]}}, headers=raghav)
    assert named.status_code == 200 and (await api.get("/api/v2/lead-scoring/me", headers=vaisakh)).json()["budget_change"] is True
    done = (await api.post(f"{BASE}/requests/{rid}/done", json={"new_amount": "6400"}, headers=vaisakh)).json()
    assert done["status"] == "done" and done["done_amount"] == "6400.00" and done["done_by"] == "Vaisakh"
    assert (await api.get(f"{BASE}/overview", headers=raghav)).json()["lines"]["Google Ads"]["2026-12"] == "6400.00"  # the month follows what was really set in the platform
    assert (await api.post(f"{BASE}/requests/{rid}/done", json={"new_amount": "1"}, headers=vaisakh)).status_code == 409  # never twice


async def test_a_request_over_the_annual_plan_waits_for_the_ceo_who_approves_rejects_or_asks(api, db_session):
    ceo, raghav, avinash, vaisakh, _ = await _people(db_session)
    await api.put(f"{BASE}/plan", json={"fiscal_year": "FY26-27", "annual_total": "10000"}, headers=raghav)
    await api.put(f"{BASE}/lines", json={"channel": "LinkedIn Ads", "month": "2026-12", "amount": "9000"}, headers=raghav)

    async def over(to):
        r = (await api.post(f"{BASE}/requests", json={"channel": "LinkedIn Ads", "month": "2026-12", "to_amount": to, "reason": "Pipeline is short"}, headers=avinash)).json()
        await api.post(f"{BASE}/requests/{r['id']}/submit", headers=avinash)
        return r["id"]

    first = await over("12000")
    approved = (await api.post(f"{BASE}/requests/{first}/approve", json={}, headers=raghav)).json()
    assert approved["status"] == "to_ceo" and approved["above_plan"] is True  # Raghav's approval is not the last word above the plan
    assert (await api.post(f"{BASE}/requests/{first}/ceo", json={"action": "approve"}, headers=raghav)).status_code == 403
    assert (await api.post(f"{BASE}/requests/{first}/ceo", json={"action": "ask", "comment": ""}, headers=ceo)).status_code == 422  # a question needs words
    asked = (await api.post(f"{BASE}/requests/{first}/ceo", json={"action": "ask", "comment": "What does it return?"}, headers=ceo)).json()
    assert asked["status"] == "asked"
    answered = (await api.post(f"{BASE}/requests/{first}/comments", json={"comment": "Two SQLs a week"}, headers=avinash)).json()
    assert answered["status"] == "to_ceo" and answered["comments"][-1]["kind"] == "answer"
    assert (await api.post(f"{BASE}/requests/{first}/ceo", json={"action": "approve"}, headers=ceo)).json()["status"] == "ready_to_do"
    second = await over("13000")
    await api.post(f"{BASE}/requests/{second}/approve", json={}, headers=raghav)
    assert (await api.post(f"{BASE}/requests/{second}/ceo", json={"action": "reject", "comment": "Not this quarter"}, headers=ceo)).json()["status"] == "rejected"
    assert (await api.get(f"{BASE}/requests", params={"tab": "done"}, headers=raghav)).json()["counts"]["done"] == 1  # a rejected one is closed with the done ones


async def test_a_bad_month_or_amount_is_refused_and_the_writer_cannot_decide_their_own(api, db_session):
    ceo, raghav, avinash, _, _ = await _people(db_session)
    assert (await api.post(f"{BASE}/requests", json={"channel": "Meta Ads", "month": "Dec 2026", "to_amount": "100", "reason": "x"}, headers=avinash)).status_code == 422
    assert (await api.post(f"{BASE}/requests", json={"channel": "Meta Ads", "month": "2026-12", "to_amount": "-5", "reason": "x"}, headers=avinash)).status_code == 422
    assert (await api.post(f"{BASE}/requests", json={"channel": "Meta Ads", "month": "2026-12", "to_amount": "100", "reason": " "}, headers=avinash)).status_code == 422
    mine = (await api.post(f"{BASE}/requests", json={"channel": "Meta Ads", "month": "2026-12", "to_amount": "100", "reason": "Test"}, headers=raghav)).json()
    await api.post(f"{BASE}/requests/{mine['id']}/submit", headers=raghav)
    assert (await api.post(f"{BASE}/requests/{mine['id']}/approve", json={}, headers=raghav)).status_code == 403  # an admin does not approve their own request
    assert Decimal((await api.post(f"{BASE}/requests/{mine['id']}/approve", json={}, headers=ceo)).json()["to_amount"]) == Decimal("100.00")


async def test_a_request_says_whether_it_is_the_readers_own(api, db_session):
    _, raghav, avinash, _, _ = await _people(db_session)
    made = (await api.post(f"{BASE}/requests", json={"channel": "Meta Ads", "month": "2026-12", "to_amount": "100", "reason": "Test"}, headers=avinash)).json()
    assert made["mine"] is True and (await api.get(f"{BASE}/requests/{made['id']}", headers=raghav)).json()["mine"] is False
    assert [i["mine"] for i in (await api.get(f"{BASE}/requests", headers=avinash)).json()["items"]] == [True]
