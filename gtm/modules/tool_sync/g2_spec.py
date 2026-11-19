"""G2 (A6-1): every Tuesday, the product's review count, its rating and how many reviews arrived in the week, into the metric store. Read only.

Closing a review ask when its review shows up (the second half of A6-1) is in g2_asks.py: `pull` matches the week's reviews to accounts by company name and closes the one open Review ask, once.
"""

from __future__ import annotations

from datetime import date, timedelta

from gtm.integrations.brevo import ToolError
from gtm.integrations.g2 import G2
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.tool_sync import g2_asks
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec
from gtm.platform.types import utc_now_naive

KEYS = ("g2_review_count", "g2_rating", "g2_new_reviews")


def _client(values: dict[str, str]) -> G2:
    return G2(values["api_token"], values["product_id"])


async def _test(client: G2) -> str:
    product = await client.product()
    return f"working: {product.get('name') or 'product found'}"


async def _fetch(client: G2, week: date) -> list[Site]:
    product = await client.product()
    days = await client.review_days()
    end = week + timedelta(days=6)
    rating = product.get("avg_rating") or product.get("star_rating") or product.get("rating") or 0
    count = product.get("review_count") or len(days)
    return [
        Site("g2_review_count", float(count), "count"),
        Site("g2_rating", float(rating), "stars"),
        Site("g2_new_reviews", float(sum(1 for d in days if week <= d <= end)), "count"),
    ]


async def _pull(session: AsyncSession, client: G2, week: date) -> dict[str, int]:
    return await g2_asks.close_for(session, await client.reviews(), week, utc_now_naive())


SPEC = ToolSpec(
    tool="g2",
    label="G2 (reviews)",
    about="Every Tuesday reads the product's review count, rating and new reviews for last week (read only) into the numbers behind the Reviews tiles. Nothing is posted or changed on G2.",
    fields=(Field("api_token", "G2 vendor API token", secret=True), Field("product_id", "G2 product id")),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    pull=_pull,
    csv_fallback="Type the review count and rating in Control panel > Edit tiles and numbers.",
    keys=KEYS,
)
__all__ = ["SPEC", "ToolError"]
