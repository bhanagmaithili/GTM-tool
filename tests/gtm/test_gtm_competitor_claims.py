"""Competitor claims library (A2-1, phase 1): a draft until the product reviewer or an admin approves it, six-month default expiry, expired is not usable, wording changes reopen, Marketing only."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from gtm.modules.competitor_claims import service
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_client_facts import _marketer

URL = "/api/v2/competitor-claims"
SETTINGS = "/api/v2/content-pieces/settings"
SOURCE = "https://competitor.example/pricing"


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), workspace.HEADER: "marketing"}


def _claim(**over):
    return {"competitor": "Rival Co", "claim": "Rival Co charges per seat", "source_url": SOURCE, "evidence": "Pricing page, 17 Nov", **over}


def test_the_default_end_date_is_six_months_on_and_stops_at_the_end_of_a_short_month():
    assert service.six_months_after(date(2026, 11, 17)) == date(2027, 5, 17)
    assert service.six_months_after(date(2026, 8, 31)) == date(2027, 2, 28)
    assert service.six_months_after(date(2026, 1, 31)) == date(2026, 7, 31)


async def test_an_expired_claim_is_not_usable_and_not_approvable_and_a_new_one_ends_six_months_after_it_was_seen(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    seen = date.today() - timedelta(days=400)
    old = (await api.post(URL, headers=mine, json=_claim(seen_on=seen.isoformat(), expires_on=(date.today() - timedelta(days=1)).isoformat()))).json()
    assert (old["status"], old["usable"]) == ("draft", False)
    refused = await api.post(f"{URL}/{old['id']}/approve", headers=admin)
    assert refused.status_code == 422 and "already expired" in refused.text  # an admin cannot approve it either: change its end date first

    fresh = (await api.post(URL, headers=mine, json=_claim(seen_on="2026-11-17"))).json()
    assert fresh["expires_on"] == "2027-05-17" and fresh["usable"] is False  # a draft is never usable
    assert (await api.post(f"{URL}/{fresh['id']}/approve", headers=admin)).json()["usable"] is True
    await db_session.execute(text("UPDATE competitor_claims SET expires_on = :d WHERE id = :id"), {"d": date.today() - timedelta(days=1), "id": fresh["id"]})
    await db_session.commit()
    got = (await api.get(f"{URL}/{fresh['id']}", headers=mine)).json()
    assert (got["status"], got["recorded_status"], got["usable"]) == ("expired", "approved", False)


async def test_only_the_product_reviewer_or_an_admin_approves_and_never_the_author_unless_an_admin(api, db_session):
    author, mine = await _marketer(db_session)
    _, other = await _marketer(db_session)
    _, admin = await _admin(db_session)
    claim = (await api.post(URL, headers=mine, json=_claim())).json()
    assert claim["can_approve"] is False
    for who in (mine, other):  # nobody is named for the product role yet: no marketer can approve
        got = await api.post(f"{URL}/{claim['id']}/approve", headers=who)
        assert got.status_code in (403, 409), got.text
    assert "Nobody is named" in (await api.post(f"{URL}/{claim['id']}/approve", headers=other)).text

    reviewer, reviewer_h = await _marketer(db_session, "marketing_head")
    assert (await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": str(reviewer)}})).status_code == 200
    assert (await api.get(f"{URL}/{claim['id']}", headers=reviewer_h)).json()["can_approve"] is True
    assert (await api.post(f"{URL}/{claim['id']}/approve", headers=other)).status_code == 403  # a marketer who is not the product reviewer
    assert (await api.post(f"{URL}/{claim['id']}/approve", headers=mine)).status_code == 403  # the author, not the reviewer
    done = await api.post(f"{URL}/{claim['id']}/approve", headers=reviewer_h)
    assert done.status_code == 200 and (done.json()["status"], done.json()["approved_by"]["id"]) == ("approved", str(reviewer))
    assert author != reviewer

    own = (await api.post(URL, headers=reviewer_h, json=_claim(claim="Rival Co has no API"))).json()  # the reviewer's own claim
    assert (await api.post(f"{URL}/{own['id']}/approve", headers=reviewer_h)).status_code == 409  # someone else has to approve it
    assert (await api.post(f"{URL}/{own['id']}/approve", headers=admin)).status_code == 200  # an admin may approve it, as with facts


async def test_a_claim_needs_its_source_to_be_approved(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    bare = (await api.post(URL, headers=mine, json={"competitor": "Rival Co", "claim": "Rival Co is slow"})).json()
    got = await api.post(f"{URL}/{bare['id']}/approve", headers=admin)
    assert got.status_code == 422 and "source" in got.text
    await api.patch(f"{URL}/{bare['id']}", headers=mine, json={"source_url": SOURCE})
    assert (await api.post(f"{URL}/{bare['id']}/approve", headers=admin)).status_code == 200


async def test_changing_what_an_approved_claim_says_reopens_it_but_evidence_does_not_and_retired_is_final(api, db_session):
    _, mine = await _marketer(db_session)
    _, admin = await _admin(db_session)
    claim = (await api.post(URL, headers=mine, json=_claim())).json()
    assert (await api.post(f"{URL}/{claim['id']}/approve", headers=admin)).status_code == 200

    quiet = (await api.patch(f"{URL}/{claim['id']}", headers=mine, json={"evidence": "Screenshot saved"})).json()
    assert (quiet["status"], quiet["usable"]) == ("approved", True)  # evidence is not what the approval covers
    for change in ({"claim": "Rival Co charges per user"}, {"source_url": SOURCE + "/2"}, {"competitor": "Rival Inc"}, {"expires_on": (date.today() + timedelta(days=90)).isoformat()}):
        assert (await api.post(f"{URL}/{claim['id']}/approve", headers=admin)).status_code in (200, 409)
        again = (await api.patch(f"{URL}/{claim['id']}", headers=mine, json=change)).json()
        assert (again["status"], again["usable"], again["approved_by"]) == ("draft", False, None), change
        await api.post(f"{URL}/{claim['id']}/approve", headers=admin)
    kinds = [e["kind"] for e in (await api.get(f"{URL}/{claim['id']}", headers=mine)).json()["events"]]
    assert "reopened" in kinds and kinds[0] == "created"

    reset = (await api.patch(f"{URL}/{claim['id']}", headers=mine, json={"expires_on": None})).json()
    assert reset["expires_on"] == service.six_months_after(date.fromisoformat(reset["seen_on"])).isoformat()  # null puts the end date back to its default

    assert (await api.post(f"{URL}/{claim['id']}/retire", headers=mine, json={"reason": "Rival changed pricing"})).json()["status"] == "retired"
    assert (await api.patch(f"{URL}/{claim['id']}", headers=mine, json={"claim": "x"})).status_code == 409
    assert (await api.post(f"{URL}/{claim['id']}/approve", headers=admin)).status_code == 409


async def test_the_list_filters_and_the_picker_lists_each_competitor_once(api, db_session):
    _, mine = await _marketer(db_session)
    await api.post(URL, headers=mine, json=_claim())
    await api.post(URL, headers=mine, json=_claim(claim="Rival Co has no API"))
    await api.post(URL, headers=mine, json=_claim(competitor="Other Ltd", claim="Other Ltd is slow"))
    assert (await api.get(f"{URL}/competitors", headers=mine)).json() == ["Other Ltd", "Rival Co"]
    assert len((await api.get(f"{URL}?competitor=rival co", headers=mine)).json()) == 2
    assert (await api.get(f"{URL}?status=approved", headers=mine)).json() == []


async def test_nobody_outside_marketing_can_read_or_touch_a_claim_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    cid = (await api.post(URL, headers=mine, json=_claim())).json()["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(URL, headers=headers), await api.get(f"{URL}/competitors", headers=headers), await api.post(URL, headers=headers, json=_claim()),
                await api.get(f"{URL}/{cid}", headers=headers), await api.patch(f"{URL}/{cid}", headers=headers, json={"claim": "x"}),
                await api.post(f"{URL}/{cid}/approve", headers=headers), await api.post(f"{URL}/{cid}/retire", headers=headers, json={}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 7, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    untouched = (await api.get(f"{URL}/{cid}", headers=mine)).json()
    assert (untouched["status"], untouched["claim"]) == ("draft", "Rival Co charges per seat")
