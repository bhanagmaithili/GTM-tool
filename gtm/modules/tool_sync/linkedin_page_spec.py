"""LinkedIn company page (B12-3): once a day, the page's followers, visitors and the day's post statistics into the metric store. Read only.

HONEST STATUS: the endpoints and response fields were written from LinkedIn's Community Management API documentation as known and are UNVERIFIED against a real token.
The access this needs (the Community Management API product on the LinkedIn app, scope r_organization_social / rw_organization_admin) is a pending approval. Test connection is the first check.
"""

from __future__ import annotations

from datetime import date

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_page import LinkedInPage
from gtm.modules.tool_sync.scopes import can_do
from gtm.modules.tool_sync.linkedin_check import check_version as _check_version
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

KEYS = (
    "linkedin_company_followers",
    "linkedin_company_impressions",
    "linkedin_company_unique_visitors",
    "linkedin_company_clicks",
    "linkedin_company_reactions",
    "linkedin_company_engagement_rate",
)


def _client(values: dict[str, str]) -> LinkedInPage:
    return LinkedInPage(values["client_id"], values["client_secret"], values["refresh_token"], values["page_id"], version=values.get("api_version"))


async def _test(client: LinkedInPage) -> str:
    return f"working: {await client.followers()} followers"


async def _fetch(client: LinkedInPage, day: date) -> list[Site]:
    followers = await client.followers()
    page = await client.page_stats(day)
    shares = await client.share_stats(day)
    impressions = shares["impressions"]
    rate = shares["engagement"] * 100 if shares["engagement"] <= 1 else shares["engagement"]
    return [
        Site("linkedin_company_followers", float(followers), "count"),
        Site("linkedin_company_impressions", impressions, "count"),
        Site("linkedin_company_unique_visitors", page["unique_visitors"], "count"),
        Site("linkedin_company_clicks", shares["clicks"], "count"),
        Site("linkedin_company_reactions", shares["reactions"], "count"),
        Site("linkedin_company_engagement_rate", rate, "percent"),
    ]


def _scopes(client: LinkedInPage) -> tuple[bool | None, str]:
    return can_do(getattr(client, "scopes", []), "w_organization_social", "post", "LinkedIn")


SPEC = ToolSpec(
    tool="linkedin_page",
    label="LinkedIn (company page, id 91181359)",
    about="Reads the company page's followers, visitors and post statistics once a day (read only) into the numbers behind the Be there tiles. Nothing is posted or changed on LinkedIn.",
    fields=(
        Field("client_id", "LinkedIn app client id"),
        Field("client_secret", "LinkedIn app client secret", secret=True),
        Field("refresh_token", "LinkedIn refresh token", secret=True),
        Field("page_id", "LinkedIn page id (91181359)"),
        Field("api_version", "LinkedIn API version (optional; YYYYMM, leave empty for the CRM default; type a newer one if LinkedIn retires it)", optional=True),
    ),
    cadence="daily",
    check=_check_version,
    make_client=_client,
    test=_test,
    fetch=_fetch,
    scopes_check=_scopes,
    csv_fallback="Upload the LinkedIn analytics export on Assets > Upload metrics (LinkedIn), or type the numbers in Control panel > Edit tiles and numbers.",
    keys=KEYS,
)
__all__ = ["SPEC", "ToolError"]
