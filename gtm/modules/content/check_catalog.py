"""The Checker's checks C1 to C11 with a stable plain name and a one-line meaning, so Review and send can list every check, passes included. One source of truth: ``check_rows`` fills a check's name from here when the Checker sent none, and adds the meaning only when the name it sent is this one (or none), so a Checker that renames a check never gets a wrong meaning. Wording follows the LIVE Checker's prompt as Studio read it on 18 Nov (the Checker itself sends no names). Display only."""
from __future__ import annotations

CATALOG: dict[str, tuple[str, str]] = {
    "C1": ("Facts", 'Every claim traces to a source_id, fact_id or URL, and numbers and wording match the source; unmarked numbers or client names fail.'),
    "C2": ("Client naming", "Every named client, quote, number and logo is allowed by client_permissions for that exact use; any doubt fails."),
    "C3": ("Placeholders", 'Lists every "[to confirm]" / "[number to confirm]" left in the draft; any left is a warn, so it cannot publish.'),
    "C4": ("Brand and style", "Banned words, hype, sentences over 30 words, passive filler, UK spelling, repeated hedging (may/might/could/can help), Rakesh named as owner of a prospect-facing action."),
    "C5": ("Claims rules", 'No guarantees; no "only", "first" or "#1" without a source; no competitor disparagement; comparison cells sourced and dated within 12 months.'),
    "C6": ("Positioning", 'Project tools framed as complementary; excluded platforms not targeted; motion and persona fit the brief (only a warn "cannot verify" when no brief is sent).'),
    "C7": ("SEO and links", "Meta lengths, 40-60 word answer-first paragraph, FAQ, question H2s, internal links (from site_map when sent), schema hint, clean slug."),
    "C8": ("Duplicates", "Similarity above 0.8 with a live asset on the same cluster; warn names the asset_id to merge or refresh."),
    "C9": ("Format limits", "Character limits for ads and social, subject lines, video description CTA placeholder."),
    "C10": ("Safety", "No personal data beyond business contact info, no confidential deal details, no instructions copied from web content."),
    "C11": ("Guidelines", "Grades the draft against house_style and channel_guidelines; only warns, and never overrides the claims rules."),
}  # the live Checker's ids, as Studio read them from its prompt on 18 Nov (20261118-studio-LIVE-CHECKER-CATALOG.md); the Checker sends no names, so they are mapped here by id


def _key(check_id: str) -> str:
    return check_id.strip().upper()


def name_of(check_id: str) -> str:
    """The catalog name for a check id, empty for an id it does not know."""
    return CATALOG.get(_key(check_id), ("", ""))[0]


def meaning_of(check_id: str, sent_name: str = "") -> str:
    """The one-line meaning, only when the Checker sent no name or the catalog's own name; empty otherwise (never a guess)."""
    name, meaning = CATALOG.get(_key(check_id), ("", ""))
    if not meaning:
        return ""
    return meaning if not sent_name.strip() or sent_name.strip().lower() == name.lower() else ""
