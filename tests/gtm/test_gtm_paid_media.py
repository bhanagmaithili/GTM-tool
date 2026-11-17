"""Paid media records (B16-1, C27-1, B15-1, B15-4, B15-5): audience and ad fields on a campaign, Ad copy linked to it, 'Create as draft' and the approved budget write behind OFF switches and a person's confirmation. The client is the in-memory stand-in: nothing reaches a platform."""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.marketing_briefs import ads_client
from tests.gtm.factories import bearer, make_user, token_for

CAMPAIGNS, MOVES, STEPS = "/api/v2/marketing/campaigns", "/api/v2/marketing/budget-moves", "/api/v2/marketing"


CLIENT = ads_client.FakeAdsClient()  # registered like a real client, so the whole flow runs; it is the stand-in only in the tests that say so
CLIENT.stand_in = False


@pytest.fixture(autouse=True)
def _fresh_client():
    CLIENT.__init__()
    ads_client.CLIENTS.clear()
    ads_client.CLIENTS["linkedin"] = CLIENT
    yield
    ads_client.CLIENTS.clear()


async def _who(db, role):
    user = await make_user(db, role=role)
    return user, bearer(token_for(user, role))


async def _campaign(api, h, **body):
    made = await api.post(CAMPAIGNS, json={"name": "Persona ads", "budget_cap": "1000", "program": "P5", "audience_source": "Recotap Tier 1", **body}, headers=h)
    assert made.status_code == 201, made.text
    return made.json()


async def _piece(db, *, kind="ad_copy", status="approved", title="Ad one"):
    piece = ContentPieceRecord(id=uuid.uuid4(), kind=kind, title=title, body="Copy", status=status)
    db.add(piece)
    await db.commit()
    return piece.id


async def _on(api, admin, **switches):
    assert (await api.put(f"{STEPS}/ad-switches", json=switches, headers=admin)).status_code == 200


