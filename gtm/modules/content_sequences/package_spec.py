"""What the package call tells Studio's Publisher about the shape of the package and its tracked links (top level of the call, read by Studio as payload_spec and utm_rules).

Both are descriptions of what to return, not data: no address is called, nothing is posted or sent. The utm values are the ones the CRM's own tracked link uses for the kind
(marketing_assets.links.DEFAULTS), so the Publisher's links and the link the CRM writes after posting agree.
"""
from __future__ import annotations

from typing import Any

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets import links
from gtm.modules.marketing_plan import program_match

BODY_HTML_HINT = "The APPROVED page body as HTML, from asset.draft exactly as approved by a person (headings, paragraphs, lists, tables, links kept; nothing added, shortened or rewritten). Returned as package.payload.body."
UTM_CONTENT_HINT = "utm_rules.content_pattern filled with the piece slug (the CRM's own tracked link uses the piece slug as utm_content)"
_PAGE_FIELDS = {
    "title": "", "slug": "", "body_html": BODY_HTML_HINT, "meta_title": "", "meta_description": "", "h1": "", "answer_first": "", "faq": [{"question": "", "answer": ""}], "json_ld": {"@type": ""},
    "internal_links": [{"title": "", "url": ""}], "tracked_links": [{"url": "", "utm_source": "", "utm_medium": "", "utm_campaign": "", "utm_content": UTM_CONTENT_HINT}],
}  # fmt: skip
PAGE_PAYLOAD_SPEC = {"page": _PAGE_FIELDS}
ARTICLE_PAYLOAD_SPEC = {"article": _PAGE_FIELDS}
SPECS = {"page": PAGE_PAYLOAD_SPEC, "comparison_page": PAGE_PAYLOAD_SPEC, "listing": PAGE_PAYLOAD_SPEC, "article": ARTICLE_PAYLOAD_SPEC, "case_study": ARTICLE_PAYLOAD_SPEC}


def payload_spec(kind: str) -> dict[str, Any] | None:
    """The package shape for this piece kind; None for a kind with no spec here (video has its own, in agent.py)."""
    return SPECS.get(kind)


def utm_rules(piece: Piece, month: str) -> dict[str, Any]:
    """Source and medium for this piece's channel (the kind's tracked-link defaults) and the campaign pattern. ``month`` is yyyymm."""
    from gtm.modules.content.posting import ASSET_KIND  # lazy: posting imports the content package

    kind = {**ASSET_KIND, "listing": "page"}.get(piece.kind, "other")  # a listing (review-site page) is tracked like a website page
    source, medium = links.DEFAULTS.get(kind, ("other", "other"))
    channel = links.slug(program_match.channel_key(piece.channel, loose=True)) or "web"  # 'Pillar pages (5)' is the channel 'Pillar pages': the count in a plan channel's name is not part of its key
    return {"source_by_channel": {channel: source}, "medium_by_channel": {channel: medium}, "campaign_pattern": f"{links.slug(piece.program) or 'marketing'}-{channel}-{month}-{{slug}}", "content_pattern": "{slug}"}
