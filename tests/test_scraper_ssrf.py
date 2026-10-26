"""Server-side scrapers only reach public http(s) addresses — every hop.

The company domain, the demo's client domain and a prospect's LinkedIn URL are
all user-editable, and the backend fetched them (following redirects) with no
address check, so a domain like "localhost:6333" or a site that 302s to the
cloud metadata endpoint could make the server talk to in-cluster services.
Scraper error text (stored on demos and returned to the browser) carried raw
exception messages. DNS is stubbed and HTTP is a MockTransport — no network.
"""
from __future__ import annotations

import asyncio
import socket
from types import SimpleNamespace

import httpx

from app.clients import brand_scraper, playwright_scraper, web_search


def _stub_dns(monkeypatch, mapping: dict[str, str]):
    async def fake_getaddrinfo(self, host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (mapping[host], port or 443))]

    monkeypatch.setattr(asyncio.base_events.BaseEventLoop, "getaddrinfo", fake_getaddrinfo)


def _mock_http(monkeypatch, module, handler):
    real = httpx.AsyncClient
    seen: list[str] = []

    def recording(request):
        seen.append(str(request.url))
        return handler(request)

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(recording)
        return real(*args, **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", factory)
    return seen


def test_company_scrape_stops_at_a_redirect_into_the_cluster(monkeypatch):
    _stub_dns(monkeypatch, {"acme.example": "93.184.216.34", "10.0.0.5": "10.0.0.5"})

    def handler(request):
        if request.url.host == "acme.example":
            return httpx.Response(302, headers={"Location": "http://10.0.0.5/admin"})
        return httpx.Response(200, text="<main>" + "internal secrets " * 20 + "</main>")

    seen = _mock_http(monkeypatch, web_search, handler)

    result = asyncio.run(web_search.WebSearchClient().scrape_company_pages("acme.example"))

    assert result["pages_scraped"] == 0
    assert all("10.0.0.5" not in url for url in seen)


def test_company_scrape_never_requests_a_private_domain(monkeypatch):
    _stub_dns(monkeypatch, {"127.0.0.1": "127.0.0.1"})
    seen = _mock_http(monkeypatch, web_search, lambda request: httpx.Response(200, text="x" * 500))

    result = asyncio.run(web_search.WebSearchClient().scrape_company_pages("127.0.0.1"))

    assert result["pages_scraped"] == 0
    assert seen == []


def test_brand_scrape_refuses_the_metadata_endpoint_with_a_fixed_message(monkeypatch):
    _stub_dns(monkeypatch, {"169.254.169.254": "169.254.169.254"})
    seen = _mock_http(monkeypatch, brand_scraper, lambda request: httpx.Response(200, text="<html></html>"))

    result = asyncio.run(brand_scraper.scrape_brand("http://169.254.169.254/latest/meta-data"))

    assert seen == []
    assert result["error"] == "The website address is not a public http(s) site."


def test_brand_scrape_error_does_not_leak_exception_text(monkeypatch):
    _stub_dns(monkeypatch, {"acme.example": "93.184.216.34"})

    def handler(request):
        raise httpx.ConnectError("connect to 10.9.8.7:5432 refused (internal-db.svc)")

    _mock_http(monkeypatch, brand_scraper, handler)
    result = asyncio.run(brand_scraper.scrape_brand("acme.example"))
    assert result["error"] == "Could not fetch the website."


def test_brand_scrape_drops_a_javascript_logo(monkeypatch):
    _stub_dns(monkeypatch, {"acme.example": "93.184.216.34"})
    html = '<html><head><meta property="og:image" content="javascript:alert(1)"></head></html>'
    _mock_http(monkeypatch, brand_scraper, lambda request: httpx.Response(200, text=html))
    result = asyncio.run(brand_scraper.scrape_brand("acme.example"))
    assert result["logo_url"] == ""


def test_linkedin_urls_are_normalised_and_restricted_to_linkedin():
    assert playwright_scraper.normalise_linkedin_url("linkedin.com/in/jane") == "https://linkedin.com/in/jane"
    assert playwright_scraper.normalise_linkedin_url("https://www.linkedin.com/in/jane").startswith("https://www.")
    for bad in ["https://evil.example/in/jane", "javascript:alert(1)", "file:///etc/passwd", ""]:
        try:
            playwright_scraper.normalise_linkedin_url(bad)
        except playwright_scraper.UnsafeURLError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_linkedin_scrape_refuses_before_starting_a_browser(monkeypatch):
    _stub_dns(monkeypatch, {"www.linkedin.com": "10.0.0.9"})
    result = asyncio.run(playwright_scraper.scrape_linkedin_profile("https://www.linkedin.com/in/jane"))
    assert result["error"] == "Not a public LinkedIn profile URL."


class _Route:
    def __init__(self, url):
        self.request = SimpleNamespace(url=url)
        self.outcome = None

    async def abort(self):
        self.outcome = "abort"

    async def continue_(self):
        self.outcome = "continue"


def test_browser_requests_to_private_hosts_are_aborted(monkeypatch):
    _stub_dns(monkeypatch, {"www.linkedin.com": "13.107.42.14", "redis": "10.0.0.3"})

    def run(url):
        route = _Route(url)
        asyncio.run(playwright_scraper._guard_route(route))
        return route.outcome

    assert run("https://www.linkedin.com/in/jane") == "continue"
    assert run("http://redis:6379/") == "abort"
    assert run("https://www.linkedin.com/logo.png") == "abort"
    assert run("file:///etc/passwd") == "abort"