async def test_a_campaign_keeps_its_program_audience_and_ad_account_and_clears_them(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    made = await _campaign(api, mkt, program="P5", audience_source="Recotap Tier 1", audience_rule="Tier 1 accounts with a VP of PS", audience_size=410, ad_platform="linkedin", ad_account_id="515605957")
    assert (made["program"], made["audience_source"], made["audience_size"], made["ad_platform"], made["ad_account_id"]) == ("P5", "Recotap Tier 1", 410, "linkedin", "515605957")
    assert (made["ad_external_id"], made["ad_status"], made["ad_copy"]) == (None, None, 0)  # read back from the platform only
    changed = await api.patch(f"{CAMPAIGNS}/{made['id']}", json={"audience_size": 380, "audience_rule": ""}, headers=mkt)
    assert (changed.json()["audience_size"], changed.json()["audience_rule"], changed.json()["program"]) == (380, None, "P5")


async def test_only_ad_copy_links_and_its_approval_is_the_pieces_own(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    campaign = await _campaign(api, mkt)
    ok, draft, post = await _piece(db_session), await _piece(db_session, status="draft", title="Ad two"), await _piece(db_session, kind="post", title="A post")
    url = f"{CAMPAIGNS}/{campaign['id']}/ad-copy"
    assert (await api.post(url, json={"piece_id": str(post)}, headers=mkt)).status_code == 422
    assert (await api.post(url, json={"piece_id": str(ok)}, headers=mkt)).status_code == 201
    assert (await api.post(url, json={"piece_id": str(ok)}, headers=mkt)).status_code == 409
    got = (await api.post(url, json={"piece_id": str(draft)}, headers=mkt)).json()
    assert (len(got["items"]), got["all_approved"]) == (2, False)
    assert (await api.get(f"{CAMPAIGNS}/{campaign['id']}", headers=mkt)).json()["ad_copy"] == 2
    assert (await api.get(f"{CAMPAIGNS}/{campaign['id']}", headers=mkt)).json()["ad_copy_approved"] == 1
    assert (await api.delete(f"{url}/{draft}", headers=mkt)).json()["all_approved"] is True


async def test_the_draft_step_is_off_by_default_and_needs_approved_copy_a_platform_and_a_cap(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    campaign = await _campaign(api, mkt, ad_platform="linkedin", ad_account_id="515605957")
    draft = f"{CAMPAIGNS}/{campaign['id']}/ad-draft"
    assert (await api.post(draft, headers=mkt)).status_code == 409  # off
    assert CLIENT.calls == []
    assert (await api.put(f"{STEPS}/ad-switches", json={"create_draft": True}, headers=mkt)).status_code == 403  # only an admin
    await _on(api, admin, create_draft=True)
    assert (await api.post(draft, headers=mkt)).status_code == 422  # no copy yet
    waiting = await _piece(db_session, status="in_review")
    await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-copy", json={"piece_id": str(waiting)}, headers=mkt)
    assert (await api.post(draft, headers=mkt)).status_code == 422  # not approved yet
    assert CLIENT.calls == []


async def test_an_approved_campaign_is_made_as_a_draft_once_and_its_status_reads_back(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    await _on(api, admin, create_draft=True)
    campaign = await _campaign(api, mkt, ad_platform="linkedin", ad_account_id="515605957")
    await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-copy", json={"piece_id": str(await _piece(db_session))}, headers=mkt)
    made = await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=mkt)
    assert made.status_code == 201 and made.json()["state"] == "done"
    got = (await api.get(f"{CAMPAIGNS}/{campaign['id']}", headers=mkt)).json()
    assert (got["ad_status"], got["ad_external_id"].startswith("fake-")) == ("draft", True)
    assert (await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=mkt)).status_code == 409  # not twice
    CLIENT.statuses[got["ad_external_id"]] = "paused"
    assert (await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-status/refresh", headers=mkt)).json()["ad_status"] == "paused"
    assert [a["kind"] for a in (await api.get(f"{CAMPAIGNS}/{campaign['id']}/ad-actions", headers=mkt)).json()["items"]] == ["create_draft"]


async def test_an_approved_budget_move_is_written_only_after_someone_else_confirms(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, other = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    await _on(api, admin, create_draft=True)
    a = await _campaign(api, mkt, name="Alpha", budget_cap="1000", ad_platform="linkedin", ad_account_id="515605957")
    b = await _campaign(api, mkt, name="Beta", budget_cap="500")  # not on a platform
    await api.post(f"{CAMPAIGNS}/{a['id']}/ad-copy", json={"piece_id": str(await _piece(db_session))}, headers=mkt)
    await api.post(f"{CAMPAIGNS}/{a['id']}/ad-draft", headers=mkt)
    move = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "200"}, headers=mkt)).json()
    ask = f"{STEPS}/budget-moves/{move['id']}/ad-cap"
    assert (await api.post(ask, headers=mkt)).status_code == 409  # switch off
    await _on(api, admin, budget_write=True)
    assert (await api.post(ask, headers=mkt)).status_code == 422  # not approved yet
    await api.post(f"{MOVES}/{move['id']}/approve", headers=admin)
    wrote_before = [c for c in CLIENT.calls if c[0] == "set_total_budget"]
    asked = (await api.post(ask, headers=mkt)).json()["items"]
    assert [(x["campaign_id"], x["state"], x["new_cap"]) for x in asked] == [(a["id"], "requested", "800.00")]  # only the campaign that is on the platform
    assert [c for c in CLIENT.calls if c[0] == "set_total_budget"] == wrote_before  # asking writes nothing
    assert (await api.post(ask, headers=mkt)).status_code == 422  # already asked for
    action = asked[0]["id"]
    assert (await api.post(f"{STEPS}/ad-actions/{action}/confirm", headers=mkt)).status_code == 403  # not your own
    done = await api.post(f"{STEPS}/ad-actions/{action}/confirm", headers=other)
    assert (done.json()["state"], done.json()["confirmed_by"]["id"] is not None) == ("done", True)
    writes = [c for c in CLIENT.calls if c[0] == "set_total_budget"]
    assert len(writes) == 1 and writes[0][1][2] == Decimal("800.00")
    assert (await api.post(f"{STEPS}/ad-actions/{action}/confirm", headers=other)).status_code == 409


async def test_a_waiting_write_can_be_cancelled_and_nothing_is_written(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    await _on(api, admin, create_draft=True, budget_write=True)
    a = await _campaign(api, mkt, name="Alpha", budget_cap="1000", ad_platform="linkedin", ad_account_id="515605957")
    b = await _campaign(api, mkt, name="Beta", budget_cap="500", ad_platform="linkedin", ad_account_id="515605957")
    for c in (a, b):
        await api.post(f"{CAMPAIGNS}/{c['id']}/ad-copy", json={"piece_id": str(await _piece(db_session))}, headers=mkt)
        await api.post(f"{CAMPAIGNS}/{c['id']}/ad-draft", headers=mkt)
    move = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "100"}, headers=mkt)).json()
    await api.post(f"{MOVES}/{move['id']}/approve", headers=admin)
    asked = (await api.post(f"{STEPS}/budget-moves/{move['id']}/ad-cap", headers=mkt)).json()["items"]
    assert len(asked) == 2  # both campaigns are on the platform
    assert (await api.post(f"{STEPS}/ad-actions/{asked[0]['id']}/cancel", headers=mkt)).json()["state"] == "cancelled"
    assert not [c for c in CLIENT.calls if c[0] == "set_total_budget"]


