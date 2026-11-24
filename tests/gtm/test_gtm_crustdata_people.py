"""Crustdata as a people source: real-shape answers (httpx.MockTransport, never a live call) turned into what the CRM fills, with the credits each lookup was charged."""
from __future__ import annotations

import json

import httpx
import pytest

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.prospecting.crustdata_people import CrustdataPeople, facts_from_crustdata
from gtm.modules.prospecting.sources import ProviderUnavailable

URL = "https://www.linkedin.com/in/ada-lovelace"
PROFILE = {"crustdata_person_id": 4821, "basic_profile": {"name": "Ada Lovelace", "first_name": "Ada", "last_name": "Lovelace", "headline": "VP Delivery"},
           "experience": {"employment_details": {"current": [{"title": "VP Delivery"}]}}, "social_handles": {"professional_network_identifier": {"profile_url": URL}}}
CONTACT = [{"matched_on": URL, "match_type": "professional_network_profile_url", "matches": [{"confidence_score": 1.0, "person_data": {"contact": {
    "business_emails": [{"email": "ada@acme.com", "status": "deliverable"}], "personal_emails": [{"email": "ada@home.example", "status": "deliverable"}], "phone_numbers": ["+1 415-555-0100"]}}}]}]


class Server:
    def __init__(self, *, profiles=None, contact=CONTACT, contact_status=200, charged: dict[str, str] | None = None, identify=None) -> None:
        self.seen: list[httpx.Request] = []
        self.profiles, self.contact, self.contact_status, self.charged, self.identify = profiles if profiles is not None else [PROFILE], contact, contact_status, charged or {}, identify

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        headers = {"x-credits-used": self.charged[request.url.path]} if request.url.path in self.charged else {}
        if request.url.path == "/person/search":
            return httpx.Response(200, json={"profiles": self.profiles, "next_cursor": None, "total_count": len(self.profiles)}, headers=headers)
        if request.url.path == "/person/identify":
            return httpx.Response(200, json=self.identify or [{"matched_on": "ada@acme.com", "match_type": "email", "matches": []}], headers=headers)
        if self.contact_status != 200:
            return httpx.Response(self.contact_status, json={"error": {"type": "permission_error", "message": "Access denied to fields: contact. secret-detail"}})
        return httpx.Response(200, json=self.contact(json.loads(request.content)) if callable(self.contact) else self.contact, headers=headers)

    def people(self) -> CrustdataPeople:
        return CrustdataPeople(CrustdataClient("KEY", transport=httpx.MockTransport(self), sleep=_nap))

    def paths(self) -> list[str]:
        return [r.url.path for r in self.seen]


async def _nap(seconds: float) -> None:
    return None


WHO = dict(first_name="Ada", last_name="Lovelace", email=None, linkedin_url=None)


def test_a_search_profile_and_a_contact_answer_become_the_crms_facts():
    facts = facts_from_crustdata(PROFILE)
    assert (facts.first_name, facts.last_name, facts.title, facts.linkedin_url, facts.provider_id) == ("Ada", "Lovelace", "VP Delivery", URL, "4821")
    both = facts_from_crustdata({**PROFILE, **CONTACT[0]["matches"][0]["person_data"]})
    assert both.email == "ada@acme.com" and both.email_verified is True and both.phone == "+1 415-555-0100"  # the business address, never the personal one
    assert facts_from_crustdata({"basic_profile": {"name": "Grace Brewster Hopper"}}).last_name == "Brewster Hopper"
    unsure = facts_from_crustdata({"contact": {"business_emails": [{"email": "x@acme.com", "status": "unknown"}]}})
    assert unsure.email == "x@acme.com" and unsure.email_verified is False and facts_from_crustdata({}).email is None


async def test_a_person_with_a_linkedin_address_goes_straight_to_contact_enrich():
    server = Server(charged={"/person/contact/enrich": "3"})
    source = server.people()
    facts = await source.enrich_person(domain="acme.com", **{**WHO, "linkedin_url": URL})
    assert server.paths() == ["/person/contact/enrich"]
    assert json.loads(server.seen[0].content) == {"professional_network_profile_urls": [URL], "fields": ["contact.business_emails", "contact.phone_numbers"]}
    assert (facts.email, facts.phone, facts.linkedin_url) == ("ada@acme.com", "+1 415-555-0100", URL) and source.spent == 3.0


async def test_without_an_address_the_person_is_found_by_name_and_company_domain_then_contact_enrich():
    server = Server()
    source = server.people()
    facts = await source.enrich_person(domain="acme.com", **WHO)
    assert server.paths() == ["/person/search", "/person/contact/enrich"]
    body = json.loads(server.seen[0].content)
    assert body["filters"] == {"op": "and", "conditions": [{"field": "basic_profile.name", "type": "(.)", "value": "Ada Lovelace"}, {"field": "experience.employment_details.current.company_website_domain", "type": "=", "value": "acme.com"}]}
    assert body["limit"] == 5 and "social_handles.professional_network_identifier.profile_url" in body["fields"]
    assert facts.linkedin_url == URL and facts.email == "ada@acme.com" and facts.provider_id == "4821"
    assert round(source.spent, 2) == 0.23 + 3.0  # no X-Credits-Used on these answers: the documented prices


