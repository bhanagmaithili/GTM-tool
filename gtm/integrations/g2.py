"""G2 vendor API, read only: the product's rating and review count, and its reviews (to count the new ones). Only GET requests; the token is sent in the Authorization header and never logged.

The endpoint shapes follow G2's JSON:API documentation as I know it; Test connection is how a wrong guess shows up first, with a plain message and no change anywhere.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

BASE = "https://data.g2.com/api/v1"
_TIMEOUT = 30
PAGE = 100
COMPANY_FIELDS = ("reviewer_company_name", "reviewer_company", "company_name", "user_company", "company")
MAX_PAGES = 20  # 2,000 reviews is far more than a week holds; this only stops a runaway loop


class G2:
    def __init__(self, token: str, product_id: str, http: httpx.AsyncClient | None = None) -> None:
        self._token, self._product, self._http = token, product_id.strip(), http
        self._reviews: list[dict[str, Any]] | None = None

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {
            "Authorization": f"Token token={self._token}",
            "Content-Type": "application/vnd.api+json",
            "Accept": "application/vnd.api+json",  # G2 answers 406 to any other Accept value
        }
        try:
            if self._http is not None:
                response = await self._http.get(BASE + path, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                    response = await http.get(BASE + path, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("G2 could not be reached.") from error
        if response.status_code in (401, 403):
            raise ToolError(
                "G2 refused the token. Ask G2 for a fresh vendor API token and check the product id.", access=True
            )
        if response.status_code == 404:
            raise ToolError("G2 has no product with that id. Check the product id.", access=True)
        if response.status_code != 200:
            raise ToolError(f"G2 answered {response.status_code}.")
        return response.json()

    async def product(self) -> dict[str, Any]:
        """The product's attributes: name, star rating and review count where G2 reports them."""
        return (await self._get(f"/products/{self._product}")).get("data", {}).get("attributes") or {}

    async def reviews(self) -> list[dict[str, Any]]:
        """Each review, newest first, up to MAX_PAGES pages: ``{"id", "day", "company"}``. The reviewer's company is read from the first of these attributes G2 sends (names are UNVERIFIED against a real token); None when G2 shows none."""
        if self._reviews is not None:
            return self._reviews
        out: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            data = await self._get(
                f"/products/{self._product}/reviews",
                {"page[size]": PAGE, "page[number]": page, "sort": "-submitted_at"},
            )
            rows = data.get("data") or []
            for row in rows:
                attrs = row.get("attributes") or {}
                if day := _day(attrs.get("submitted_at")):
                    company = next((str(attrs[k]).strip() for k in COMPANY_FIELDS if attrs.get(k)), None)
                    out.append({"id": str(row.get("id") or ""), "day": day, "company": company})
            if len(rows) < PAGE:
                break
        self._reviews = out
        return out

    async def review_days(self) -> list[date]:
        """The submitted day of each review, newest first."""
        return [r["day"] for r in await self.reviews()]


def _day(value: Any) -> date | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date() if value else None
    except ValueError:
        return None