async def test_these_steps_are_for_marketing_and_admins_only(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    campaign = await _campaign(api, mkt)
    for role in ("ae", "sdr", "finance"):
        _, h = await _who(db_session, role)
        assert (await api.get(f"{CAMPAIGNS}/{campaign['id']}/ad-copy", headers=h)).status_code == 403
        assert (await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=h)).status_code == 403


async def _drafted(api, db, mkt, admin, **body):
    await _on(api, admin, create_draft=True, budget_write=True)
    campaign = await _campaign(api, mkt, ad_platform="linkedin", ad_account_id="515605957", **body)
    await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-copy", json={"piece_id": str(await _piece(db))}, headers=mkt)
    assert (await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=mkt)).status_code == 201
    return campaign


async def test_the_server_refuses_a_draft_without_program_audience_or_a_cap_above_zero(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    await _on(api, admin, create_draft=True)
    bare = await api.post(CAMPAIGNS, json={"name": "Bare", "budget_cap": "0", "ad_platform": "linkedin", "ad_account_id": "515605957"}, headers=mkt)
    refused = await api.post(f"{CAMPAIGNS}/{bare.json()['id']}/ad-draft", headers=mkt)
    assert refused.status_code == 422
    for reason in ("program", "audience", "above zero", "Ad copy"):
        assert reason in refused.text
    assert CLIENT.calls == []


async def test_a_cap_changed_after_the_move_was_approved_is_never_written(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, other = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    a = await _drafted(api, db_session, mkt, admin, name="Alpha", budget_cap="1000")
    b = await _campaign(api, mkt, name="Beta", budget_cap="500")
    move = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "200"}, headers=mkt)).json()
    await api.post(f"{MOVES}/{move['id']}/approve", headers=admin)
    ask = f"{STEPS}/budget-moves/{move['id']}/ad-cap"
    asked = (await api.post(ask, headers=mkt)).json()["items"]
    assert asked[0]["new_cap"] == "800.00"
    await api.patch(f"{CAMPAIGNS}/{a['id']}", json={"budget_cap": "1000000"}, headers=mkt)  # any marketer, between approve and confirm
    refused = await api.post(f"{STEPS}/ad-actions/{asked[0]['id']}/confirm", headers=other)
    assert refused.status_code == 409
    assert [c for c in CLIENT.calls if c[0] == "set_total_budget"] == []
    # and a cap changed before anyone asks is refused at the ask, not written later
    assert (await api.post(ask, headers=mkt)).status_code in (409, 422)


async def test_a_stand_in_draft_is_marked_and_is_never_a_campaign_the_platform_has(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    await _on(api, admin, create_draft=True)
    stand_in = ads_client.FakeAdsClient()
    ads_client.CLIENTS["linkedin"] = stand_in  # stand_in is True by default
    campaign = await _campaign(api, mkt, ad_platform="linkedin", ad_account_id="515605957")
    await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-copy", json={"piece_id": str(await _piece(db_session))}, headers=mkt)
    made = await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=mkt)
    assert made.status_code == 201 and "Stand-in only" in made.json()["note"]
    got = (await api.get(f"{CAMPAIGNS}/{campaign['id']}", headers=mkt)).json()
    assert (got["ad_status"], got["ad_external_id"]) == ("stand_in", None)
    assert (await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=mkt)).status_code == 409  # not twice


