"""Reddit Ads (B17-1): a daily read of the account's spend, impressions, clicks and click-through rate for yesterday, into the metric store. Read only.

Spend is converted from Reddit's micro-units to the account currency (unit = the account currency code when Reddit's account answer carries one, else the literal "currency"); the CRM does not convert between currencies. Creating campaigns (paused) is X-2 and
is not part of this. Endpoint and field names are unverified against a real account (API access approval pending); see gtm/integrations/reddit_ads.py.
"""

from __future__ import annotations

from datetime import date

from gtm.integrations.brevo import ToolError
from gtm.integrations.reddit_ads import RedditAds, spend_dollars
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

KEYS = ("reddit_ads_spend", "reddit_ads_impressions", "reddit_ads_clicks", "reddit_ads_ctr")


def _client(values: dict[str, str]) -> RedditAds:
    return RedditAds(values["client_id"], values["client_secret"], values["refresh_token"], values["ad_account_id"])


async def _test(client: RedditAds) -> str:
    account = await client.account()
    return f"working: {account.get('name') or 'ad account found'}"


async def _fetch(client: RedditAds, day: date) -> list[Site]:
    report = await client.day_report(day)
    code = str((await client.account()).get("currency") or "").strip().upper()
    unit = (
        code if len(code) == 3 and code.isalpha() else "currency"
    )  # an unknown currency stays the plain word, never a guess
    impressions, clicks = report["impressions"], report["clicks"]
    return [
        Site("reddit_ads_spend", spend_dollars(report["spend"]), unit),
        Site("reddit_ads_impressions", impressions, "count"),
        Site("reddit_ads_clicks", clicks, "count"),
        Site("reddit_ads_ctr", clicks / impressions * 100 if impressions else 0.0, "percent"),
    ]


SPEC = ToolSpec(
    tool="reddit_ads",
    label="Reddit (ads)",
    about="Reads yesterday's Reddit ad spend, impressions and clicks once a day (read only) into the numbers behind the ads tiles. Nothing is created or changed in Reddit.",
    fields=(
        Field("client_id", "Reddit app client id"),
        Field("client_secret", "Reddit app client secret", secret=True),
        Field("refresh_token", "Reddit refresh token", secret=True),
        Field("ad_account_id", "Reddit ad account id"),
    ),
    cadence="daily",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="Upload the Reddit ads export on Campaigns (Ads exports).",
    keys=KEYS,
)
__all__ = ["SPEC", "ToolError"]
