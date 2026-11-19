"""G2 vendor API (v1), read only: the product's rating and review count, and its reviews (to count the new ones). Only GET requests; the token is sent in the Authorization header and never logged.

The reviews are the product's ``/survey-responses`` (a probe of the live key, 19 Nov: ``/products/{id}/reviews`` is a 404 on a v1 vendor key). A survey response has star_rating, title, status, is_public, submitted_at, moderated_at, country_name, user_name ... and NO company:
the reviewer's company is read only if G2 ever sends one of COMPANY_FIELDS; ``user_name`` is a person, never used to match an account. Test connection is how a wrong guess shows up first, with a plain message and no change anywhere.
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
            raise ToolError("G2 has no product with that id (or this key cannot read its reviews). Check the product id.", access=True)
        if response.status_code != 200:
            raise ToolError(f"G2 answered {response.status_code}.")
        return response.json()

    async def product(self) -> dict[str, Any]:
        """The product's attributes: name, star rating and review count where G2 reports them."""
        return (await self._get(f"/products/{self._product}")).get("data", {}).get("attributes") or {}

    async def reviews(self) -> list[dict[str, Any]]:
        """Each published review, newest first, up to MAX_PAGES pages: ``{"id", "day", "company"}``. Only public, moderated survey responses count (one G2 has not published is not yet a review). ``company`` is None unless G2 sends one."""
        if self._reviews is not None:
            return self._reviews
        out: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            data = await self._get(f"/products/{self._product}/survey-responses", {"page[size]": PAGE, "page[number]": page})
            rows = data.get("data") or []
            for row in rows:
                attrs = row.get("attributes") or {}
                if attrs.get("is_public") is False or ("moderated_at" in attrs and not attrs["moderated_at"]):
                    continue
                if day := _day(attrs.get("submitted_at")):
                    company = next((str(attrs[k]).strip() for k in COMPANY_FIELDS if attrs.get(k)), None)
                    out.append({"id": str(row.get("id") or ""), "day": day, "company": company})
            if len(rows) < PAGE:
                break
        out.sort(key=lambda r: r["day"], reverse=True)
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