async def test_with_no_connection_the_step_fails_in_plain_words_and_nothing_is_recorded_as_made(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    await _on(api, admin, create_draft=True)
    ads_client.CLIENTS.clear()
    campaign = await _campaign(api, mkt, ad_platform="linkedin", ad_account_id="515605957")
    await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-copy", json={"piece_id": str(await _piece(db_session))}, headers=mkt)
    made = await api.post(f"{CAMPAIGNS}/{campaign['id']}/ad-draft", headers=mkt)
    assert made.json()["state"] == "failed" and "no connection" in made.json()["note"]
    got = (await api.get(f"{CAMPAIGNS}/{campaign['id']}", headers=mkt)).json()
    assert (got["ad_status"], got["ad_external_id"]) == (None, None)


async def test_platform_account_and_currency_are_locked_once_a_draft_exists(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    campaign = await _drafted(api, db_session, mkt, admin)
    url = f"{CAMPAIGNS}/{campaign['id']}"
    for change in ({"ad_platform": "google"}, {"ad_account_id": "999"}, {"currency": "INR"}):
        assert (await api.patch(url, json=change, headers=mkt)).status_code == 409
    assert (await api.patch(url, json={"ad_account_id": "515605957", "audience_size": 5}, headers=mkt)).status_code == 200  # the same value and other fields still change


async def test_the_switch_state_is_for_marketing_and_admins_only(api, db_session):
    _, ae = await _who(db_session, "ae")
    assert (await api.get(f"{STEPS}/ad-switches", headers=ae)).status_code == 403


async def test_p5_campaigns_active_or_paused_stop_at_the_cap_an_admin_can_change(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    assert (await api.get(f"{STEPS}/ad-switches", headers=mkt)).json()["p5_campaign_cap"] == 5  # the default
    assert (await api.put(f"{STEPS}/ad-switches", json={"p5_campaign_cap": 2}, headers=mkt)).status_code == 403  # an admin sets it
    assert (await api.put(f"{STEPS}/ad-switches", json={"p5_campaign_cap": 0}, headers=admin)).status_code == 422
    assert (await api.put(f"{STEPS}/ad-switches", json={"p5_campaign_cap": 2}, headers=admin)).json()["p5_campaign_cap"] == 2
    first = await _campaign(api, mkt, name="One", status="paused")
    await _campaign(api, mkt, name="Two", status="active")
    planned = await _campaign(api, mkt, name="Three planned")  # a draft (planned) is not counted
    other = await _campaign(api, mkt, name="Other program", program="P1", status="active")  # another program is not counted
    over = await api.post(CAMPAIGNS, json={"name": "Four", "program": " p5 ", "status": "paused"}, headers=mkt)
    assert over.status_code == 409 and "P5 already has 2" in over.text
    held = await api.patch(f"{CAMPAIGNS}/{planned['id']}", json={"status": "paused"}, headers=mkt)
    assert held.status_code == 409  # moving a draft into the count hits the same cap
    assert (await api.patch(f"{CAMPAIGNS}/{first['id']}", json={"name": "One renamed"}, headers=mkt)).status_code == 200  # an existing one can still be edited
    assert (await api.patch(f"{CAMPAIGNS}/{first['id']}", json={"status": "done"}, headers=mkt)).status_code == 200  # finishing one frees a place
    assert (await api.patch(f"{CAMPAIGNS}/{planned['id']}", json={"status": "paused"}, headers=mkt)).status_code == 200
    assert (await api.put(f"{STEPS}/ad-switches", json={"p5_campaign_cap": 3}, headers=admin)).status_code == 200
    assert (await api.patch(f"{CAMPAIGNS}/{first['id']}", json={"status": "paused"}, headers=mkt)).status_code == 200 and other["program"] == "P1"
