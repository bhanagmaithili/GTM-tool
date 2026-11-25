"""Prospeo as a person source: only a verified, revealed, unmasked email or mobile is used, and the credits are worked out from what was found. No live call."""
from __future__ import annotations

import json

import httpx
import pytest

from gtm.integrations.prospeo import ProspeoClient
from gtm.modules.prospecting.prospeo_people import ProspeoPeople, facts_from_prospeo
from gtm.modules.prospecting.sources import ProviderUnavailable

pytestmark = pytest.mark.asyncio
URL = "https://www.linkedin.com/in/ada-lovelace"


def answer(email: dict | None = None, mobile: dict | None = None, free: bool = False, **person) -> dict:
    return {"error": False, "free_enrichment": free, "person": {"person_id": "p1", "first_name": "Ada", "last_name": "Lovelace", "current_job_title": "VP Engineering", "linkedin_url": URL,
            "email": email or {"status": "UNAVAILABLE", "revealed": False}, "mobile": mobile or {"status": "UNAVAILABLE", "revealed": False}, **person}, "company": None}  # fmt: skip


GOOD_EMAIL = {"status": "VERIFIED", "revealed": True, "email": "ada@acme.com"}
GOOD_MOBILE = {"status": "VERIFIED", "revealed": True, "mobile": "+14155550100"}


def source(reply: httpx.Response) -> tuple[ProspeoPeople, list[dict]]:
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return reply

    return ProspeoPeople(ProspeoClient("KEY", transport=httpx.MockTransport(handler))), sent


async def look(people: ProspeoPeople, want=frozenset({"email", "phone"}), linkedin=URL):
    return await people.enrich_person(first_name="Ada", last_name="Lovelace", domain="acme.com", email=None, linkedin_url=linkedin, want=want)


def test_only_a_verified_revealed_email_or_mobile_is_taken_and_a_masked_one_never():
    both = facts_from_prospeo(answer(GOOD_EMAIL, GOOD_MOBILE))
    assert (both.email, both.email_verified, both.phone, both.phone_type, both.title, both.linkedin_url, both.provider_id) == ("ada@acme.com", True, "+14155550100", "mobile", "VP Engineering", URL, "p1")
    assert facts_from_prospeo(answer({**GOOD_EMAIL, "email": "ada.*****@acme.com"}, {**GOOD_MOBILE, "mobile": "+1 415-5**-****"})).email is None
    assert facts_from_prospeo(answer({**GOOD_EMAIL, "email": "ada.*****@acme.com"}, {**GOOD_MOBILE, "mobile": "+1 415-5**-****"})).phone is None
    assert facts_from_prospeo(answer({**GOOD_EMAIL, "revealed": False})).email is None and facts_from_prospeo(answer({**GOOD_EMAIL, "status": "UNAVAILABLE"})).email is None
    assert facts_from_prospeo({"error": False}) is None and facts_from_prospeo(None) is None


async def test_it_always_asks_for_the_mobile_and_a_mobile_found_costs_ten_with_the_email_free():
    people, sent = source(httpx.Response(200, json=answer(GOOD_EMAIL, GOOD_MOBILE)))
    facts = await look(people)
    assert (facts.email, facts.phone) == ("ada@acme.com", "+14155550100") and people.spent == 10.0 and sent[0]["enrich_mobile"] is True and sent[0]["only_verified_mobile"] is True


async def test_an_email_found_without_a_mobile_costs_one_credit_and_a_person_enriched_before_is_free():
    people, _ = source(httpx.Response(200, json=answer(GOOD_EMAIL)))
    await look(people)
    assert people.spent == 1.0
    again, _ = source(httpx.Response(200, json=answer(GOOD_EMAIL, GOOD_MOBILE, free=True)))
    await look(again)
    assert again.spent == 0.0


async def test_no_match_and_a_person_with_nothing_usable_cost_nothing_and_return_none():
    gone, _ = source(httpx.Response(400, json={"error": True, "error_code": "NO_MATCH"}))
    assert await look(gone) is None and gone.spent == 0.0
    empty, _ = source(httpx.Response(200, json=answer()))
    assert await look(empty) is None and empty.spent == 0.0


async def test_too_little_to_look_up_is_not_a_failed_call():
    people, sent = source(httpx.Response(200, json=answer(GOOD_EMAIL)))
    assert await people.enrich_person(first_name="Ada", last_name="Lovelace", domain=None, email=None, linkedin_url=None, want=frozenset({"phone"})) is None and sent == []


async def test_out_of_credits_and_a_rejected_key_raise_for_the_chain_to_log():
    broke, _ = source(httpx.Response(400, json={"error": True, "error_code": "INSUFFICIENT_CREDITS"}))
    with pytest.raises(ProviderUnavailable):
        await look(broke)
    assert broke.out_of_credits is True
    bad, _ = source(httpx.Response(400, json={"error": True, "error_code": "INVALID_API_KEY"}))
    with pytest.raises(ProviderUnavailable):
        await look(bad)
    assert bad.out_of_credits is False
