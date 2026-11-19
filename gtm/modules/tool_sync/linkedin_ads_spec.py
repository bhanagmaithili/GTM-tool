"""LinkedIn ads (B15-2): once a day, the ad account's spend, impressions, clicks, CTR and CPC for yesterday, as site numbers in the metric store. Read only.

Spend is in the account's OWN currency and is never added across currencies: the unit on ``linkedin_ads_spend`` and ``linkedin_ads_cpc`` is the currency code (USD, INR, ...), one currency per run.
v1 writes site totals only. Spend per campaign into the Campaigns spend records (AdExportRecord) is a later step; until then the ads export upload on Campaigns stays the fallback.

UNVERIFIED: field names and request shapes follow LinkedIn's documentation as known and have never run against LinkedIn; Advertising API access approval is pending.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_ads import LinkedInAds
from gtm.modules.tool_sync.scopes import can_do
from gtm.modules.tool_sync.linkedin_check import check_version as _check_version
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

KEYS = ("linkedin_ads_spend", "linkedin_ads_impressions", "linkedin_ads_clicks", "linkedin_ads_ctr", "linkedin_ads_cpc")


def _client(values: dict[str, str]) -> LinkedInAds:
    return LinkedInAds(values["client_id"], values["client_secret"], values["refresh_token"], values["ad_account_id"], version=values.get("api_version"))


async def _test(client: Any) -> str:
    account = await client.account()
    return f"working: {account.get('name') or 'ad account found'}"


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


async def _fetch(client: Any, day: date) -> list[Site]:
    currency = str((await client.account()).get("currency") or "USD").upper()
    rows = await client.day_campaigns(day)
    spend = sum(_number(r.get("costInLocalCurrency")) for r in rows)  # one account, one currency
    impressions = sum(_number(r.get("impressions")) for r in rows)
    clicks = sum(_number(r.get("clicks")) for r in rows)
    return [
        Site("linkedin_ads_spend", spend, currency),
        Site("linkedin_ads_impressions", impressions, "count"),
        Site("linkedin_ads_clicks", clicks, "count"),
        Site("linkedin_ads_ctr", clicks / impressions * 100 if impressions else 0.0, "percent"),
        Site("linkedin_ads_cpc", spend / clicks if clicks else 0.0, currency),
    ]


def _scopes(client: Any) -> tuple[bool | None, str]:
    return can_do(getattr(client, "scopes", []), "rw_ads", "change campaigns", "LinkedIn")


SPEC = ToolSpec(
    tool="linkedin_ads",
    label="LinkedIn (ads)",
    about="Reads yesterday's ad spend, impressions and clicks for the LinkedIn ad account once a day (read only) into the numbers behind the Campaigns and Be there tiles. Nothing is created or changed in Campaign Manager.",
    fields=(
        Field("client_id", "LinkedIn app client id"),
        Field("client_secret", "LinkedIn app client secret", secret=True),
        Field("refresh_token", "LinkedIn refresh token", secret=True),
        Field("ad_account_id", "Ad account id (for example 515605957)"),
        Field("api_version", "LinkedIn API version (optional; YYYYMM, leave empty for the CRM default; type a newer one if LinkedIn retires it)", optional=True),
    ),
    cadence="daily",
    check=_check_version,
    make_client=_client,
    test=_test,
    fetch=_fetch,
    scopes_check=_scopes,
    csv_fallback="Upload the LinkedIn ads export on Campaigns (the ads export upload).",
    keys=KEYS,
)
__all__ = ["SPEC", "ToolError"]
