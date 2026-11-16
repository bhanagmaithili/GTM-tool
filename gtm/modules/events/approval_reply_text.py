"""Cleaning an emailed reply to an approval request down to what the person newly wrote (pure functions, no database, no mailbox).

Quoted history, signatures, ``On ... wrote:`` blocks, attachments and links to files never reach the CRM; the raw email is never stored.
"""
from __future__ import annotations

import html
import re

MAX_CHARS = 4000
TOKEN = re.compile(r"\[Approval #([0-9a-f]{8})\]")
_DECISION_WORDS = re.compile(r"^\W*(approve[sd]?|approval|yes|no|nope|reject(?:ed)?|ok|okay)\b", re.IGNORECASE)
_WROTE_START = re.compile(r"^\s*On\s.+", re.IGNORECASE)
_CUT_LINES = (
    re.compile(r"^\s*-{2,}\s*(Original Message|Forwarded message)\s*-{2,}\s*$", re.IGNORECASE),
    re.compile(r"^\s*_{5,}\s*$"),
    re.compile(r"^--\s*$"),  # the signature delimiter
    re.compile(r"^\s*Sent from my (iPhone|iPad|Android|phone|mobile)\b", re.IGNORECASE),
    re.compile(r"^\s*Get Outlook for\b", re.IGNORECASE),
)
_FILE_LINK = re.compile(
    r"https?://\S*(?:drive\.google\.|docs\.google\.|dropbox\.com|onedrive\.|sharepoint\.com|1drv\.ms|box\.com|wetransfer\.com|mail\.google\.com/mail/u/\d+/\?[^\s]*attid)\S*|https?://\S+\.(?:pdf|docx?|xlsx?|pptx?|csv|zip|png|jpe?g|gif|heic|txt)\b\S*", re.IGNORECASE
)
DECISION_HINT = "This reply is not a decision. Approve or reject in the CRM."


def _wrote_block(lines: list[str], at: int) -> bool:
    """``On Mon, 16 Nov 2026 at 10:00, Ada <ada@x.com> wrote:``, which a mail app may wrap over up to three lines."""
    if not _WROTE_START.match(lines[at]):
        return False
    joined = " ".join(line.strip() for line in lines[at : at + 3])
    return bool(re.search(r"\bwrote:", joined))


def looks_like_decision(text: str) -> bool:
    """A reply that starts like an answer (approve, yes, no, reject, ok). It is still only a note."""
    return bool(_DECISION_WORDS.match(text or ""))


def token_in(*texts: str | None) -> str | None:
    """The first exact ``[Approval #xxxxxxxx]`` in the texts, in the order given. Nothing looser counts."""
    for text in texts:
        found = TOKEN.search(text or "")
        if found:
            return found.group(1)
    return None


def clean_reply(text: str | None) -> str:
    """Only the new text, as plain text, at most 4,000 characters. Empty when nothing new is left."""
    raw = html.unescape(re.sub(r"<[^>]+>", " ", text or "")) if re.search(r"</?(?:div|p|br|span|a|html|body)\b", text or "", re.IGNORECASE) else (text or "")
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    kept: list[str] = []
    for at, line in enumerate(lines):
        if any(pattern.match(line) for pattern in _CUT_LINES) or _wrote_block(lines, at):
            break
        if line.lstrip().startswith(">"):
            continue
        # An Outlook header block: "From:" straight after, or before, "Sent:" / "Date:".
        if re.match(r"^\s*From:\s", line) and any(re.match(r"^\s*(Sent|Date):\s", nxt) for nxt in lines[at + 1 : at + 3]):
            break
        kept.append(line)
    body = _FILE_LINK.sub("[file link removed]", "\n".join(kept))
    body = TOKEN.sub("", body)
    body = re.sub(r"[ \t]+\n", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body if len(body) <= MAX_CHARS else body[: MAX_CHARS - 1].rstrip() + "…"
