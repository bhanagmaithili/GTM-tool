"""The Prospeo client against recorded-shape answers (httpx.MockTransport): no live call is ever made. The key must never appear in an error, a message or a return value."""
from __future__ import annotations

import json

import httpx
import pytest

from gtm.integrations.prospeo import ProspeoClient, ProspeoError

pytestmark = pytest.mark.asyncio
KEY = "PROSPEO-SECRET-KEY-77ab"
ACCOUNT = {"error": False, "response": {"current_plan": "STARTER", "current_team_members": 1, "remaining_credits": 1899, "used_credits": 101, "next_quota_renewal_days": 25}}
FOUND = {"error": False, "free_enrichment": False, "person": {"person_id": "p1", "first_name": "Ada", "last_name": "Lovelace", "email": {"status": "VERIFIED", "revealed": True, "email": "ada@acme.com"}}, "company": None}


class Recorder:
    """A transport that records each request and answers from a script (the last answer repeats)."""

    def __init__(self, *responses: httpx.Response) -> None:
        self.requests: list[httpx.Request] = []
        self.script = list(responses)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]

    def client(self, **kw) -> ProspeoClient:
        slept: list[float] = kw.pop("slept", [])

        async def nap(seconds: float) -> None:
            slept.append(seconds)

        return ProspeoClient(KEY, transport=httpx.MockTransport(self), sleep=nap, **kw)


def _error(code: str, status: int = 400) -> httpx.Response:
    return httpx.Response(status, json={"error": True, "error_code": code})


async def test_a_lookup_sends_the_key_in_x_key_and_the_documented_body():
    seen = Recorder(httpx.Response(200, json=FOUND))
    answer = await seen.client().enrich_person(linkedin_url=" https://www.linkedin.com/in/ada ", mobile=True)
    request = seen.requests[0]
    assert (request.method, request.url.path, request.headers["x-key"]) == ("POST", "/enrich-person", KEY)
    assert json.loads(request.content) == {"only_verified_email": True, "enrich_mobile": True, "only_verified_mobile": True, "data": {"linkedin_url": "https://www.linkedin.com/in/ada"}}
    assert answer["person"]["person_id"] == "p1"


async def test_without_a_linkedin_address_it_looks_up_by_name_and_website_and_asks_only_for_the_email_by_default():
    seen = Recorder(httpx.Response(200, json=FOUND))
    await seen.client().enrich_person(first_name=" Ada ", last_name="Lovelace", company_website="acme.com")
    assert json.loads(seen.requests[0].content) == {"only_verified_email": True, "enrich_mobile": False, "only_verified_mobile": False, "data": {"first_name": "Ada", "last_name": "Lovelace", "company_website": "acme.com"}}


async def test_with_too_little_to_go_on_nothing_is_sent():
    seen = Recorder(httpx.Response(200, json=FOUND))
    with pytest.raises(ProspeoError) as stopped:
        await seen.client().enrich_person(first_name="Ada", last_name="Lovelace")
    assert stopped.value.code == "INVALID_DATAPOINTS" and seen.requests == []


async def test_no_match_is_an_answer_not_a_failure():
    assert await Recorder(_error("NO_MATCH")).client().enrich_person(linkedin_url="https://www.linkedin.com/in/ada") is None


@pytest.mark.parametrize(("code", "out_of_credits", "access", "words"), [
    ("INSUFFICIENT_CREDITS", True, False, "out of credits"), ("INVALID_API_KEY", False, True, "rejected the API key"), ("INVALID_REQUEST", False, False, "didn't accept"), ("INTERNAL_ERROR", False, False, "Try again"),
])  # fmt: skip
async def test_each_error_code_is_a_plain_sentence_and_never_holds_the_key(code, out_of_credits, access, words):
    with pytest.raises(ProspeoError) as stopped:
        await Recorder(_error(code)).client().enrich_person(linkedin_url="https://www.linkedin.com/in/ada")
    error = stopped.value
    assert (error.out_of_credits, error.access, error.code) == (out_of_credits, access, code) and words in str(error) and KEY not in str(error)


async def test_a_429_waits_for_the_reset_and_tries_again_a_bounded_number_of_times():
    slept: list[float] = []
    ok = Recorder(httpx.Response(429, headers={"x-minute-reset-seconds": "7"}), httpx.Response(200, json=FOUND))
    assert (await ok.client(slept=slept).enrich_person(linkedin_url="https://www.linkedin.com/in/ada"))["person"]["person_id"] == "p1"
    assert len(ok.requests) == 2 and 7 <= slept[0] <= 7.5
    stuck = Recorder(httpx.Response(429))
    with pytest.raises(ProspeoError) as stopped:
        await stuck.client(slept=[], max_retries=2).enrich_person(linkedin_url="https://www.linkedin.com/in/ada")
    assert stopped.value.status == 429 and len(stuck.requests) == 3


async def test_an_unreachable_prospeo_and_an_unreadable_answer_are_plain_failures():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    with pytest.raises(ProspeoError) as gone:
        await ProspeoClient(KEY, transport=httpx.MockTransport(down), sleep=lambda s: _nothing(), max_retries=1).account()
    assert gone.value.status == 502 and KEY not in str(gone.value)
    with pytest.raises(ProspeoError) as garbled:
        await Recorder(httpx.Response(200, text="<html>")).client().account()
    assert garbled.value.status == 502


async def _nothing() -> None:
    return None


async def test_the_account_call_is_a_free_get_with_the_key():
    seen = Recorder(httpx.Response(200, json=ACCOUNT))
    reply = await seen.client().account()
    assert (seen.requests[0].method, seen.requests[0].url.path, seen.requests[0].headers["x-key"]) == ("GET", "/account-information", KEY) and reply.data["response"]["remaining_credits"] == 1899
