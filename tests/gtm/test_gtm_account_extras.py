"""The rest of the classic account pages, on v2: continent, prospect-count, verdict and domain facets,
the CSV export with the file's own columns, the kept AI brief, AI draft readiness and the opportunity panel."""
from __future__ import annotations

import csv
import io
import json
import uuid

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


async def _set_json(db_session, account, column: str, value) -> None:
    await db_session.execute(text(f"UPDATE companies SET {column} = CAST(:value AS jsonb) WHERE id = :id"), {"id": account, "value": json.dumps(value)})


async def _ids(api, token, **params) -> set[str]:
    response = await api.get("/api/v2/accounts", params={"q": "Facet", **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()["items"]}


async def test_continent_prospect_count_verdict_research_and_domain_filters(api, db_session):
    token = token_for(await make_user(db_session))
    paris = await make_account(db_session, name="Facet Paris", headquarters="Paris, France")
    austin = await make_account(db_session, name="Facet Austin", headquarters="Austin, TX, USA")
    nowhere = await make_account(db_session, name="Facet Nowhere", headquarters="Atlantis")
    blank = await make_account(db_session, name="Facet Blank", domain=f"{uuid.uuid4().hex[:8]}.unknown")
    for _ in range(3):
        await make_prospect(db_session, paris)
    await make_prospect(db_session, austin)
    # The research's verdict wins over the file's; the file's counts when there's no research.
    await _set_json(db_session, paris, "intent_signals", {"generated_classification": "Target", "uploaded_classification": "Watch"})
    await _set_json(db_session, austin, "intent_signals", {"uploaded_classification": "Watch"})
    await _set_json(db_session, paris, "enrichment_cache", {"icp_analysis": {"data": {"classification": "Target"}}})

    assert await _ids(api, token, hq=["europe"]) == {str(paris)}
    assert await _ids(api, token, hq=["north_america", "other"]) == {str(austin), str(nowhere)}
    assert await _ids(api, token, hq=["__empty__"]) == {str(blank)}
    assert await _ids(api, token, prospects_min=2) == {str(paris)}
    assert await _ids(api, token, prospects_min=1, prospects_max=1) == {str(austin)}
    assert await _ids(api, token, prospects_max=0) == {str(nowhere), str(blank)}
    assert await _ids(api, token, verdict=["target"]) == {str(paris)}
    assert await _ids(api, token, verdict=["watch", "__empty__"]) == {str(austin), str(nowhere), str(blank)}
    assert await _ids(api, token, researched="true") == {str(paris)}
    assert await _ids(api, token, researched="false") == {str(austin), str(nowhere), str(blank)}
    assert await _ids(api, token, domain_unresolved="true") == {str(blank)}
    bad = await api.get("/api/v2/accounts", params={"hq": ["mars"]}, headers=bearer(token))
    assert bad.status_code == 422

    # Each chip leaves out its own filter: picking Target still shows how many are on Watch.
    summary = (await api.get("/api/v2/accounts/summary", params={"q": "Facet", "verdict": ["target"]}, headers=bearer(token))).json()
    assert (summary["total"], summary["target"], summary["watch"], summary["researched"], summary["unresolved_domains"]) == (1, 1, 1, 1, 0)
    options = (await api.get("/api/v2/accounts/options", headers=bearer(token))).json()
    assert {o["value"] for o in options["verdicts"]} == {"target", "watch", "exclude"}
    assert "north_america" in {o["value"] for o in options["continents"]}
    assert {"value": "medd_champion", "label": "Champion"} in options["opportunity_fields"]


def _rows(response) -> list[dict[str, str]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    return list(csv.DictReader(io.StringIO(response.text.lstrip("﻿"))))


async def test_the_export_follows_the_list_and_keeps_each_files_own_columns(api, db_session):
    token = token_for(await make_user(db_session))
    imported = await make_account(db_session, name="Export Imported", industry="=HYPERLINK(1)")
    await _set_json(db_session, imported, "enrichment_sources", {"import": {"raw_row": {"Region owner": "Dana", "Tier (marketing)": "A"}}})
    other = await make_account(db_session, name="Export Other", domain=f"{uuid.uuid4().hex[:8]}.unknown")
    await _set_json(db_session, other, "enrichment_sources", {"import": {"raw_row": {"Campaign": "Q4 webinar"}}})
    await make_deal(db_session, imported, stage="demo_done", is_marketing_lead=True)
    await make_account(db_session, name="Export Elsewhere", lead_origin="marketing")

    params = {"q": "Export", "sort": "name_asc"}
    rows = _rows(await api.post("/api/v2/accounts/export", params=params, json={}, headers=bearer(token)))

    listed = (await api.get("/api/v2/accounts", params=params, headers=bearer(token))).json()["items"]
    assert [row["Account"] for row in rows] == [item["name"] for item in listed] == ["Export Imported", "Export Other"]
    first, second = rows
    assert (first["File: Region owner"], first["File: Tier (marketing)"], first["File: Campaign"]) == ("Dana", "A", "")
    assert second["File: Campaign"] == "Q4 webinar" and second["Domain"] == ""
    assert first["Industry"] == "'=HYPERLINK(1)"  # never runs as a spreadsheet formula
    assert (first["Deal stages"].lower(), first["MQL"]) == ("demo done", "Yes")
    picked = _rows(await api.post("/api/v2/accounts/export", params={"q": "Export"}, json={"ids": [str(other)]}, headers=bearer(token)))
    assert [row["Account"] for row in picked] == ["Export Other"]


async def test_the_brief_is_null_until_written_then_shared(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Brief Co")
    path = f"/api/v2/accounts/{account}/brief"
    assert (await api.get(path, headers=bearer(token))).json() is None
    await _set_json(db_session, account, "enrichment_cache", {"account_brief": {"text": "## Snapshot\nGrowing fast.", "generated_at": "2026-10-27T09:00:00Z", "generated_by": "Ada"}})
    body = (await api.get(path, headers=bearer(token))).json()
    assert (body["text"], body["generated_by"]) == ("## Snapshot\nGrowing fast.", "Ada")
    assert body["generated_at"].startswith("2026-10-27T09:00:00")
    assert (await api.get(f"/api/v2/accounts/{uuid.uuid4()}/brief", headers=bearer(token))).status_code == 404


async def test_ai_outreach_lists_who_still_needs_a_draft(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Draft Co")
    fresh = await make_prospect(db_session, account, first_name="Fresh", title="CFO", persona="economic_buyer")
    no_email = await make_prospect(db_session, account, first_name="Nomail", email=None)
    drafted = await make_prospect(db_session, account, first_name="Drafted")
    sent = await make_prospect(db_session, account, first_name="Sent")
    await make_prospect(db_session, account, first_name="Dnc", call_disposition="do_not_contact_dnc")
    await insert_row(db_session, "outreach_sequences", contact_id=drafted, company_id=account, status="draft")
    await insert_row(db_session, "outreach_sequences", contact_id=sent, company_id=account, status="draft", launched_at=utc_now_naive())

    body = (await api.get(f"/api/v2/accounts/{account}/ai-outreach", headers=bearer(token))).json()

    assert [(p["id"], p["has_email"]) for p in body["to_draft"]] == [(str(fresh), True), (str(no_email), False)]
    assert body["to_draft"][0]["persona"] == "economic_buyer"
    assert (body["ready"], body["launched"], body["stopped"]) == (1, 1, 1)


async def test_opportunity_details_parse_by_kind_and_guard_the_version(api, db_session):
    owner = await make_user(db_session)
    account = await make_account(db_session, name="Opp Co", assigned_to_id=owner)
    token = token_for(owner)
    path = f"/api/v2/accounts/{account}/opportunity"
    current = (await api.get(path, headers=bearer(token))).json()
    assert len(current["fields"]) == 35 and all(field["value"] is None for field in current["fields"])

    values = {"opp_amount": "$1.2m", "opp_probability": "35%", "opp_close_date": "2026-12-15", "opp_aop_doc_link": "docs.example/aop", "medd_champion": " Priya "}
    saved = await api.patch(path, json={"version": current["version"], "values": values}, headers=bearer(token))
    assert saved.status_code == 200, saved.text
    shown = {field["key"]: field["value"] for field in saved.json()["fields"]}
    assert (shown["opp_amount"], shown["opp_probability"], shown["opp_close_date"]) == ("1200000", "35", "2026-12-15")
    assert (shown["opp_aop_doc_link"], shown["medd_champion"]) == ("https://docs.example/aop", "Priya")

    stale = await api.patch(path, json={"version": current["version"], "values": {"opp_stage": "POC"}}, headers=bearer(token))
    assert stale.status_code == 409
    version = saved.json()["version"]
    for bad in ({"opp_probability": "140"}, {"opp_close_date": "next week"}, {"opp_amount": "lots"}, {"opp_nope": "x"}):
        assert (await api.patch(path, json={"version": version, "values": bad}, headers=bearer(token))).status_code == 422, bad
    cleared = await api.patch(path, json={"version": version, "values": {"medd_champion": ""}}, headers=bearer(token))
    assert {f["key"]: f["value"] for f in cleared.json()["fields"]}["medd_champion"] is None

    stranger = token_for(await make_user(db_session))
    assert (await api.patch(path, json={"version": version, "values": {"opp_stage": "POC"}}, headers=bearer(stranger))).status_code == 403
    history = (await api.get(f"/api/v2/accounts/{account}/history", headers=bearer(token))).json()
    assert any("opp_amount" in (entry["changes"] or {}) for entry in history)


async def test_the_research_playbook_reads_what_the_ai_research_left(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Playbook Co", funding_stage="Series C")
    path = f"/api/v2/accounts/{account}/research"
    assert (await api.get(path, headers=bearer(token))).json() is None
    analysis = {
        "analyzed_at": "2026-10-20T10:00:00Z",
        "data": {
            "classification": "Target", "confidence": "high", "icp_fit_score": 8, "icp_why": "Runs 9-month HRIS rollouts.",
            "intent_score": "11", "intent_why": "None observed",
            "conversation_starter": "Saw you're hiring 12 implementation consultants.",
            "recommended_outreach_strategy": "Start with the VP Professional Services on LinkedIn.",
            "next_steps": "1. Call Dana Ortiz 2. Send the onboarding case study 3. Book a discovery call",
            "competitive_landscape": ["Workday", {"name": "Rippling"}, "N/A"],
            "implementation_cycle": {"enterprise": "6-18 months", "midmarket": None, "minimum": "3 months", "key_drivers": ["data migration", "compliance"], "review_signals": "none observed"},
        },
    }  # fmt: skip
    await _set_json(db_session, account, "enrichment_cache", {"icp_analysis": analysis})

    body = (await api.get(path, headers=bearer(token))).json()

    assert (body["opener"], body["approach"]) == ("Saw you're hiring 12 implementation consultants.", "Start with the VP Professional Services on LinkedIn.")
    assert body["next_steps"] == ["Call Dana Ortiz", "Send the onboarding case study", "Book a discovery call"]
    assert body["competitors"] == ["Workday", "Rippling"]
    assert body["implementation"] == {"enterprise": "6-18 months", "midmarket": None, "minimum": "3 months", "drivers": ["data migration", "compliance"], "reviews": None}
    # Out-of-range scores and "None observed" placeholders read as nothing.
    assert (body["fit_score"], body["intent_score"], body["intent_why"], body["classification"]) == (8.0, None, None, "Target")
    assert body["analyzed_at"].startswith("2026-10-20T10:00:00")
    item = (await api.get("/api/v2/accounts", params={"q": "Playbook"}, headers=bearer(token))).json()["items"][0]
    assert item["funding_stage"] == "Series C"
