"""Google Ads (B16-2): a daily read of the account's spend, impressions and clicks into the metric store. Read only: only GAQL searches are made, nothing is created, changed or paused.

Spend is in the account's own currency (the unit shows it) and is never summed across currencies. Creating campaigns paused is X-2 and not part of this spec.
The engine requires every field saved: when the account has no manager account, enter the customer id again as the manager (login customer) id; it is then sent as the same account.
UNVERIFIED against a real account (see gtm/integrations/google_ads.py); the developer token is pending Google's approval (test accounts only until Basic access).
"""

from __future__ import annotations

from datetime import date

from gtm.integrations.google_ads import GoogleAds
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

KEYS = ("google_ads_spend", "google_ads_impressions", "google_ads_clicks", "google_ads_ctr", "google_ads_campaigns_enabled", "google_ads_campaigns_paused")


def _client(values: dict[str, str]) -> GoogleAds:
    return GoogleAds(
        developer_token=values["developer_token"],
        client_id=values["client_id"],
        client_secret=values["client_secret"],
        refresh_token=values["refresh_token"],
        customer_id=values["customer_id"],
        login_customer_id=values.get("login_customer_id"),
    )


async def _test(client: GoogleAds) -> str:
    account = await client.account()
    return f"working: {account.get('descriptiveName') or 'account found'}"


async def _fetch(client: GoogleAds, day: date) -> list[Site]:
    data = await client.day(day)
    status = await client.campaigns()
    impressions, clicks = float(data["impressions"]), float(data["clicks"])
    return [
        Site(
            "google_ads_spend", float(data["cost"]), data["currency"] or None
        ),  # the account's currency: never summed across currencies
        Site("google_ads_impressions", impressions, "count"),
        Site("google_ads_clicks", clicks, "count"),
        Site("google_ads_ctr", clicks / impressions * 100 if impressions else 0.0, "percent"),
        Site("google_ads_campaigns_enabled", float(status["enabled"]), "count"),  # the state right now, as of the run: paused ones are counted, never hidden
        Site("google_ads_campaigns_paused", float(status["paused"]), "count"),
    ]


SPEC = ToolSpec(
    tool="google_ads",
    label="Google Ads",
    about="Reads yesterday's spend, impressions, clicks and how many campaigns are enabled or paused once a day (read only) into the numbers behind the Google Ads tiles. Nothing is created, changed or paused in Google Ads.",
    fields=(
        Field("developer_token", "Google Ads developer token", secret=True),
        Field("client_id", "Google OAuth client id"),
        Field("client_secret", "Google OAuth client secret", secret=True),
        Field("refresh_token", "Google refresh token", secret=True),
        Field("customer_id", "Customer id (10 digits)"),
        Field(
            "login_customer_id", "Manager (login) customer id: same as the customer id if there is no manager account"
        ),
    ),
    cadence="daily",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="Upload the Google Ads export on Campaigns, or type the spend in Control panel > Edit tiles and numbers.",
    keys=KEYS,
)
