"""The Checker's checks C1 to C11 with a stable plain name and a one-line meaning, so Review and send can list every check, passes included. One source of truth: ``check_rows`` fills a check's name from here when the Checker sent none, and adds the meaning only when the name it sent is this one (or none), so a Checker that renames a check never gets a wrong meaning. Wording follows the Checker agent's prompt (Studio backup from before 17 Nov); C11 follows the writing guidelines piece. Display only."""
from __future__ import annotations

CATALOG: dict[str, tuple[str, str]] = {
    "C1": ("Facts", "Every claim traces to a source or approved fact, and numbers match the source exactly."),
    "C2": ("Client naming", "Every named client, quote, number and logo is allowed for that exact use."),
    "C3": ("Placeholders", "No [to confirm] placeholder is left in the draft."),
    "C4": ("Brand and style", "No banned words, hype, long sentences, passive filler or hedging."),
    "C5": ("Claims rules", "No guarantees, and no 'only', 'first' or '#1' without a source; comparisons sourced and dated."),
    "C6": ("Positioning", "Tools are framed as complementary, and the motion and persona match the brief."),
    "C7": ("SEO and AEO", "Meta lengths, an answer-first paragraph, a FAQ, question headings and at least two internal links."),
    "C8": ("Duplicates", "The draft is not too close to a page that is already live on the same topic."),
    "C9": ("Format limits", "Character limits for the format (ads, social posts, subject lines) are respected."),
    "C10": ("Safety", "No personal data beyond business contacts, no confidential deal details."),
    "C11": ("Guidelines", "The draft follows the house style and the channel's writing guidelines."),
}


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
