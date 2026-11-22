"""BeaconTrack, read only. BeaconTrack runs on Supabase, so this reads its PostgREST API with the project URL and the PUBLISHABLE (anon) key: only GET requests.

The CRM refuses a service_role key (a JWT whose role claim says so, or an ``sb_secret_`` key) before any network call: ``check_key`` only decodes the claim, it never verifies or sends anything.
Its tables are not known to us: ``tables()`` lists what the key can see, and the sync reads only the two tables an admin names. Secrets are never logged or put in an error message.
UNVERIFIED against the real project: Supabase may hide the table list from the publishable key, which ``tables()`` reports as ``None`` instead of an error.
"""
from __future__ import annotations

import base64
import json
import re
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

from gtm.integrations.brevo import ToolError

_TIMEOUT = 30
PAGE = 1000
MAX_PAGES = 50  # 50,000 answers in a week is far past anything real; this only stops a runaway loop
TABLE = re.compile(r"^[a-z0-9_]{1,63}$")
DATE_COLUMNS = ("created_at", "checked_at", "run_at", "answered_at", "date", "timestamp")
ENGINE_COLUMNS = ("engine", "model", "provider", "platform")
MENTION_COLUMNS = ("mentioned", "brand_mentioned", "is_mentioned", "mentions", "beacon_mentioned", "cited", "cited_url")  # a table that only records citations: a citation is the mention
CITE_COLUMNS = ("cited", "brand_cited", "is_cited", "citations", "beacon_cited", "cited_url")
PROMPT_COLUMNS = ("prompt_id", "prompt", "question_id", "question", "query")
# What the AI answers monitor is sent. First real facts (Data, 23 Nov): aeo_mentions has id, site_id, platform (the engine), query (the prompt text), response_snippet (the answer text); aeo_tracked_queries has id, site_id, query_text, category, prompt_type. The cited-addresses column and the date column are still UNVERIFIED. The first column name found wins.
ANSWER_COLUMNS = ("response_snippet", "answer_text", "answer", "response_text", "response", "content", "text")
CITED_COLUMNS = ("cited_urls", "citations", "sources", "source_urls", "cited_url", "urls")
PROMPT_TEXT_COLUMNS = ("query_text", "prompt_text", "prompt", "question", "query", "text", "name")
PROMPT_KEY_COLUMNS = ("id", "prompt_id", "question_id")
URL_KEYS = ("url", "link", "uri", "source", "href")
MAX_URLS = 30


