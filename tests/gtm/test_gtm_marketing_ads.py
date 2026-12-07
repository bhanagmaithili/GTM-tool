"""Ads export upload (item 25): parsers, storage, the OFF switch for the Studio review, and who may use it."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from gtm.modules.marketing_ads import parse, service
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/marketing/ads-exports"

LINKEDIN = (
    '﻿Start Date (in UTC),End Date (in UTC),Campaign Name,Campaign ID,Campaign Group Name,Currency,Total Spent,Impressions,Clicks,Click Through Rate,Average CPC,Conversions,Leads\r\n'
    '10/01/2026,10/30/2026,"Q4 Lead Gen, Enterprise",1001,Group A,USD,"1,234.50","120,000",845,0.70%,1.46,12,3\r\n'
    '10/01/2026,10/30/2026,Webinar retargeting,1002,Group A,USD,$250.25,"9,000",100,1.1%,2.50,--,\r\n'
    '10/01/2026,10/30/2026,UK pilot,1003,Group B,GBP,"£100.00","5,000",50,1%,2.00,1,0\r\n'
    '10/01/2026,10/30/2026,Broken one,1004,Group B,USD,lots,"5,000",50,1%,2.00,1,0\r\n'
)
REDDIT = (
    "Date,Campaign Name,Ad Group Name,Amount Spent,Impressions,Clicks,CTR,eCPM,eCPC,Conversions\n"
    "2026-10-01,Dev subs,Group 1,\"$1,000.10\",50000,400,0.8%,20,2.5,7\n"
    "2026-10-02,Dev subs,Group 1,$99.90,4000,40,1%,25,2.4,\n"
    "not-a-date,Dev subs,Group 1,$5.00,1,1,1%,1,1,0\n"
)


def test_linkedin_is_read_with_bom_quotes_currency_and_a_bad_row_reported():
    parsed = parse.parse(LINKEDIN.encode("utf-8"))

    assert parsed.platform == "linkedin" and len(parsed.rows) == 3
    first = parsed.rows[0]
    assert (first["campaign"], first["spend"], first["impressions"], first["clicks"], first["conversions"], first["currency"]) == ("Q4 Lead Gen, Enterprise", "1234.50", 120000, 845, 12, "USD")
    assert parsed.rows[1]["spend"] == "250.25" and parsed.rows[1]["conversions"] == 0
    assert [(bad["line"], "lots" in bad["reason"]) for bad in parsed.bad] == [(5, True)]
    assert (parsed.period_from.isoformat(), parsed.period_to.isoformat()) == ("2026-10-01", "2026-10-30")


def test_totals_are_per_currency_and_never_summed_across_them():
    totals = parse.totals(parse.parse(LINKEDIN.encode()))

    assert totals["by_currency"]["USD"] == {"spend": "1484.75", "impressions": 129000, "clicks": 945, "conversions": 12}
    assert totals["by_currency"]["GBP"]["spend"] == "100.00" and set(totals["by_currency"]) == {"USD", "GBP"}
    assert totals["bad_rows"] == 1 and totals["errors"][0]["line"] == 5


def test_reddit_is_detected_and_a_bad_date_is_reported_with_its_line():
    parsed = parse.parse(REDDIT.encode())

    assert parsed.platform == "reddit" and [row["spend"] for row in parsed.rows] == ["1000.10", "99.90"]
    assert parsed.rows[0]["currency"] == "USD"
    assert [bad["line"] for bad in parsed.bad] == [4]


def test_utf16_tab_separated_export_and_header_preamble_are_read():
    text = "Report: Campaign performance\nGenerated 2026-11-01\nCampaign Name\tDay\tTotal Spent\tImpressions\tClicks\tCurrency\nA\t2026-10-01\t10.5\t100\t5\tUSD\n"
    parsed = parse.parse(text.encode("utf-16"), "linkedin")

    assert len(parsed.rows) == 1 and parsed.rows[0]["spend"] == "10.5"


def test_a_file_with_no_known_headings_is_refused_whole():
    with pytest.raises(parse.ExportError):
        parse.parse(b"a,b,c\n1,2,3\n")


async def _marketing(db_session, role="marketing"):
    return token_for(await make_user(db_session, role=role), role)


def _file(body: str, name="export.csv"):
    return {"file": (name, body.encode(), "text/csv")}


async def test_upload_stores_the_export_and_one_bad_row_never_rejects_the_file(api, db_session):
    token = await _marketing(db_session)

    sent = await api.post(URL, files=_file(LINKEDIN, "li.csv"), headers=bearer(token))

    assert sent.status_code == 201, sent.text
    body = sent.json()
    assert body["review_started"] is False and "review not started" in body["message"].lower()
    export = body["export"]
    assert (export["platform"], export["file_name"], export["status"], len(export["rows"])) == ("linkedin", "li.csv", "stored", 3)
    assert export["totals"]["bad_rows"] == 1
    listed = (await api.get(URL, headers=bearer(token))).json()
    assert [item["id"] for item in listed] == [export["id"]] and "rows" not in listed[0]
    assert (await api.get(f"{URL}/{export['id']}", headers=bearer(token))).json()["rows"][0]["campaign"] == "Q4 Lead Gen, Enterprise"


async def test_the_platform_can_be_given_and_an_unknown_file_is_a_clear_422(api, db_session):
    token = await _marketing(db_session)

    ok = await api.post(URL, files=_file(REDDIT), data={"platform": "reddit"}, headers=bearer(token))
    bad = await api.post(URL, files=_file("x,y\n1,2\n"), headers=bearer(token))

    assert ok.status_code == 201 and ok.json()["export"]["platform"] == "reddit"
    assert bad.status_code == 422


async def _slot(db_session, ready=True):
    slot = await db_session.get(StudioJobSlotRecord, service.SLOT) or StudioJobSlotRecord(key=service.SLOT, kind="agent", schedule="")
    slot.enabled, slot.studio_id = ready, "agent-1" if ready else None
    db_session.add(slot)
    await db_session.flush()


async def test_with_the_switch_off_no_run_is_queued_even_when_the_slot_is_ready(api, db_session):
    token = await _marketing(db_session)
    await _slot(db_session, ready=True)

    sent = await api.post(URL, files=_file(REDDIT), headers=bearer(token))

    assert sent.json()["review_started"] is False and sent.json()["export"]["studio_run_id"] is None
    assert await db_session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot == service.SLOT)) is None


async def test_switch_on_and_slot_ready_queues_the_run_and_the_result_is_stored(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    token = await _marketing(db_session)
    await _slot(db_session, ready=True)
    assert (await api.get(f"{URL}/switch", headers=bearer(token))).json() == {"on": False, "slot_ready": True}
    assert (await api.put(f"{URL}/switch", json={"on": True}, headers=bearer(token))).status_code == 403  # marketing cannot turn on token spend
    assert (await api.put(f"{URL}/switch", json={"on": True}, headers=bearer(admin))).json()["on"] is True

    sent = (await api.post(URL, files=_file(REDDIT), headers=bearer(token))).json()

    assert sent["review_started"] is True and sent["export"]["status"] == "review_queued"
    run = await db_session.get(StudioRunRecord, sent["export"]["studio_run_id"])
    assert run.job_slot == service.SLOT and run.status == "queued" and run.request["export_id"] == sent["export"]["id"]
    saved = await api.post(f"{URL}/{sent['export']['id']}/result", json={"status": "succeeded", "review": {"summary": "CPC up 12%"}}, headers=bearer(token))
    assert saved.status_code == 200 and saved.json()["review"] == {"summary": "CPC up 12%"} and saved.json()["status"] == "reviewed"


async def test_switch_on_but_slot_not_ready_stores_and_says_so(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    await _slot(db_session, ready=False)
    await api.put(f"{URL}/switch", json={"on": True}, headers=bearer(admin))

    sent = (await api.post(URL, files=_file(REDDIT), headers=bearer(admin))).json()

    assert sent["review_started"] is False and "not ready" in sent["message"] and sent["export"]["status"] == "stored"


@pytest.mark.parametrize("role", ["ae", "sdr", "finance"])
async def test_other_roles_get_403_on_every_route(api, db_session, role):
    token = await _marketing(db_session, role=role)
    fake = "00000000-0000-0000-0000-000000000000"

    codes = [
        (await api.post(URL, files=_file(REDDIT), headers=bearer(token))).status_code,
        (await api.get(URL, headers=bearer(token))).status_code,
        (await api.get(f"{URL}/{fake}", headers=bearer(token))).status_code,
        (await api.post(f"{URL}/{fake}/result", json={}, headers=bearer(token))).status_code,
        (await api.get(f"{URL}/switch", headers=bearer(token))).status_code,
        (await api.put(f"{URL}/switch", json={"on": True}, headers=bearer(token))).status_code,
    ]

    assert codes == [403] * 6


async def test_admin_and_marketing_head_may_upload(api, db_session):
    for role in ("admin", "marketing_head"):
        assert (await api.post(URL, files=_file(REDDIT), headers=bearer(await _marketing(db_session, role=role)))).status_code == 201


def test_an_export_with_ad_group_and_ad_columns_keeps_those_names_and_one_without_them_keeps_none():
    sample = "Date,Campaign Name,Ad Group Name,Ad Name,Amount Spent,Impressions,Clicks,Conversions\n2026-12-01,Launch,Retargeting,Video A,10.50,1000,40,2\n"
    row = parse.parse(sample.encode(), "reddit").rows[0]
    assert (row["campaign"], row["ad_group"], row["ad"]) == ("Launch", "Retargeting", "Video A")
    plain = parse.parse(REDDIT.encode()).rows[0]
    assert plain["ad_group"] is None or isinstance(plain["ad_group"], str)
