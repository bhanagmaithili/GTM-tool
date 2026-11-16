"""Google's read-only reporting APIs for the weekly sync: Search Console (searchAnalytics.query) and GA4 (runReport), as one service account.

Read-only on purpose: the two scopes below can only read, and the only calls made are report queries. Holds no state and never logs or returns the key or a token.
The ``ReportingClient`` protocol is what the sync service uses, so tests give it a fake and nothing in a test reaches Google.
"""

from __future__ import annotations

import json
import time
from datetime import date
from typing import Any, Protocol
from urllib.parse import quote

import httpx
import jwt

SCOPES = ("https://www.googleapis.com/auth/webmasters.readonly", "https://www.googleapis.com/auth/analytics.readonly")
TOKEN_URL = "https://oauth2.googleapis.com/token"
SEARCH_CONSOLE = "https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
GA4 = "https://analyticsdata.googleapis.com/v1beta/properties/{property}:runReport"
URL_INSPECTION = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
PAGE_ROWS = 25000
_TIMEOUT = 60


class GoogleReportError(Exception):
    """Google said no or could not be reached. ``access``: the service account has not been added to that property (or the API is not enabled)."""

    def __init__(self, message: str, *, status: int | None = None, access: bool = False) -> None:
        super().__init__(message)
        self.status, self.access = status, access


class ReportingClient(Protocol):
    async def search_analytics(
        self, site: str, start: date, end: date, *, dimensions: list[str], exclude_query_regex: str | None = None
    ) -> list[dict[str, Any]]:
        """Rows as Search Console returns them: ``keys`` (one per dimension), clicks, impressions, ctr (0 to 1), position. No dimensions gives one total row."""

    async def ga4_report(
        self,
        property_id: str,
        start: date,
        end: date,
        *,
        dimensions: list[str],
        metrics: list[str],
        dimension_filter: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """One dict per row: each dimension and metric by name, metrics as numbers. ``dimension_filter`` is GA4's own filter JSON."""

    async def inspect_url(self, site: str, url: str) -> dict[str, Any]:
        """Search Console URL Inspection for one URL: ``verdict`` (PASS means indexed) and ``coverageState``. Read only."""


def parse_key(text: str) -> dict[str, Any]:
    """The service account JSON, checked. Raises ValueError with a plain message that never repeats the key."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as error:
        raise ValueError("That is not valid JSON. Paste the whole key file.") from error
    if (
        not isinstance(data, dict)
        or data.get("type") != "service_account"
        or not data.get("client_email")
        or not data.get("private_key")
    ):
        raise ValueError("That is not a service account key (it needs type, client_email and private_key).")
    return data


class GoogleReporting:
    def __init__(self, key: dict[str, Any], http: httpx.AsyncClient | None = None) -> None:
        self._key, self._http, self._token, self._expires = key, http, None, 0.0

    async def _post(self, url: str, **kwargs: Any) -> httpx.Response:
        if self._http is not None:
            return await self._http.post(url, **kwargs)
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            return await client.post(url, **kwargs)

    async def _bearer(self) -> str:
        if self._token and time.time() < self._expires - 60:
            return self._token
        now = int(time.time())
        claims = {
            "iss": self._key["client_email"],
            "scope": " ".join(SCOPES),
            "aud": self._key.get("token_uri") or TOKEN_URL,
            "iat": now,
            "exp": now + 3600,
        }
        assertion = jwt.encode(claims, self._key["private_key"], algorithm="RS256")
        try:
            response = await self._post(
                claims["aud"],
                data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion},
            )
        except httpx.HTTPError as error:
            raise GoogleReportError("Google could not be reached.") from error
        if response.status_code != 200:
            raise GoogleReportError(
                "Google did not accept the service account key. Save a fresh key.",
                status=response.status_code,
                access=True,
            )
        body = response.json()
        self._token, self._expires = body["access_token"], time.time() + int(body.get("expires_in", 3600))
        return self._token

    async def _call(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        token = await self._bearer()
        try:
            response = await self._post(url, json=payload, headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as error:
            raise GoogleReportError("Google could not be reached.") from error
        if response.status_code in (401, 403, 404):
            raise GoogleReportError(
                "Google refused the report: add the service account's email as a user of that property, and check the API is enabled.",
                status=response.status_code,
                access=True,
            )
        if response.status_code != 200:
            raise GoogleReportError(f"Google answered {response.status_code}.", status=response.status_code)
        return response.json()

    async def search_analytics(
        self, site: str, start: date, end: date, *, dimensions: list[str], exclude_query_regex: str | None = None
    ) -> list[dict[str, Any]]:
        url = SEARCH_CONSOLE.format(site=quote(site, safe=""))
        body: dict[str, Any] = {
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "dataState": "final",
            "rowLimit": PAGE_ROWS,
        }
        if dimensions:
            body["dimensions"] = dimensions
        if exclude_query_regex:
            body["dimensionFilterGroups"] = [
                {
                    "groupType": "and",
                    "filters": [
                        {"dimension": "query", "operator": "excludingRegex", "expression": exclude_query_regex}
                    ],
                }
            ]
        rows: list[dict[str, Any]] = []
        while True:
            page = (await self._call(url, {**body, "startRow": len(rows)})).get("rows") or []
            rows += page
            if len(page) < PAGE_ROWS or not dimensions:
                return rows

    async def inspect_url(self, site: str, url: str) -> dict[str, Any]:
        data = await self._call(URL_INSPECTION, {"inspectionUrl": url, "siteUrl": site})
        return (data.get("inspectionResult") or {}).get("indexStatusResult") or {}

    async def ga4_report(
        self,
        property_id: str,
        start: date,
        end: date,
        *,
        dimensions: list[str],
        metrics: list[str],
        dimension_filter: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        url = GA4.format(property=property_id)
        out: list[dict[str, Any]] = []
        while True:
            body = {
                "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
                "dimensions": [{"name": d} for d in dimensions],
                "metrics": [{"name": m} for m in metrics],
                "limit": 100000,
                "offset": len(out),
            }
            if dimension_filter:
                body["dimensionFilter"] = dimension_filter
            data = await self._call(url, body)
            for row in data.get("rows") or []:
                values = {d: v.get("value") for d, v in zip(dimensions, row.get("dimensionValues") or [], strict=False)}
                values |= {
                    m: float(v.get("value") or 0) for m, v in zip(metrics, row.get("metricValues") or [], strict=False)
                }
                out.append(values)
            if len(out) >= int(data.get("rowCount") or 0) or not data.get("rows"):
                return out