def check_url(value: str) -> str:
    """https://<project>.supabase.co and nothing else (no path, query or other host)."""
    parts = urlparse((value or "").strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(".supabase.co") or parts.path not in ("", "/") or parts.query or parts.username:
        raise ToolError("The project URL must look like https://<project>.supabase.co.")
    return f"https://{host}"


def check_key(value: str) -> str:
    """Only a publishable (anon) key. A service_role key, an sb_secret_ key or anything unreadable is refused here, with no network call."""
    key = (value or "").strip()
    if key.startswith("sb_secret_"):
        raise ToolError("That is a Supabase secret key. Only the publishable (anon) key may be saved here.")
    if key.startswith("sb_publishable_"):
        return key
    try:
        head, payload, _signature = key.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        role = claims.get("role") if isinstance(claims, dict) else None
    except (ValueError, TypeError):
        raise ToolError("That does not look like a Supabase publishable (anon) key.") from None
    if role == "service_role":
        raise ToolError("This looks like a service_role key. Only the publishable (anon) key may be saved here.")
    if role != "anon":
        raise ToolError("That does not look like a Supabase publishable (anon) key.")
    return key


def pick(columns: list[str], wanted: tuple[str, ...]) -> str | None:
    lowered = {c.lower(): c for c in columns}
    return next((lowered[w] for w in wanted if w in lowered), None)


def url_list(value: Any) -> list[str]:
    """The addresses in a cited-sources cell: a list of strings or of {url|link|uri|source|href} objects, JSON text of either, or text separated by commas, spaces or new lines. Only http(s) addresses, in order, once each, at most MAX_URLS."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in ("[", "{"):
            try:
                return url_list(json.loads(text))
            except ValueError:
                pass
        found = re.findall(r"https?://[^\s,;\"'<>\]\[)]+", text)
    elif isinstance(value, dict):
        found = next((url_list(value[k]) for k in URL_KEYS if k in value and url_list(value[k])), [])
    elif isinstance(value, (list, tuple)):
        found = [u for item in value for u in url_list(item)]
    else:
        found = []
    out: list[str] = []
    for address in found:
        address = address.rstrip(".")
        if address not in out and urlparse(address).hostname:
            out.append(address)
    return out[:MAX_URLS]


class BeaconTrack:
    def __init__(self, url: str, anon_key: str, prompts_table: str | None = None, answers_table: str | None = None, http: httpx.AsyncClient | None = None) -> None:
        self._url, self._key, self._http = url.rstrip("/"), anon_key, http
        self.prompts_table, self.answers_table = (prompts_table or "").strip() or None, (answers_table or "").strip() or None

    async def _get(self, path: str, params: list[tuple[str, str]] | None = None, extra: dict[str, str] | None = None) -> httpx.Response:
        headers = {"apikey": self._key, "Authorization": f"Bearer {self._key}", "Accept": "application/json", **(extra or {})}
        try:
            if self._http is not None:
                return await self._http.get(self._url + path, params=params, headers=headers)
            async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                return await http.get(self._url + path, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("BeaconTrack (Supabase) could not be reached.") from error

    async def tables(self) -> dict[str, list[str]] | None:
        """Table or view name to its columns, from the OpenAPI listing at /rest/v1/. None when Supabase hides the listing from this key (a finding, not an error)."""
        response = await self._get("/rest/v1/")
        if response.status_code in (401, 403):
            text = response.text.lower()
            if "invalid" in text and ("api key" in text or "jwt" in text):
                raise ToolError("Supabase refused the key. Check the project URL and paste the publishable (anon) key again.", access=True)
            return None
        if response.status_code != 200:
            raise ToolError(f"Supabase answered {response.status_code}.")
        doc = response.json()
        schemas = (doc.get("definitions") if isinstance(doc.get("definitions"), dict) else None) or ((doc.get("components") or {}).get("schemas") or {})
        return {name: sorted((body.get("properties") or {}).keys()) for name, body in schemas.items() if isinstance(body, dict) and TABLE.match(name)}

    async def columns(self, table: str) -> list[str]:
        listed = await self.tables()
        if listed is not None:
            if table not in listed:
                raise ToolError(f"Supabase does not expose a table named {table} to this key. Run Test connection to see the ones it does.")
            return listed[table]
        rows = await self._rows(table, [("limit", "1")], page=False)
        return sorted(rows[0].keys()) if rows else []

    async def _rows(self, table: str, params: list[tuple[str, str]], page: bool = True) -> list[dict[str, Any]]:
        if not TABLE.match(table):
            raise ToolError("A table name may only have lower-case letters, digits and underscores.")
        out: list[dict[str, Any]] = []
        for number in range(MAX_PAGES if page else 1):
            extra = {"Range-Unit": "items", "Range": f"{number * PAGE}-{number * PAGE + PAGE - 1}"} if page else None
            response = await self._get(f"/rest/v1/{table}", params, extra)
            if response.status_code in (401, 403):
                raise ToolError("Supabase refused the read. Row-level security may hide this table from the publishable key.", access=True)
            if response.status_code == 404:
                raise ToolError(f"Supabase has no table named {table}.")
            if response.status_code not in (200, 206):
                raise ToolError(f"Supabase answered {response.status_code}.")
            rows = response.json()
            out += rows
            if len(rows) < PAGE:
                break
        return out

    async def prompt_count(self) -> int | None:
        if not self.prompts_table:
            return None
        return len(await self._rows(self.prompts_table, [("select", "*")]))

    async def prompts(self) -> tuple[list[dict[str, Any]], list[str]]:
        """Every row of the prompts table the admin named, with its columns; none when no table is named."""
        if not self.prompts_table:
            return [], []
        return await self._rows(self.prompts_table, [("select", "*")]), await self.columns(self.prompts_table)

    async def week_answers(self, monday: date) -> tuple[list[dict[str, Any]], list[str]]:
        """The answers created from Monday to Sunday (inclusive), with the table's columns."""
        if not self.answers_table:
            raise ToolError("Choose the answers table first (run Test connection to see the tables).")
        columns = await self.columns(self.answers_table)
        when = pick(columns, DATE_COLUMNS)
        if when is None:
            raise ToolError(f"The answers table {self.answers_table} has no date column I can read (looked for: {', '.join(DATE_COLUMNS)}). Its columns: {', '.join(columns) or 'none seen'}.")
        params = [("select", "*"), (when, f"gte.{monday.isoformat()}T00:00:00"), (when, f"lt.{(monday + timedelta(days=7)).isoformat()}T00:00:00"), ("order", f"{when}.asc,id.asc")]  # a stable order: Supabase returns rows unsorted, and a page boundary must not repeat or skip a row
        return await self._rows(self.answers_table, params), columns
