"""The Crustdata client against recorded-shape answers (httpx.MockTransport): no live call is ever made. The key must never appear in an error, a message or a return value."""
from __future__ import annotations

import json

import httpx
import pytest

from gtm.integrations.crustdata import API_VERSION, MAX_BATCH, CrustdataClient, CrustdataError, Reply

KEY = "CRUST-SECRET-KEY-9f3a"
BALANCE = {"account": {"credits": 9406.5, "recurring_credits": 10000, "recurring_credits_frequency": "monthly", "recurring_credits_refresh_date": "2026-12-01T00:00:00+00:00"}}
ENRICH = [{"matched_on": "acme.com", "match_type": "domain", "matches": [{"confidence_score": 0.99, "company_data": {"basic_info": {"name": "Acme", "primary_domain": "acme.com"}}}]}]


class Recorder:
    """A transport that records each request and answers from a script of responses (the last one repeats)."""

    def __init__(self, *responses: httpx.Response) -> None:
        self.requests: list[httpx.Request] = []
        self.script = list(responses)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]

    def client(self, **kw) -> CrustdataClient:
        slept: list[float] = kw.pop("slept", [])

        async def nap(seconds: float) -> None:
            slept.append(seconds)

        return CrustdataClient(KEY, transport=httpx.MockTransport(self), sleep=nap, **kw)


def _ok(body, **headers) -> httpx.Response:
    return httpx.Response(200, json=body, headers=headers)


async def test_every_call_sends_the_bearer_key_and_the_api_version_and_reads_the_credits_charged():
    rec = Recorder(_ok(ENRICH, **{"x-credits-used": "2"}))
    reply = await rec.client().company_enrich(domains=["acme.com"], fields=["basic_info", "headcount"])
    sent = rec.requests[0]
    assert (sent.method, str(sent.url)) == ("POST", "https://api.crustdata.com/company/enrich")
    assert sent.headers["authorization"] == f"Bearer {KEY}" and sent.headers["x-api-version"] == API_VERSION == "2025-11-01"
    assert json.loads(sent.content) == {"domains": ["acme.com"], "fields": ["basic_info", "headcount"], "exact_match": True}
    assert reply == Reply(data=ENRICH, credits=2.0, status=200)
    assert (await Recorder(_ok(ENRICH)).client().company_enrich(domains=["a.com"])).credits is None  # nothing reported: None, not 0


async def test_balance_and_endpoints_are_plain_gets_with_no_body():
    rec = Recorder(_ok(BALANCE), _ok({"endpoints": []}))
    client = rec.client()
    assert (await client.balance()).data["account"]["credits"] == 9406.5
    await client.account_endpoints(path="/company/enrich", status="enabled")
    assert [(r.method, r.url.path, r.content) for r in rec.requests] == [("GET", "/account/credits", b""), ("GET", "/account/endpoints", b"")]
    assert dict(rec.requests[1].url.params) == {"path": "/company/enrich", "status": "enabled"}


async def test_request_shapes_for_each_endpoint():
    rec = Recorder(_ok([]))
    c = rec.client()
    await c.person_enrich(["https://www.linkedin.com/in/a"], fields=["basic_profile", "experience"])
    await c.person_identify(emails=["a@acme.com"])
    await c.company_identify(names=["Acme"], exact_match=False)
    await c.contact_enrich(professional_network_profile_urls=["https://www.linkedin.com/in/a"], fields=["contact.business_emails"], verified=True)
    await c.person_search({"op": "and", "conditions": [{"field": "basic_profile.name", "type": "=", "value": "Ada"}]}, limit=5)
    await c.company_search({"op": "and", "conditions": []}, fields=["basic_info"], cursor="abc")
    bodies = [(r.url.path, json.loads(r.content)) for r in rec.requests]
    assert bodies[0] == ("/person/enrich", {"professional_network_profile_urls": ["https://www.linkedin.com/in/a"], "fields": ["basic_profile", "experience"]})
    assert bodies[1] == ("/person/identify", {"emails": ["a@acme.com"]})
    assert bodies[2] == ("/company/identify", {"names": ["Acme"], "exact_match": False})
    assert bodies[3] == ("/person/contact/enrich", {"professional_network_profile_urls": ["https://www.linkedin.com/in/a"], "fields": ["contact.business_emails"], "verified": True})
    assert bodies[4][0] == "/person/search" and bodies[4][1]["limit"] == 5 and "cursor" not in bodies[4][1]
    assert bodies[5] == ("/company/search", {"filters": {"op": "and", "conditions": []}, "limit": 25, "fields": ["basic_info"], "cursor": "abc"})


