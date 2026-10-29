"""The Chrome extension's lookups: a LinkedIn profile or a website matched to the CRM, with who works it,
and its own session picked up from the CRM's."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from app.api.v1.endpoints import auth
from app.core.exceptions import ForbiddenError
from app.core.dependencies import get_direct_user
from app.models.user import User
from gtm.modules.extension.service import company_key, domain_candidates, person_name, profile_slug
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for


def test_profile_addresses_names_and_domains_are_read_the_way_people_paste_them():
    assert profile_slug("https://www.linkedin.com/in/Jane-Doe-12/?originalSubdomain=uk") == "jane-doe-12"
    assert profile_slug("linkedin.com/in/j%C3%B6rg-m") == "jörg-m"
    assert profile_slug("https://www.linkedin.com/company/acme") is None
    assert person_name("Jane Doe, MBA") == ("Jane", "Doe") and person_name("Jane (JD) van der Berg") == ("Jane", "van der Berg")
    assert person_name("Jane") is None
    assert company_key("Acme, Inc.") == company_key("acme") == "acme" and company_key("Loylty-Rewardz Pvt Ltd") == "loyltyrewardz"
    assert domain_candidates("https://app.acme.co.uk/login") == ["app.acme.co.uk", "acme.co.uk", "co.uk"]
    assert domain_candidates("www.acme.com") == ["acme.com"] and domain_candidates("localhost") == []


async def test_a_profile_finds_its_prospect_their_account_and_everyone_working_it(api, db_session):
    ae = await make_user(db_session, role="ae", name="Bhavya Mukkera")
    sdr = await make_user(db_session, role="sdr", name="Dyuthith Din")
    other = await make_user(db_session, role="sdr", name="Sipra Palta")
    account = await make_account(db_session, name="Loylty Rewardz", domain="loylty.example", assigned_to_id=ae, sdr_id=sdr)
    sumant = await make_prospect(db_session, account, first_name="Sumant", last_name="Ghorpade", linkedin_url="http://in.linkedin.com/in/sumant-g/")
    await make_prospect(db_session, account, first_name="Asha", last_name="Rao", sdr_id=other)
    deal = await make_deal(db_session, account, name="Loylty - Beacon", stage="demo_done")
    await db_session.commit()
    headers = bearer(token_for(other, "sdr"))

    found = (await api.get("/api/v2/extension/person", params={"linkedin": "https://www.linkedin.com/in/sumant-g?trk=x"}, headers=headers)).json()
    assert found["prospect"]["id"] == str(sumant) and found["possible"] == []
    card = found["company"]
    assert card["account"]["name"] == "Loylty Rewardz" and card["deal"]["id"] == str(deal)
    assert [person["name"] for person in card["team"]] == ["Bhavya Mukkera", "Dyuthith Din", "Sipra Palta"]

    # A longer handle is someone else; with the name and company, the same-name prospect is offered to confirm.
    lookalike = (await api.get("/api/v2/extension/person", params={"linkedin": "linkedin.com/in/sumant-g-2", "name": "Sumant Ghorpade, PMP",
                                                                    "company": "Loylty Rewardz Pvt Ltd"}, headers=headers)).json()  # fmt: skip
    assert lookalike["prospect"] is None and [p["id"] for p in lookalike["possible"]] == [str(sumant)]
    assert lookalike["company"]["account"]["name"] == "Loylty Rewardz"


async def test_a_website_finds_its_account_by_domain_or_alias_and_a_company_page_by_name(api, db_session):
    user = await make_user(db_session, role="sdr")
    acme = await make_account(db_session, name="Acme Inc", domain="acme.example", additional_domains=json.dumps(["acme-corp.example"]))
    await make_account(db_session, name="Globex", domain="globex.example")
    await make_account(db_session, name="Globex", domain="globex-eu.example")
    await db_session.commit()
    headers = bearer(token_for(user, "sdr"))

    async def lookup(**params):
        return (await api.get("/api/v2/extension/company", params=params, headers=headers)).json()

    assert (await lookup(domain="https://careers.acme.example/jobs/42"))["company"]["account"]["id"] == str(acme)
    assert (await lookup(domain="www.acme-corp.example"))["company"]["account"]["id"] == str(acme)
    assert (await lookup(name="ACME, inc."))["company"]["account"]["id"] == str(acme)
    two = await lookup(name="Globex")
    assert two["company"] is None and len(two["possible"]) == 2
    assert await lookup(domain="nowhere.example") == {"company": None, "possible": []}


async def test_the_extension_gets_its_own_session_from_the_crm_one_but_never_from_view_as(db_session):
    sam = await db_session.get(User, await make_user(db_session, role="sdr", name="Sam Rep"))
    issued = await auth.issue_extension_token(auth.ExtensionTokenRequest(), db_session, sam)
    assert issued.token and issued.user.id == sam.id
    await auth.issue_extension_token(auth.ExtensionTokenRequest(reason="renew"), db_session, sam)
    logged = (await db_session.execute(text("SELECT action FROM access_events WHERE actor_id = :u"), {"u": str(sam.id)})).scalars().all()
    assert logged == ["extension_connected"]  # renewing isn't logged

    class ViewAs:
        class state:
            impersonated_by = sam.id

    with pytest.raises(ForbiddenError):
        await get_direct_user(ViewAs(), sam)


async def test_details_from_linkedin_are_marked_so_and_research_leaves_them_and_hand_edits_alone(api, db_session):
    from app.services.field_provenance import kept

    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Acme", domain="acme.example", assigned_to_id=rep)
    await db_session.commit()
    headers = bearer(token_for(rep, "ae"))
    version = (await api.get(f"/api/v2/accounts/{account}", headers=headers)).json()["version"]
    saved = await api.patch(f"/api/v2/accounts/{account}", params={"source": "linkedin"}, json={"version": version, "industry": "Software Development", "employee_count": 51, "headquarters": "Austin, Texas"}, headers=headers)
    assert saved.status_code == 200, saved.text
    marks = saved.json()["provenance"]
    assert {field: marks[field]["source"] for field in ("industry", "employee_count", "headquarters")} == {"industry": "linkedin", "employee_count": "linkedin", "headquarters": "linkedin"}
    assert (await api.patch(f"/api/v2/accounts/{account}", params={"source": "apollo"}, json={"version": saved.json()["version"]}, headers=headers)).status_code == 422

    class Company:
        enrichment_sources = {"_provenance": {"industry": {"source": "linkedin"}, "headquarters": {"source": "manual"}, "description": {"source": "apollo"}}}

    assert kept(Company, "industry") and kept(Company, "headquarters")
    assert not kept(Company, "description") and not kept(Company, "employee_count")
