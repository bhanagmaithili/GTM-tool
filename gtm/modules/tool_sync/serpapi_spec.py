"""SerpApi (Google Trends): a place for the account's API key, so the blog Plan can show whether interest in a topic is rising or falling and which related searches are rising.

Test connection makes the one FREE account call only (GET /account.json) and says which plan the key is on and how many searches are left. No search is made and none is counted by testing. Switched on or off here, it reads and
writes no metric value: the daily run has nothing to fetch. Trends are looked up only when an author clicks, on the CRM's own small daily limit (``content_plan.trends``).
"""
from __future__ import annotations

from datetime import date
from typing import Any

from gtm.integrations.serpapi import SerpApiClient, SerpApiError
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec


def _client(values: dict[str, str]) -> SerpApiClient:
    return SerpApiClient(values["api_key"])


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _account_text(body: Any) -> str:
    left = _int(body.get("total_searches_left")) if isinstance(body, dict) else None
    if left is None:
        return "SerpApi didn't say how many searches are left."
    plan = str(body.get("plan_name") or "").strip()
    cap = _int(body.get("searches_per_month"))
    return f"{left:,} searches left{f' on the {plan} plan' if plan else ''}{f' ({cap:,} a month)' if cap else ''}"


async def _test(client: SerpApiClient) -> str:
    try:
        reply = await client.account()
    except SerpApiError as error:
        raise error from None  # already plain words, never the key or the body
    return f"working: {_account_text(reply.data)}. Testing is free; each Google Trends search an author runs uses searches from this account."


async def _fetch(client: SerpApiClient, day: date) -> list[Site]:
    return []  # nothing to read on a schedule


SPEC = ToolSpec(
    tool="serpapi",
    label="SerpApi (Google Trends)",
    about="The API key for SerpApi, which gives the blog Plan Google Trends: whether interest in a topic is rising or falling, and the related searches that are rising. Test connection is free: it shows the plan and the searches left. Trends are looked up only when an author clicks, and only a few times a day, because every search uses the account's monthly searches.",
    fields=(Field("api_key", "SerpApi API key", secret=True),),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="",
    keys=(),
)
__all__ = ["SPEC"]