async def test_a_batch_is_at_most_25_and_one_kind_and_nothing_is_sent_otherwise():
    rec = Recorder(_ok([]))
    c = rec.client()
    with pytest.raises(CrustdataError):
        await c.company_enrich(domains=[f"d{i}.com" for i in range(MAX_BATCH + 1)])
    with pytest.raises(CrustdataError):
        await c.company_enrich(domains=["a.com"], names=["A"])
    with pytest.raises(CrustdataError):
        await c.company_enrich()
    with pytest.raises(CrustdataError):
        await c.person_identify(emails=["a@b.com"], professional_network_profile_urls=["https://www.linkedin.com/in/a"])
    with pytest.raises(CrustdataError):
        await c.person_enrich([])
    await c.company_enrich(domains=[f"d{i}.com" for i in range(MAX_BATCH)])  # exactly 25 goes through
    assert len(rec.requests) == 1


async def test_a_429_waits_the_retry_after_and_tries_again_then_succeeds():
    rec = Recorder(httpx.Response(429, headers={"retry-after": "3"}, json={"error": {"message": f"slow down {KEY}"}}), _ok(BALANCE))
    slept: list[float] = []
    reply = await rec.client(slept=slept).balance()
    assert reply.data == BALANCE and len(rec.requests) == 2
    assert len(slept) == 1 and 3.0 <= slept[0] <= 3.5  # Retry-After plus under half a second of jitter


async def test_retries_are_bounded_and_the_wait_is_capped():
    rec = Recorder(httpx.Response(503, headers={"retry-after": "9999"}, json={}))
    slept: list[float] = []
    with pytest.raises(CrustdataError) as caught:
        await rec.client(slept=slept).balance()
    assert len(rec.requests) == 4 and len(slept) == 3  # the first try and three retries, then it stops
    assert max(slept) <= 30.5 and caught.value.status == 503


async def test_out_of_credits_and_a_refused_key_are_final_and_never_retried():
    rec = Recorder(httpx.Response(402, json={"error": {"type": "insufficient_credits", "message": f"Buy credits {KEY}"}}))
    with pytest.raises(CrustdataError) as out:
        await rec.client().company_enrich(domains=["a.com"])
    assert out.value.out_of_credits and out.value.status == 402 and len(rec.requests) == 1
    forbidden = Recorder(httpx.Response(403, json={"error": {"type": "permission_error", "message": "This API key does not have access to /person/search."}}))
    with pytest.raises(CrustdataError) as denied:
        await forbidden.client().person_search({"op": "and", "conditions": []})
    assert denied.value.access is True and not denied.value.out_of_credits and len(forbidden.requests) == 1
    with pytest.raises(CrustdataError) as bad:
        await Recorder(httpx.Response(401, json={})).client().balance()
    assert bad.value.access is True and "rejected the API key" in str(bad.value)


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 422, 429, 500, 503])
async def test_an_error_never_holds_the_key_or_anything_the_body_said(status):
    body = {"error": {"type": "x", "message": f"secret detail {KEY} Bearer {KEY}"}}
    with pytest.raises(CrustdataError) as caught:
        await Recorder(httpx.Response(status, json=body)).client(max_retries=0).balance()
    text = f"{caught.value} {caught.value!r} {caught.value.args}"
    assert KEY not in text and "secret detail" not in text and caught.value.status == status


async def test_unreachable_and_unreadable_answers_say_so_without_the_key():
    def boom(request):
        raise httpx.ConnectError(f"cannot connect with {KEY}", request=request)

    slept: list[float] = []
    with pytest.raises(CrustdataError) as caught:
        await CrustdataClient(KEY, transport=httpx.MockTransport(boom), sleep=lambda s: _record(slept, s)).balance()
    assert caught.value.status == 502 and KEY not in str(caught.value) and caught.value.__cause__ is None and len(slept) == 3
    with pytest.raises(CrustdataError) as garbled:
        await Recorder(httpx.Response(200, content=b"<html>not json</html>")).client().balance()
    assert garbled.value.status == 502 and "html" not in str(garbled.value)


async def _record(slept: list[float], seconds: float) -> None:
    slept.append(seconds)
