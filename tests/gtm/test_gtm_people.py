"""Finding people at an account, adding them as prospects, and enriching prospects."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text

from gtm.integrations.apollo import ApolloClient
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospecting.people_sources import facts_from_apollo
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _search(api, token, account, **body):
    return await api.post("/api/v2/prospecting/people/search", json={"account_id": str(account), **body}, headers=bearer(token))


async def test_search_marks_people_already_in_the_crm(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    token = token_for(sdr, "sdr")
    account = await make_account(db_session, domain="peoplefinder.example")
    first = (await _search(api, token, account)).json()["items"][0]
    existing = await make_prospect(db_session, account, enrichment_data={"provider_ids": {"demo": first["source_id"]}})

    body = (await _search(api, token, account)).json()

    assert body["source"] == {"name": "demo", "is_demo": True}
    assert body["items"][0]["prospect_id"] == str(existing)
    assert body["items"][0]["last_name"].endswith("***")  # masked until added
    narrowed = (await _search(api, token, account, titles=["implementation"])).json()
    assert narrowed["items"] and all("implementation" in item["title"].lower() for item in narrowed["items"])


async def test_finding_people_is_for_reps_and_needs_a_real_domain(api, db_session):
    marketer = await make_user(db_session, role="marketing")
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session, domain="acme.example")
    unresolved = await make_account(db_session, domain="placeholder-acme.unknown")

    assert (await _search(api, token_for(marketer, "marketing"), account)).status_code == 403
    response = await _search(api, token_for(admin, "admin"), unresolved)
    assert response.status_code == 422 and "no real domain" in response.json()["detail"]


async def test_adding_people_follows_the_account_owners_and_skips_duplicates(api, db_session):
    ae = await make_user(db_session, role="ae")
    sdr = await make_user(db_session, role="sdr", name="Sid Sdr")
    account = await make_account(db_session, domain="addpeople.example", assigned_to_id=ae, sdr_id=sdr)
    token = token_for(sdr, "sdr")
    candidates = (await _search(api, token, account)).json()["items"][:2]
    ids = [c["source_id"] for c in candidates]

    added = await api.post("/api/v2/prospecting/people", json={"account_id": str(account), "source_ids": ids}, headers=bearer(token))
    again = await api.post("/api/v2/prospecting/people", json={"account_id": str(account), "source_ids": ids}, headers=bearer(token))

    assert added.status_code == 201 and added.json()["created"] == 2
    assert again.json() == {"created": 0, "skipped": 2, "not_found": 0, "prospect_ids": []}
    prospect = (await api.get(f"/api/v2/prospects/{added.json()['prospect_ids'][0]}", headers=bearer(token))).json()
    assert prospect["owner"]["id"] == str(ae) and prospect["sdr"]["name"] == "Sid Sdr"
    assert prospect["email"].endswith("@addpeople.example") and prospect["persona"]
    assert prospect["provenance"]["email"]["source"] == "demo"
    assert prospect["timezone"]  # inferred from the demo phone


async def test_enrichment_fills_blanks_and_keeps_a_reps_edits(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    other = await make_user(db_session, role="sdr")
    account = await make_account(db_session, domain="enrichme.example")
    prospect = await make_prospect(db_session, account, first_name="Lena", last_name="Hart", email=None, sdr_id=sdr)
    token = token_for(sdr, "sdr")
    await api.patch(f"/api/v2/prospects/{prospect}", json={"version": 1, "seniority": "manager"}, headers=bearer(token))

    # Looking someone up is for admins (Rakesh, 15 Nov): the rep's own click is refused, like anyone else's.
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    run = await api.post(f"/api/v2/prospecting/prospects/{prospect}/enrichment-runs", headers=admin)
    refused = await api.post(f"/api/v2/prospecting/prospects/{prospect}/enrichment-runs", headers=bearer(token_for(other, "sdr")))

    assert run.status_code == 202 and refused.status_code == 403
    body = (await api.get(f"/api/v2/prospects/{prospect}", headers=bearer(token))).json()
    assert body["email"] == "lena.hart@enrichme.example"  # blank filled
    assert body["seniority"] == "manager" and body["provenance"]["seniority"]["source"] == "manual"  # edit kept
    runs = (await api.get(f"/api/v2/prospecting/prospects/{prospect}/enrichment-runs", headers=bearer(token))).json()
    assert runs[0]["status"] == "succeeded" and "email" in runs[0]["fields_updated"]
    # Prospect runs never show up on the account's enrichment card.
    account_runs = (await api.get(f"/api/v2/prospecting/accounts/{account}/enrichment-runs", headers=bearer(token))).json()
    assert account_runs == []


async def test_enriching_again_while_a_run_is_under_way_spends_no_second_credit(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, domain="twice.example")
    prospect = await make_prospect(db_session, account, sdr_id=sdr)
    under_way = EnrichmentRun(prospect_id=prospect, status="running", source="demo", fields_updated=[])
    db_session.add(under_way)
    await db_session.flush()

    again = await api.post(f"/api/v2/prospecting/prospects/{prospect}/enrichment-runs", headers=bearer(token_for(await make_user(db_session, role="admin"), "admin")))

    assert again.status_code == 202 and again.json()["id"] == str(under_way.id)
    runs = await db_session.scalar(text("SELECT count(*) FROM enrichment_runs WHERE prospect_id = :p"), {"p": prospect})
    assert runs == 1


async def test_a_run_stuck_for_hours_doesnt_block_enriching_again(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, domain="stuck.example")
    prospect = await make_prospect(db_session, account, sdr_id=sdr)
    db_session.add(EnrichmentRun(prospect_id=prospect, status="queued", source="demo", fields_updated=[], created_at=datetime.now(timezone.utc) - timedelta(hours=3)))
    await db_session.flush()

    fresh = await api.post(f"/api/v2/prospecting/prospects/{prospect}/enrichment-runs", headers=bearer(token_for(await make_user(db_session, role="admin"), "admin")))

    assert fresh.status_code == 202
    status = await db_session.scalar(text("SELECT status FROM enrichment_runs WHERE id = :r"), {"r": fresh.json()["id"]})
    assert status == "succeeded"


async def test_bulk_prospect_enrichment_queues_only_prospects_you_can_edit(api, db_session):
    """Only an admin can press it now (Rakesh, 15 Nov). Viewing as a rep, it still takes only that rep's people."""
    sdr = await make_user(db_session, role="sdr")
    admin = await make_user(db_session, role="admin")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'view_as_write', true)"), {"u": admin})
    account = await make_account(db_session, domain="bulkpeople.example")
    mine = await make_prospect(db_session, account, sdr_id=sdr)
    theirs = await make_prospect(db_session, account)

    response = await api.post(
        "/api/v2/prospecting/prospect-enrichment-runs",
        json={"prospect_ids": [str(mine), str(theirs)]},
        headers=bearer(token_for(sdr, "sdr", impersonated_by=admin)),
    )

    assert response.status_code == 202
    assert response.json()["queued"] == 1 and response.json()["skipped"] == 1
    status = await db_session.scalar(text("SELECT status FROM enrichment_runs WHERE prospect_id = :p"), {"p": mine})
    assert status == "succeeded"


