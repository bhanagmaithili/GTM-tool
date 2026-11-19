"""One LinkedIn-Version for every LinkedIn client; a 426 says plainly that the version was retired; an admin can set another without a deploy."""
from __future__ import annotations

import httpx
import pytest

from gtm.integrations import linkedin_version
from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_ads import LinkedInAds
from gtm.integrations.linkedin_leads import LinkedInLeads
from gtm.integrations.linkedin_page import LinkedInPage
from gtm.integrations.linkedin_posts import API_VERSION, LinkedInPosts
from gtm.modules.tool_sync.linkedin_check import check_version


def _http(seen: list[str], status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("accessToken"):
            return httpx.Response(200, json={"access_token": "T", "scope": "r_ads"})
        seen.append(request.headers["linkedin-version"])
        return httpx.Response(status, json={"name": "A", "elements": []})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_one_default_for_all_four_clients():
    assert API_VERSION == linkedin_version.DEFAULT and linkedin_version.DEFAULT >= "202606"
    http = httpx.AsyncClient()
    for c in (LinkedInAds("a", "b", "c", "1", http), LinkedInLeads("a", "b", "c", "1", http), LinkedInPage("a", "b", "c", "1", http), LinkedInPosts("a", "b", "c", http)):
        assert (c.version if hasattr(c, "version") else None) == linkedin_version.DEFAULT


@pytest.mark.parametrize("cls", [LinkedInAds, LinkedInLeads, LinkedInPage])
async def test_header_uses_the_set_version_and_a_bad_one_falls_back(cls):
    seen: list[str] = []
    await cls("a", "b", "c", "1", _http(seen), version="202701").account() if cls is not LinkedInPage else await cls("a", "b", "c", "1", _http(seen), version="202701")._get("/x", {})
    assert seen == ["202701"]
    assert cls("a", "b", "c", "1", None, version="soon").version == linkedin_version.DEFAULT


@pytest.mark.parametrize("cls", [LinkedInAds, LinkedInLeads])
async def test_426_says_the_version_was_retired(cls):
    with pytest.raises(ToolError) as e:
        await cls("a", "b", "c", "1", _http([], 426), version="202411").account()
    assert "LinkedIn retired the API version the CRM sends (202411); the CRM needs a newer one" in str(e.value)


async def test_426_on_the_page_and_posts():
    with pytest.raises(ToolError, match="retired the API version the CRM sends"):
        await LinkedInPage("a", "b", "c", "1", _http([], 426))._get("/x", {})
    from gtm.modules.content.tool_publish import ToolSaysNo

    refusal = LinkedInPosts("a", "b", "c", _http([]))._refusal(httpx.Response(426), "the post")
    assert isinstance(refusal, ToolSaysNo) and "retired the API version" in str(refusal)


def test_saving_a_malformed_version_is_refused():
    check_version({"api_version": ""})
    check_version({"api_version": "202611"})
    for bad in ("2026", "202613", "v1"):
        with pytest.raises(ToolError):
            check_version({"api_version": bad})
