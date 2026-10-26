"""
Playwright-based web scraper for company and contact research.

Used in pre-meeting intelligence to fetch:
  - Company homepage (value prop, product description)
  - /about page if it exists
  - LinkedIn profile page for a contact

Returns clean text that gets fed to GPT-4o for brief generation.
Falls back gracefully if page load fails or times out.

The URL comes from a prospect's user-editable LinkedIn field, and this drives
a real browser that runs the page's JavaScript — so it may only open a
LinkedIn profile at a public address, and every request the page makes
(redirects, XHR, sub-resources) to a non-public host is aborted.
"""
import logging
from typing import Optional
from urllib.parse import urlsplit

from app.core.url_safety import UnsafeURLError, ensure_public_http_url_async

logger = logging.getLogger(__name__)

# Sub-resources that add nothing to the text we extract.
_BLOCKED_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".woff", ".woff2", ".ttf")


def normalise_linkedin_url(raw: str) -> str:
    """Return an https LinkedIn URL, or raise UnsafeURLError.

    Imports store scheme-less values ("linkedin.com/in/jane"), which
    page.goto() can't open; anything that isn't a linkedin.com host is not a
    profile we should be browsing.
    """
    value = (raw or "").strip()
    if not value:
        raise UnsafeURLError("No LinkedIn URL")
    if "://" not in value:
        value = "https://" + value.lstrip("/")
    parts = urlsplit(value)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in {"http", "https"}:
        raise UnsafeURLError("LinkedIn URL must be http(s)")
    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        raise UnsafeURLError("Not a linkedin.com URL")
    return value


async def _guard_route(route) -> None:
    """Abort sub-resources we don't need and anything aimed at a non-public host."""
    url = route.request.url
    if url.lower().split("?", 1)[0].endswith(_BLOCKED_SUFFIXES):
        await route.abort()
        return
    try:
        await ensure_public_http_url_async(url)
    except UnsafeURLError:
        logger.warning("LinkedIn scrape: blocked request to a non-public address")
        await route.abort()
        return
    await route.continue_()

# Selectors to extract meaningful text from — ordered by priority
_CONTENT_SELECTORS = [
    "main",
    "article",
    '[class*="hero"]',
    '[class*="about"]',
    '[class*="mission"]',
    "section",
    "body",
]


async def scrape_linkedin_profile(linkedin_url: str) -> dict:
    """
    Scrape a LinkedIn public profile page for headline, summary, and recent experience.
    LinkedIn blocks headless browsers aggressively — this uses realistic browser fingerprints
    and falls back gracefully if blocked.

    Returns dict with keys: headline, summary, experience, error.
    """
    result: dict = {"url": linkedin_url, "headline": "", "summary": "", "experience": "", "error": None}

    try:
        target = normalise_linkedin_url(linkedin_url)
        await ensure_public_http_url_async(target)
    except UnsafeURLError as exc:
        logger.warning("LinkedIn scrape refused for %r: %s", linkedin_url, exc)
        # Fixed text: this dict is returned to the browser.
        result["error"] = "Not a public LinkedIn profile URL."
        return result

    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 800},
                java_script_enabled=True,
                locale="en-US",
            )
            page = await context.new_page()
            # Every request — navigation, redirect hops, XHR, sub-resources.
            await page.route("**/*", _guard_route)

            try:
                await page.goto(target, wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_timeout(2000)

                # Headline (job title / tagline shown under name)
                for sel in [".text-body-medium", ".pv-top-card--list .text-body-medium", "h2"]:
                    try:
                        el = page.locator(sel).first
                        text = await el.inner_text(timeout=2000)
                        if text and len(text.strip()) > 5:
                            result["headline"] = text.strip()[:300]
                            break
                    except Exception:
                        continue

                # About / summary section
                for sel in ['[data-section="summary"]', ".pv-about-section", ".summary"]:
                    try:
                        el = page.locator(sel).first
                        text = await el.inner_text(timeout=2000)
                        if text and len(text.strip()) > 20:
                            result["summary"] = text.strip()[:800]
                            break
                    except Exception:
                        continue

                # Experience section — most recent 2 entries
                for sel in ['[data-section="experience"]', ".experience-section", "#experience"]:
                    try:
                        el = page.locator(sel).first
                        text = await el.inner_text(timeout=2000)
                        if text and len(text.strip()) > 20:
                            result["experience"] = text.strip()[:600]
                            break
                    except Exception:
                        continue

            except Exception as e:
                logger.info("LinkedIn page load failed for %s: %s", target, e)
                result["error"] = "LinkedIn page could not be loaded."

            await browser.close()

    except Exception as e:
        logger.warning(f"LinkedIn scrape failed for {linkedin_url}: {e}")
        result["error"] = "LinkedIn page could not be loaded."

    return result