async def test_apollo_people_search_and_reveal_send_the_documented_shapes():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/people/bulk_match"):
            return httpx.Response(200, json={"matches": [{"id": "p1", "first_name": "Ana"}, None]})
        return httpx.Response(200, json={"people": [], "total_entries": 0})

    async with ApolloClient("key", transport=httpx.MockTransport(handler)) as client:
        await client.search_people(domains=("acme.com",), titles=("vp sales",), seniorities=("vp",))
        matches = await client.reveal_people(["p1", "p2"])

    search, reveal = seen
    assert search.url.path == "/api/v1/mixed_people/api_search" and search.headers["x-api-key"] == "key"
    params = search.url.params
    assert params.get_list("q_organization_domains_list[]") == ["acme.com"]
    assert params.get_list("person_titles[]") == ["vp sales"] and params["include_similar_titles"] == "true"
    assert json.loads(reveal.content) == {"details": [{"id": "p1"}, {"id": "p2"}]}
    assert [m["id"] for m in matches] == ["p1"]


def test_apollo_placeholder_emails_are_not_kept():
    locked = facts_from_apollo({"id": "x", "email": "email_not_unlocked@domain.com", "email_status": "verified"})
    verified = facts_from_apollo({"id": "y", "email": "ana@acme.com", "email_status": "verified", "contact": {"time_zone": "America/Chicago"}})

    assert locked.email is None
    assert verified.email == "ana@acme.com" and verified.email_verified and verified.timezone == "America/Chicago"
