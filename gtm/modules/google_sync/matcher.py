"""One matcher for pages: Search Console gives full URLs, GA4 gives paths, an asset has a URL. All three meet on host + path, lower case, no www, no query, no slash."""

from __future__ import annotations

from gtm.modules.marketing_assets.metrics_parse import normalise_url

NOT_A_PAGE = frozenset({"(not set)", "(other)", ""})


def page_key(raw: str | None, host: str) -> str | None:
    """The key a page is matched on, or None for GA4's "(not set)" or anything that is not a page on this site's host."""
    text = (raw or "").strip()
    if text.lower() in NOT_A_PAGE:
        return None
    if text.startswith("/"):
        text = host + text
    key = normalise_url(text)
    if key is None:
        return None
    want = host.lower().removeprefix("www.")
    return key if key == want or key.startswith(want + "/") else None
