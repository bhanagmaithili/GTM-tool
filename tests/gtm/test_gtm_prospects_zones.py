"""Where someone is (spec 41): a time zone filter on Prospects, and the zone their time is shown in."""
from __future__ import annotations

from datetime import datetime

import pytest

from gtm.modules.prospects import repo, zones
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

# A Tuesday: 2:00 pm in New York, 11:00 am in Los Angeles, 7:00 pm in London, 12:30 am Wednesday in India.
TUESDAY = datetime(2026, 11, 3, 19, 0)


@pytest.mark.parametrize(("name", "region"), [
    ("America/Los_Angeles", "us_pacific"), ("America/Phoenix", "us_mountain"), ("America/Chicago", "us_central"), ("America/New_York", "us_eastern"), ("America/Indiana/Indianapolis", "us_eastern"),
    ("America/Toronto", "canada"), ("Europe/London", "uk_ireland"), ("Europe/Dublin", "uk_ireland"), ("Europe/Paris", "europe"), ("Asia/Kolkata", "india"), ("Asia/Calcutta", "india"),
    ("Asia/Singapore", "apac"), ("Australia/Sydney", "apac"), ("America/Sao_Paulo", "other"), (None, "unknown"), ("", "unknown"), ("Eastern time", "unknown"),
])  # fmt: skip
def test_each_zone_has_a_group(name, region):
    assert zones.region_of(name) == region


def test_working_hours_are_theirs():
    assert zones.working_now("America/New_York", TUESDAY) and zones.working_now("America/Los_Angeles", TUESDAY)
    assert not zones.working_now("Europe/London", TUESDAY) and not zones.working_now("Asia/Kolkata", TUESDAY)
    assert not zones.working_now("America/New_York", datetime(2026, 11, 7, 17, 0))  # A Saturday.


async def _people(db_session):
    account = await make_account(db_session, name="Globex")
    found = {}
    for name, zone in (("east", "America/New_York"), ("west", "America/Los_Angeles"), ("london", "Europe/London"), ("india", "Asia/Kolkata"), ("nowhere", None)):
        found[name] = await make_prospect(db_session, account, first_name=name.title(), timezone=zone)
    return found


async def _listed(db_session, regions=(), open_now=False):
    matched = await zones.matching(db_session, tuple(regions), open_now, TUESDAY)
    rows, _ = await repo.list_page(db_session, repo.ProspectFilters(zone_names=matched[0] if matched else None, zone_unknown=bool(matched and matched[1])), "recent", 200, 0)
    return {row[0].id for row in rows}


async def test_the_filter_takes_groups_working_hours_and_unknown(db_session):
    people = await _people(db_session)
    assert {people["east"], people["west"]} == await _listed(db_session, ["us_eastern", "us_pacific"]) & set(people.values())
    assert {people["east"]} == await _listed(db_session, ["us_eastern"], open_now=True) & set(people.values())
    assert {people["east"], people["west"]} == await _listed(db_session, [], open_now=True) & set(people.values())
    assert {people["nowhere"]} == await _listed(db_session, ["unknown"]) & set(people.values())
    assert {people["india"], people["nowhere"]} == await _listed(db_session, ["india", "unknown"]) & set(people.values())


async def test_the_list_takes_it_from_the_url_and_counts_each_group(api, db_session):
    people = await _people(db_session)
    token = token_for(await make_user(db_session, role="sdr"), "sdr")
    body = (await api.get("/api/v2/prospects?limit=200&zone=uk_ireland&zone=india", headers=bearer(token))).json()
    assert {str(people["london"]), str(people["india"])} == {item["id"] for item in body["items"]} & {str(value) for value in people.values()}
    counts = {row["region"]: row["count"] for row in (await api.get("/api/v2/prospects/zone-counts?zone=india", headers=bearer(token))).json()}
    assert counts["us_eastern"] >= 1 and counts["uk_ireland"] >= 1 and counts["unknown"] >= 1 and list(counts)[0] == "us_pacific"


async def test_their_time_comes_from_where_they_are_when_no_zone_is_saved(api, db_session):
    account = await make_account(db_session, name="Acme", headquarters="Austin, TX")
    person = await make_prospect(db_session, account, timezone=None, email="dana@acme.example", enrichment_data={"prospecting": {"location": "Brighton and Hove, England, United Kingdom"}})
    hq_only = await make_prospect(db_session, account, timezone=None, email="sam@acme.example")
    token = token_for(await make_user(db_session, role="ae"), "ae")
    detail = (await api.get(f"/api/v2/prospects/{person}", headers=bearer(token))).json()
    assert (detail["timezone"], detail["their_timezone"]) == (None, "Europe/London")
    found = (await api.get("/api/v2/prospects/their-times?email=Dana@acme.example&email=sam@acme.example&email=nobody@x.example", headers=bearer(token))).json()
    assert [(row["prospect_id"], row["timezone"]) for row in found] == [(str(person), "Europe/London"), (str(hq_only), "America/Chicago")]