async def test_the_candidate_with_the_same_name_is_taken_not_just_the_first():
    other = {**PROFILE, "crustdata_person_id": 1, "basic_profile": {"name": "Adam Lovelace", "first_name": "Adam", "last_name": "Lovelace"}, "social_handles": {"professional_network_identifier": {"profile_url": "https://www.linkedin.com/in/adam"}}}
    server = Server(profiles=[other, PROFILE])
    facts = await server.people().enrich_person(domain="acme.com", **WHO)
    assert facts.linkedin_url == URL and json.loads(server.seen[1].content)["professional_network_profile_urls"] == [URL]


async def test_a_key_without_contact_access_still_gives_the_linkedin_address_and_is_not_asked_twice():
    server = Server(contact_status=403)
    source = server.people()
    facts = await source.enrich_person(domain="acme.com", **WHO)
    assert facts.linkedin_url == URL and facts.email is None and facts.phone is None and source.denied == {"contact"}
    await source.enrich_person(domain="acme.com", **WHO)
    assert server.paths().count("/person/contact/enrich") == 1  # remembered: the second person doesn't try it again


async def test_only_the_linkedin_address_wanted_never_pays_for_contact_data():
    server = Server()
    facts = await server.people().enrich_person(domain="acme.com", want=frozenset({"linkedin_url"}), **WHO)
    assert server.paths() == ["/person/search"] and facts.linkedin_url == URL


async def test_nobody_found_returns_none_and_an_email_alone_is_identified():
    assert await Server(profiles=[]).people().enrich_person(domain="acme.com", **WHO) is None
    server = Server(profiles=[], identify=[{"matched_on": "ada@acme.com", "match_type": "email", "matches": [{"confidence_score": 1.0, "person_data": {**PROFILE}}]}])
    facts = await server.people().enrich_person(domain="acme.com", **{**WHO, "email": "ada@acme.com"}, want=frozenset({"linkedin_url"}))
    assert server.paths() == ["/person/search", "/person/identify"] and facts.linkedin_url == URL
    assert await Server(profiles=[]).people().enrich_person(domain=None, **WHO) is None  # no domain and no email: nothing to ask


async def test_out_of_credits_is_flagged_and_a_failure_never_carries_the_key_or_the_body():
    def broke(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"type": "insufficient_credits", "message": "Buy credits KEY"}})

    source = CrustdataPeople(CrustdataClient("KEY", transport=httpx.MockTransport(broke), sleep=_nap))
    with pytest.raises(ProviderUnavailable) as caught:
        await source.enrich_person(domain="acme.com", **WHO)
    assert source.out_of_credits is True and "KEY" not in str(caught.value) and "Buy credits" not in str(caught.value)


async def test_only_the_contact_types_wanted_are_requested_so_only_those_are_billed():
    for want, fields in ((frozenset({"email"}), ["contact.business_emails"]), (frozenset({"phone"}), ["contact.phone_numbers"]), (frozenset({"email", "phone", "linkedin_url"}), ["contact.business_emails", "contact.phone_numbers"])):
        server = Server()
        source = server.people()
        await source.enrich_person(domain="acme.com", want=want, **{**WHO, "linkedin_url": URL})
        assert json.loads(server.seen[0].content)["fields"] == fields
        assert round(source.spent, 2) == (1.0 if "email" in want else 0.0) + (2.0 if "phone" in want else 0.0)  # the documented price of just those types


async def test_a_batch_of_addresses_is_one_request_and_each_person_pays_their_share():
    second = "https://www.linkedin.com/in/grace-hopper"

    def both(body: dict) -> list[dict]:
        return [{"matched_on": u, "match_type": "professional_network_profile_url", "matches": [{"confidence_score": 1.0, "person_data": {"contact": {"business_emails": [{"email": f"{u[-5:]}@acme.com", "status": "deliverable"}]}}}]} for u in body["professional_network_profile_urls"]]

    server = Server(contact=both, charged={"/person/contact/enrich": "2"})
    source = server.people()
    await source.prefetch_contacts([URL, second, URL], frozenset({"email"}))
    assert server.paths() == ["/person/contact/enrich"] and json.loads(server.seen[0].content)["professional_network_profile_urls"] == [URL, second]
    one = await source.enrich_person(domain="acme.com", want=frozenset({"email"}), **{**WHO, "linkedin_url": URL})
    two = await source.enrich_person(domain="acme.com", want=frozenset({"email"}), **{**WHO, "first_name": "Grace", "last_name": "Hopper", "linkedin_url": second})
    assert server.paths() == ["/person/contact/enrich"]  # both answered from the one request
    assert one.email == "elace@acme.com" and two.email == "opper@acme.com" and source.spent == 2.0  # the batch's 2 credits, 1 each


async def test_a_failed_contact_call_is_an_error_not_a_nothing_found():
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={})

    source = CrustdataPeople(CrustdataClient("KEY", transport=httpx.MockTransport(broken), sleep=_nap, max_retries=0))
    with pytest.raises(ProviderUnavailable):
        await source.enrich_person(domain="acme.com", **{**WHO, "linkedin_url": URL})
