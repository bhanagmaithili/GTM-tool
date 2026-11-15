"""Marketing attribution: the cohort grouped by the UTM fields a lead came in with, totals equal to the funnel."""
from __future__ import annotations

import json
from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_prospect, make_user, token_for


async def _lead(db_session, name, utm, **columns):
    now = utc_now_naive()
    # Raw SQL value: the column is JSONB and a text parameter needs the cast.
    account = await make_account(db_session, name=name, lead_origin="marketing", marketing_added_at=now - timedelta(days=2), **columns)
    if utm is not None:
        from sqlalchemy import text

        await db_session.execute(text("UPDATE companies SET marketing_attribution = CAST(:v AS jsonb) WHERE id = :id"), {"v": json.dumps(utm), "id": account})
    return account


async def _world(db_session):
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    now = utc_now_naive()
    first = await _lead(db_session, "LI one", {"utm_source": "LinkedIn", "utm_medium": "paid", "utm_campaign": "q4"}, sdr_id=sdr)
    person = await make_prospect(db_session, first, lead_origin="marketing")
    await add_activity(db_session, type="call", contact_id=person, created_at=now - timedelta(days=1))
    await insert_row(db_session, "company_stage_milestones", company_id=first, deal_id=None, milestone_key="closed_won", first_reached_at=now - timedelta(hours=5), created_at=now, updated_at=now)
    await _lead(db_session, "LI two", {"utm_source": " linkedin ", "utm_medium": "organic"})
    await _lead(db_session, "Google", {"utm_source": "google", "utm_medium": "paid", "utm_campaign": "q4"})
    await _lead(db_session, "Blank value", {"utm_source": "  ", "landing_page_url": "https://x.test"})
    await _lead(db_session, "Nothing", None)
    return token_for(sdr)


async def _rows(api, token, by, days=30):
    body = (await api.get("/api/v2/marketing/attribution", params={"days": days, "by": by}, headers=bearer(token))).json()
    return {row["label"]: row for row in body["rows"]}, body


async def test_leads_group_by_source_with_a_not_tracked_row(api, db_session):
    token = await _world(db_session)

    rows, body = await _rows(api, token, "source")

    assert [row["label"] for row in body["rows"]] == ["LinkedIn", "google", "Not tracked"]
    linkedin = rows["LinkedIn"]
    assert (linkedin["value"], linkedin["leads"], linkedin["assigned"], linkedin["first_touch"], linkedin["demos"], linkedin["converted"]) == ("linkedin", 2, 1, 1, 1, 1)
    assert (rows["Not tracked"]["value"], rows["Not tracked"]["leads"]) == ("", 2)


async def test_totals_equal_the_funnel_for_every_grouping(api, db_session):
    token = await _world(db_session)
    summary = (await api.get("/api/v2/marketing/summary", params={"days": 30}, headers=bearer(token))).json()
    funnel = {step["key"]: step["count"] for step in summary["funnel"]}

    for by in ("source", "medium", "campaign", "content"):
        _, body = await _rows(api, token, by)
        assert sum(row["leads"] for row in body["rows"]) == funnel["added"] == 5
        assert sum(row["assigned"] for row in body["rows"]) == funnel["assigned"]
        assert sum(row["first_touch"] for row in body["rows"]) == funnel["touched"]
        assert sum(row["demos"] for row in body["rows"]) == funnel["demo_scheduled"]
        assert sum(row["converted"] for row in body["rows"]) == funnel["closed_won"]


async def test_medium_and_campaign_and_untracked_content(api, db_session):
    token = await _world(db_session)

    mediums, _ = await _rows(api, token, "medium")
    campaigns, _ = await _rows(api, token, "campaign")
    content, body = await _rows(api, token, "content")

    assert (mediums["paid"]["leads"], mediums["organic"]["leads"], mediums["Not tracked"]["leads"]) == (2, 1, 2)
    assert (campaigns["q4"]["leads"], campaigns["Not tracked"]["leads"]) == (2, 3)
    assert [row["label"] for row in body["rows"]] == ["Not tracked"] and content["Not tracked"]["leads"] == 5


async def test_an_unknown_grouping_is_rejected(api, db_session):
    token = await _world(db_session)

    response = await api.get("/api/v2/marketing/attribution", params={"by": "nope"}, headers=bearer(token))

    assert response.status_code == 422
