"""Approved client facts (Marketing, P-27): any account or a typed customer, approval by someone else, only approved and unexpired facts usable, a Studio run sees the confirmed flag, Marketing only."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/client-facts"
SOURCE = "https://mail.example/t/42"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co"):
    account = await make_account(session, name=name)
    await make_deal(session, account, stage="closed_won")
    return account


def _fact(account, **over):
    return {"account_id": str(account), "claim": "Cut onboarding from 14 to 6 weeks", "value": "6 weeks", "source_url": SOURCE, **over}


async def test_a_fact_about_any_account_starts_as_a_draft_that_cannot_be_used(api, db_session):
    _, mine = await _marketer(db_session)
    customer, other = await _customer(db_session), await make_account(db_session, name="Not Yet Inc")
    assert (await api.post(URL, headers=mine, json=_fact(other))).status_code == 201  # no Closed Won deal needed: any account
    assert [c["name"] for c in (await api.get(f"{URL}/customers?q=enc", headers=mine)).json()] == ["Encore Co"]
    assert {c["name"] for c in (await api.get(f"{URL}/customers?q=Inc", headers=mine)).json()} == {"Not Yet Inc"}

    made = await api.post(URL, headers=mine, json=_fact(customer))
    assert made.status_code == 201, made.text
    body = made.json()
    assert (body["status"], body["usable"], body["approved_by"]) == ("draft", False, None) and [e["kind"] for e in body["events"]] == ["created"]
    check = (await api.post(f"{URL}/use-check", headers=mine, json={"fact_ids": [body["id"]]})).json()
    assert check["ok"] is False and "isn't approved yet" in check["reasons"][0]


async def test_approval_needs_figure_and_source_and_someone_other_than_the_author_but_an_admin_may_approve_their_own(api, db_session):
    author, mine = await _marketer(db_session)
    other, theirs = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    customer = await _customer(db_session)

    bare = (await api.post(URL, headers=mine, json={"account_id": str(customer), "claim": "Loved us"})).json()
    assert (await api.post(f"{URL}/{bare['id']}/approve", headers=theirs)).status_code == 422  # no figure
    await api.patch(f"{URL}/{bare['id']}", headers=mine, json={"value": "NPS 70"})
    assert (await api.post(f"{URL}/{bare['id']}/approve", headers=theirs)).status_code == 422  # no source

    fact = (await api.post(URL, headers=mine, json=_fact(customer))).json()
    own = await api.post(f"{URL}/{fact['id']}/approve", headers=mine)
    assert own.status_code == 409 and "Someone else has to approve this" in own.text
    approved = await api.post(f"{URL}/{fact['id']}/approve", headers=theirs)
    assert approved.status_code == 200, approved.text
    assert (approved.json()["status"], approved.json()["usable"], approved.json()["approved_by"]["id"]) == ("approved", True, str(other))
    assert (await api.post(f"{URL}/{fact['id']}/approve", headers=theirs)).status_code == 409  # already approved
    assert (await api.post(f"{URL}/use-check", headers=mine, json={"fact_ids": [fact["id"]]})).json() == {"ok": True, "reasons": []}

    mine_too = (await api.post(URL, headers=admin_headers, json=_fact(customer, claim="Saved 200 hours"))).json()
    assert (await api.post(f"{URL}/{mine_too['id']}/approve", headers=admin_headers)).json()["status"] == "approved"  # an admin may approve their own

    named = (await api.post(URL, headers=mine, json=_fact(customer, claim="Third", approver_id=str(admin)))).json()
    assert (await api.post(f"{URL}/{named['id']}/approve", headers=theirs)).status_code == 403  # only the named approver or an admin
    assert (await api.post(f"{URL}/{named['id']}/approve", headers=admin_headers)).status_code == 200
    assert author != other


async def test_changing_an_approved_fact_reopens_it_expiry_ends_its_use_and_retired_is_final(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    customer = await _customer(db_session)
    fact = (await api.post(URL, headers=mine, json=_fact(customer))).json()
    fid = fact["id"]
    await api.post(f"{URL}/{fid}/approve", headers=theirs)

    note = (await api.patch(f"{URL}/{fid}", headers=mine, json={"notes": "from the QBR"})).json()
    assert note["status"] == "approved"  # a note is not what the approval covers
    changed = (await api.patch(f"{URL}/{fid}", headers=mine, json={"value": "5 weeks"})).json()
    assert (changed["status"], changed["usable"], changed["approved_by"]) == ("draft", False, None)
    kinds = [e["kind"] for e in changed["events"]]
    assert kinds == ["created", "approved", "changed", "changed", "reopened"] and "value: 6 weeks -> 5 weeks" in changed["events"][-2]["body"]
    assert len((await api.patch(f"{URL}/{fid}", headers=mine, json={"value": "5 weeks"})).json()["events"]) == len(changed["events"])  # nothing changed, nothing logged

    await api.post(f"{URL}/{fid}/approve", headers=theirs)
    yesterday = (utc_now_naive().date() - timedelta(days=1)).isoformat()
    lapsed = (await api.patch(f"{URL}/{fid}", headers=mine, json={"expires_on": yesterday})).json()  # a changed end date also needs a new approval
    assert lapsed["status"] == "draft"
    assert (await api.post(f"{URL}/{fid}/approve", headers=theirs)).status_code == 422  # already expired: change the date first
    await db_session.execute(text("UPDATE client_facts SET status = 'approved', expires_on = :d WHERE id = CAST(:id AS uuid)"), {"d": utc_now_naive().date() - timedelta(days=1), "id": fid})
    expired = (await api.get(f"{URL}/{fid}", headers=mine)).json()
    assert (expired["status"], expired["recorded_status"], expired["usable"]) == ("expired", "approved", False)
    assert "has expired" in (await api.post(f"{URL}/use-check", headers=mine, json={"fact_ids": [fid]})).json()["reasons"][0]

    retired = await api.post(f"{URL}/{fid}/retire", headers=mine, json={"reason": "Customer left"})
    assert retired.status_code == 200 and retired.json()["status"] == "retired" and retired.json()["events"][-1]["body"] == "Customer left"
    assert (await api.patch(f"{URL}/{fid}", headers=mine, json={"value": "x"})).status_code == 409
    assert (await api.post(f"{URL}/{fid}/retire", headers=mine, json={})).status_code == 409
    assert (await api.delete(f"{URL}/{fid}", headers=mine)).status_code == 405  # nothing is deleted: retire it


async def test_a_studio_run_gets_each_live_fact_with_its_confirmed_flag_and_an_unconfirmed_one_is_labelled(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    customer = await _customer(db_session)
    sure = (await api.post(URL, headers=mine, json=_fact(customer))).json()
    await api.post(f"{URL}/{sure['id']}/approve", headers=theirs)
    unsure = (await api.post(URL, headers=mine, json=_fact(customer, claim="Saved $2M", value="$2M"))).json()
    gone = (await api.post(URL, headers=mine, json=_fact(customer, claim="Old number"))).json()
    await api.post(f"{URL}/{gone['id']}/retire", headers=mine, json={})

    default = (await api.get(f"{URL}/for-studio?account_id={customer}", headers=mine)).json()
    assert [f["claim"] for f in default["facts"]] == ["Cut onboarding from 14 to 6 weeks"]  # approved only unless asked otherwise
    got = (await api.get(f"{URL}/for-studio?account_id={customer}&confirmed_only=false", headers=mine)).json()
    flags = {f["claim"]: (f["confirmed"], f["label"]) for f in got["facts"]}
    assert got["account"]["name"] == "Encore Co" and set(flags) == {"Cut onboarding from 14 to 6 weeks", "Saved $2M"}  # the retired one never reaches a run
    assert flags["Cut onboarding from 14 to 6 weeks"] == (True, "Confirmed")
    assert flags["Saved $2M"] == (False, "UNCONFIRMED: do not present as approved")
    assert unsure["status"] == "draft"


async def test_nobody_outside_marketing_can_read_or_touch_a_fact_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    customer = await _customer(db_session)
    fid = (await api.post(URL, headers=mine, json=_fact(customer))).json()["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(URL, headers=headers), await api.get(f"{URL}/customers", headers=headers), await api.get(f"{URL}/for-studio?account_id={customer}", headers=headers),
                await api.post(f"{URL}/use-check", headers=headers, json={"fact_ids": [fid]}), await api.post(URL, headers=headers, json=_fact(customer)),
                await api.get(f"{URL}/{fid}", headers=headers), await api.patch(f"{URL}/{fid}", headers=headers, json={"value": "9"}),
                await api.post(f"{URL}/{fid}/approve", headers=headers), await api.post(f"{URL}/{fid}/retire", headers=headers, json={}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 9, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    untouched = (await api.get(f"{URL}/{fid}", headers=mine)).json()
    assert (untouched["status"], untouched["value"]) == ("draft", "6 weeks")
