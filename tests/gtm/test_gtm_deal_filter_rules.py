"""The Pipeline's filters say what's true (audit of 2026-11-02): what each one counts, and how a deal's source is worked out."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest

from gtm.modules.deals.origin import source_of
from gtm.modules.intent.vocabulary import JUNK_TAG
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_user, token_for

TODAY = date.today()


async def _names(api, token, query: str = "") -> set[str]:
    response = await api.get(f"/api/v2/deals?tz=UTC{query}", headers=bearer(token))
    assert response.status_code == 200
    return {item["name"] for item in response.json()["items"]}


async def _summary(api, token) -> dict:
    return (await api.get("/api/v2/deals?tz=UTC", headers=bearer(token))).json()["summary"]


@pytest.fixture
async def scene(db_session):
    me = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Acme", domain="acme.example")
    return token_for(me, "admin"), account


async def test_an_sdr_who_no_longer_exists_counts_as_unassigned(api, db_session, scene):
    token, account = scene
    sdr = await make_user(db_session, role="sdr", name="Sam")
    await make_deal(db_session, account, name="Has an SDR", sdr_id=sdr)
    await make_deal(db_session, account, name="Nobody", sdr_id=None)
    await make_deal(db_session, account, name="Gone", sdr_id=uuid.uuid4())
    assert await _names(api, token, "&sdr=__unassigned__") == {"Nobody", "Gone"}
    assert await _names(api, token, f"&sdr={sdr}") == {"Has an SDR"}


async def test_close_date_passed_counts_only_stages_that_show_a_close_date(api, db_session, scene):
    token, account = scene
    past = TODAY - timedelta(days=5)
    await make_deal(db_session, account, name="Real", stage="qualified_lead", close_date=past)
    await make_deal(db_session, account, name="Not yet shown", stage="demo_done", close_date=past)
    await make_deal(db_session, account, name="Parked", stage="reprospect", close_date=past)
    await make_deal(db_session, account, name="Closed", stage="closed_lost", close_date=past)
    await make_deal(db_session, account, name="Future", stage="qualified_lead", close_date=TODAY + timedelta(days=5))
    assert await _names(api, token, "&close_passed=true") == {"Real"}
    assert (await _summary(api, token))["overdue_close"] == 1


async def test_committed_counts_open_deals_only(api, db_session, scene):
    token, account = scene
    await make_deal(db_session, account, name="Open", stage="qualified_lead", commit_to_deal=True)
    await make_deal(db_session, account, name="Lost", stage="closed_lost", commit_to_deal=True)
    await make_deal(db_session, account, name="Won", stage="closed_won", commit_to_deal=True)
    await make_deal(db_session, account, name="Not committed", stage="qualified_lead")
    assert await _names(api, token, "&committed=true") == {"Open"}
    assert (await _summary(api, token))["committed"] == 1


async def test_no_date_leaves_out_stages_that_have_not_got_to_a_meeting(api, db_session, scene):
    token, account = scene
    await make_deal(db_session, account, name="Should have one", stage="demo_done")
    await make_deal(db_session, account, name="MQL", stage="new_stage_18")
    await make_deal(db_session, account, name="Reprospect", stage="reprospect")
    await make_deal(db_session, account, name="Closed", stage="closed_lost")
    await make_deal(db_session, account, name="Dated", stage="demo_done", close_date_est=TODAY)
    assert await _names(api, token, "&close=missing") == {"Should have one"}
    assert (await _summary(api, token))["missing_close"] == 1


async def test_a_source_that_is_not_on_the_list_can_be_found_as_unknown(api, db_session, scene):
    token, account = scene
    await make_deal(db_session, account, name="Outbound", source="outbound")
    await make_deal(db_session, account, name="Old import", source="clickup_import")
    await make_deal(db_session, account, name="Old cycle", source="deal_cycle")
    await make_deal(db_session, account, name="Blank", source=None)
    assert await _names(api, token, "&source=unknown") == {"Old import", "Old cycle", "Blank"}
    assert await _names(api, token, "&source=outbound") == {"Outbound"}


async def test_a_deal_with_no_priority_can_be_found(api, db_session, scene):
    token, account = scene
    await make_deal(db_session, account, name="P0", priority_tag="P0")
    await make_deal(db_session, account, name="None", priority_tag=None)
    assert await _names(api, token, "&priority=unassigned") == {"None"}
    assert await _names(api, token, "&priority=P0&priority=unassigned") == {"P0", "None"}


async def test_a_lead_marked_junk_can_be_found_without_the_tags_filter(api, db_session, scene):
    token, account = scene
    await make_deal(db_session, account, name="Junk", stage="new_stage_18", tags=[JUNK_TAG])
    await make_deal(db_session, account, name="Lead", stage="new_stage_18", is_marketing_lead=True, marketing_source="linkedin_ads")
    assert await _names(api, token, "&marketing=__junk__") == {"Junk"}
    assert await _names(api, token, "&marketing=linkedin_ads") == {"Lead"}


async def test_needs_attention_is_a_late_next_step_or_a_client_waiting_and_my_day_keeps_its_wider_net(api, db_session):
    ae = await make_user(db_session, role="ae", name="Ada")
    token = token_for(ae, "ae")
    account = await make_account(db_session, name="Acme", domain="acme.example", assigned_to_id=ae)
    now = datetime.utcnow()

    async def deal(name, **columns):
        return await make_deal(db_session, account, name=name, stage="demo_done", assigned_to_id=ae, next_step="Call them", **columns)

    await deal("Late", next_step_due_at=now - timedelta(days=2))
    await deal("On time", next_step_due_at=now + timedelta(days=2))
    waiting = await deal("Waiting")
    await add_activity(db_session, deal_id=waiting, type="email", source="gmail", email_from="dana@buyer.example", email_to="ada@beacon.li", created_at=now - timedelta(days=3))
    await make_deal(db_session, account, name="No next step", stage="demo_done", assigned_to_id=ae)
    await make_deal(db_session, account, name="Closed and late", stage="closed_lost", assigned_to_id=ae, next_step_due_at=now - timedelta(days=2))

    assert await _names(api, token, "&needs_attention=true") == {"Late", "Waiting"}
    assert (await _summary(api, token))["needs_attention"] == 2
    day = (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token))).json()
    assert {"Late", "Waiting", "No next step"} <= {row["name"] for row in day["deals"]}


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ({"chosen": "referral"}, "referral"),
        ({"chosen": "partner", "marketing": True, "channel": "events:SaaStr"}, "partner"),
        ({"chosen": "inbound"}, "outbound"),  # a rep can't say this one, so it's worked out
        ({"marketing": True, "channel": "events:SaaStr"}, "event"),
        ({"marketing": True, "channel": "events"}, "event"),
        ({"marketing": True, "channel": "linkedin_ads"}, "inbound"),
        ({"marketing": True}, "inbound"),
        ({"booked_from": "Call"}, "cold_call"),
        ({"booked_from": "LinkedIn"}, "linkedin"),
        ({"booked_from": "Email"}, "outbound"),
        ({}, "outbound"),
    ],
)
def test_a_deals_source_comes_from_where_it_came_from(given, expected):
    assert source_of(**given) == expected
