"""'Seen on the page': the CRM checks what a finding quotes against the live page, so a misread (a wrong number, text that is not there, text a reader cannot see) is visible before anyone acts on it.

For a Site audit / Website sanity / Live page finding that names a page and quotes something (its ``excerpt``, or text in quotation marks in its title or detail), the page is read once (the same GET-only page reader as the
audit's input; raw HTML as well as the visible text) and every quote is looked for:
- ``verified_visible``: found in the text a reader can see (hidden elements are left out: the hidden attribute, aria-hidden, inline display:none or visibility:hidden; a class hidden by a style sheet cannot be told apart);
- ``in_html_only``: found only in the page source (a hidden block, a script, an attribute), not in what is shown;
- ``not_found``: in neither (the audit may have misread; figures in the quote that are not on the page are named);
- ``not_checked``: the page could not be read (the reason is given); never shown as seen.
Only beacon.li and its subdomains are ever fetched; any other host is ``not_checked`` (not our own site).
The result is kept in the finding's meta (``seen``, ``seen_note``). Nothing is changed on the page and no Studio call is made. A finding with no quote is left as it was.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import urlsplit

from gtm.modules.marketing_plan import page_text

AUDITS = ("site", "website_sanity", "live_page")
MAX_PAGES = 8
MIN = 8  # a quote shorter than this is not matched (too easy to find by chance)
_QUOTE = re.compile(r"[\"“”‘’']([^\"“”‘’']{%d,300})[\"“”‘’']" % MIN)
_FIGURE = re.compile(r"\d[\d,.]*\s?(?:%|x|×)?")
_ZERO = dict.fromkeys(map(ord, "​‌‍﻿"), None)
LABELS = {"verified_visible": "Seen on the page", "in_html_only": "In the page source only, not visible", "not_found": "Quoted text not found: the audit may have misread"}


def fold(text: str) -> str:
    """Case, quote style, dashes and white space folded, so the same words match."""
    text = (text or "").translate(_ZERO).replace(" ", " ").lower()
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("–", "-"), ("—", "-")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def quotes(row: dict[str, Any]) -> list[str]:
    """What the finding quotes: its excerpt, else the quoted text in its title and detail. An excerpt is split at an ellipsis, each part (long enough) is looked for."""
    excerpt = str((row.get("raw") or {}).get("excerpt") or "").strip()
    if excerpt:
        parts = [p.strip(" \"“”'‘’") for p in re.split(r"…|\.\.\.", excerpt)]
        return [p for p in parts if len(p) >= MIN] or ([excerpt] if len(excerpt) >= 3 else [])
    return [m.group(1).strip() for m in _QUOTE.finditer(f"{row.get('title') or ''}\n{row.get('detail') or ''}")]


def _verdict(found: list[str], page: dict[str, Any]) -> tuple[str, str | None]:
    shown, source = fold(page.get("shown") or page.get("text") or ""), fold(page.get("html") or "") + " " + fold(page.get("text") or "")
    state, missing = "verified_visible", []
    for quote in found:
        q = fold(quote)
        if q in shown:
            continue
        if q in source:
            state = "in_html_only" if state != "not_found" else state
        else:
            state, missing = "not_found", [*missing, quote]
    if state == "not_found":
        figures = [f.strip() for q in missing for f in _FIGURE.findall(q) if f.strip() and fold(f.strip()) not in shown]
        note = f"“{missing[0][:120]}” is not on the page" + (f"; not found on it: {', '.join(dict.fromkeys(figures))[:120]}" if figures else "")
        return state, note
    return state, None


async def check(audit_key: str, rows: list[dict[str, Any]]) -> None:
    """Add ``seen`` and ``seen_note`` to the meta of each row that quotes something on a page. Never raises: a page that cannot be read leaves ``not_checked`` with its reason."""
    from gtm.modules.marketing_plan import findings

    if audit_key not in AUDITS:
        return
    wanted: dict[str, list[tuple[dict[str, Any], list[str]]]] = {}
    for row in rows:
        page = findings.page_of(row.get("asset_ref"))
        said = quotes(row) if page else []
        if page and said:
            wanted.setdefault(page[0], []).append((row, said))
    if not wanted:
        return
    urls = [u for u in wanted if own_site(u)][:MAX_PAGES]

    async def read(url: str) -> dict[str, Any]:
        try:
            return await page_text.fetch(url, hosts={urlsplit(url).hostname or ""}, public=True, raw=True)
        except Exception as problem:  # noqa: BLE001 - never stops a finding from being taken in
            return {"error": f"could not be read ({type(problem).__name__})"}

    pages = dict(zip(urls, await asyncio.gather(*(read(u) for u in urls)), strict=True))
    for url, entries in wanted.items():
        page = pages.get(url)
        for row, said in entries:
            if not own_site(url):
                state, note = "not_checked", "not our own site"
            elif page is None or page.get("error") or not (page.get("text") or page.get("html")):
                state, note = "not_checked", f"the page could not be read ({(page or {}).get('error') or 'not checked: too many pages in one answer'})"
            else:
                state, note = _verdict(said, page)
            row["meta"] = {**(row.get("meta") or {}), "seen": state, **({"seen_note": note[:500]} if note else {})}


def own_site(url: str) -> bool:
    """Only beacon.li and its subdomains are read: an audit answer can name any address, and the CRM must not fetch whatever it names."""
    host = (urlsplit(url).hostname or "").lower()
    return host == "beacon.li" or host.endswith(".beacon.li")


def label(meta: dict[str, Any] | None) -> str | None:
    """The plain words for the finding row."""
    seen = (meta or {}).get("seen")
    if seen == "not_checked":
        return f"Not checked ({(meta or {}).get('seen_note') or 'the page could not be read'})"
    return LABELS.get(seen or "")
