"""The Framer channels (one slot each): which collection a kind of page goes to, which fields the CRM fills in, and how. Pure data and field builders; no database, no Framer.

A channel is one slot (its own switch and settings), one kind of piece, the plan channel names it accepts, and one Framer CMS collection. A field the collection does not have is never
written, and a collection's own other fields (an existing article's category, image, link) are never touched: the helper writes only the names built here.
Adding a channel is one entry in CHANNELS (and its slot row in a migration); the adapter factory in tool_publish_framer.py does the rest.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from gtm.modules.content import page_html

MAX_FAQ = 5


@dataclass(frozen=True)
class Built:
    """What a builder made: the fields by exact Framer name, how the FAQ went ("filled", "empty", "no field"), and a plain note for the card (empty when none)."""

    fields: dict[str, Any]
    faq: str
    note: str = ""


Builder = Callable[[str, str, str, str, str, date, list[str], dict[str, Any]], Built]  # title, slug, body, meta title, meta description, today, available, extra


@dataclass(frozen=True)
class Channel:
    slot: str
    label: str
    kind: str
    channels: tuple[str, ...]  # plan channel names the slot accepts (matched loosely: "Pillar pages (5)" is "Pillar pages")
    collection: str  # the default Framer collection name (the slot's own setting wins)
    live_example: str
    required: tuple[str, ...]  # the collection must have these exact field names
    optional: tuple[str, ...]
    build: Builder
    details: tuple[tuple[str, str], ...] = field(default=())  # (detail name, plain words) the author fills in on the piece before it goes out (required)
    needs_account: bool = False  # the piece must be about an account (its account link); the account's name goes in the "Account" field


def _web_page(title: str, slug: str, body: str, meta_title: str, meta_description: str, today: date, available: list[str], extra: dict[str, Any]) -> Built:
    """A pillar or comparison page: Title, Slug, Body, Meta title, Meta description, Author, Published date, FAQ (split from the body), and a comparison page's Competitor."""
    text, faq = page_html.split_faq(body) if "FAQ" in available else (body, "")
    fields: dict[str, Any] = {
        "Title": title, "Slug": slug, "Body": page_html.render(text), "Meta title": meta_title, "Meta description": meta_description,
        "Author": extra.get("author", ""), "Published date": today.isoformat(),
    }  # fmt: skip
    if extra.get("competitor"):
        fields["Competitor"] = extra["competitor"]
    if extra.get("account") and "Account" in available:
        fields["Account"] = extra["account"]
    if "FAQ" not in available:
        return Built(fields, "no field")
    if not faq:
        return Built(fields, "empty", "The text has no ## FAQ section, so the FAQ field was left empty.")
    fields["FAQ"] = page_html.render(faq)
    return Built(fields, "filled")


def _article(title: str, slug: str, body: str, meta_title: str, meta_description: str, today: date, available: list[str], extra: dict[str, Any]) -> Built:
    """A blog article in the existing Articles collection: only Title, Slug, Date, Content, Meta Title, Meta Description and up to five FAQ Question/Answer pairs (split from a ## FAQ section)."""
    wants_faq = "FAQ Question 1" in available
    text, faq = page_html.split_faq(body) if wants_faq else (body, "")
    fields: dict[str, Any] = {
        "Title": title, "Slug": slug, "Date": today.isoformat(), "Content": page_html.render(text), "Meta Title": meta_title, "Meta Description": meta_description,
    }  # fmt: skip
    if not wants_faq:
        return Built(fields, "no field")
    pairs = page_html.faq_pairs(faq)
    if not pairs:
        return Built(fields, "empty", "The text has no ## FAQ section with questions and answers, so the FAQ fields were left empty.")
    for number, (question, answer) in enumerate(pairs[:MAX_FAQ], start=1):
        if f"FAQ Question {number}" in available and f"FAQ Answer {number}" in available:
            fields[f"FAQ Question {number}"], fields[f"FAQ Answer {number}"] = question, answer
    return Built(fields, "filled", f"Only the first {MAX_FAQ} FAQ questions went to Framer." if len(pairs) > MAX_FAQ else "")


_PAGE_REQUIRED = ("Title", "Slug", "Body", "Meta title", "Meta description", "CRM ID", "Author", "Published date")

PILLAR = Channel(
    slot="marketing.framer_publish", label="Framer (website)", kind="page", channels=("Pillar pages",), collection="Pillar pages", live_example="https://www.beacon.li/pillar/",
    required=_PAGE_REQUIRED, optional=("FAQ",), build=_web_page,
)  # fmt: skip
COMPARISON = Channel(
    slot="marketing.framer_comparison", label="Framer (Comparison pages)", kind="comparison_page", channels=("Comparison pages",), collection="Comparison pages",
    live_example="https://www.beacon.li/compare/", required=(*_PAGE_REQUIRED, "Competitor"), optional=("FAQ",), build=_web_page, details=(("competitor", "the competitor's name"),),
)  # fmt: skip
ARTICLES = Channel(
    slot="marketing.framer_articles", label="Framer (Blog articles)", kind="article", channels=("Blog articles",), collection="Articles", live_example="https://www.beacon.li/blog/",
    required=("Title", "Slug", "Date", "Content", "Meta Title", "Meta Description", "CRM ID"),
    optional=tuple(f"FAQ {part} {n}" for n in range(1, MAX_FAQ + 1) for part in ("Question", "Answer")), build=_article,
)  # fmt: skip

ACCOUNT_PAGES = Channel(
    slot="marketing.framer_account_pages", label="Framer (Account pages)", kind="account_page", channels=("Account pages",), collection="Account pages", live_example="https://www.beacon.li/accounts/",
    required=(*_PAGE_REQUIRED, "Account"), optional=("FAQ",), build=_web_page, needs_account=True,
)  # fmt: skip

CHANNELS: tuple[Channel, ...] = (PILLAR, COMPARISON, ARTICLES, ACCOUNT_PAGES)
FRAMER_SLOTS: tuple[str, ...] = tuple(c.slot for c in CHANNELS)  # the Standard and the one-path rule read this, never a single key
BY_SLOT: dict[str, Channel] = {c.slot: c for c in CHANNELS}
