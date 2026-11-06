"""How Beacon's messages are written (Rakesh's writing rules), checked on the words an agent wrote. Pure: no database, no network, no AI.

``problems`` returns one ``Problem`` per broken rule. They are flags for the rep, never a reason a message can't go: a rep's own words are never held to them.
The banned list and the caps live in ``Rules`` and are kept in one place a person can edit (Settings → Writing rules); ``DEFAULTS`` is what they start as.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from gtm.modules.outreach.message_check import own_words, sentences_of

# Rule names are what the failures log counts, so they stay put.
EM_DASH, BANNED, NOT_JUST, THREE_LIST, TOO_LONG, STOCK_OPENER = "em_dash", "banned_phrase", "not_just_but", "list_of_three", "too_long", "stock_opener_closer"
RULE_LABELS = {
    EM_DASH: "Em dash", BANNED: "Banned word or phrase", NOT_JUST: "\"Not just X, but Y\"", THREE_LIST: "List of three", TOO_LONG: "Over the word limit", STOCK_OPENER: "Stock opener or closer",
}  # fmt: skip
DEFAULT_PHRASES = (
    "leverage", "synergy", "game-changer", "game changer", "cutting-edge", "best-in-class", "revolutionize", "seamless", "robust", "holistic", "unlock", "supercharge", "streamline", "empower", "ecosystem", "paradigm", "delve", "tapestry", "in today's fast-paced",
)  # fmt: skip
DEFAULT_OPENERS = (
    "hope this email finds you", "hope this finds you", "hope you're doing well", "hope you are doing well", "i hope you're well", "i wanted to reach out", "i'm reaching out", "i am reaching out", "just checking in", "just following up", "circle back", "touch base", "let me know if you have any questions", "looking forward to hearing from you",
)  # fmt: skip
# The caps in words, by kind of message.
DEFAULT_CAPS: dict[str, int] = {"linkedin_connect": 40, "linkedin_message": 60, "email": 100}
KINDS = tuple(DEFAULT_CAPS)
# Partnerships writes peer to peer, one partner to another: its own caps (starting as Sales') and a tone line the agent is given.
DEFAULT_PARTNER_TONE = "Write as one partner to another, peer to peer: warm and direct, about how the two companies could work together. No sales pitch, no flattery."
MAX_TONE_CHARS = 400
PARTNER = "partner"
MAX_PHRASES, MAX_PHRASE_CHARS, MIN_CAP, MAX_CAP = 200, 80, 10, 500

_NOT_JUST = re.compile(r"\bnot (?:just|only|merely|simply)\b[^.!?\n]{0,80}?,?\s*\bbut (?:also )?\b", re.I)
_AND_LIST = re.compile(r"\b[\w'’-]+(?: [\w'’-]+){0,2}, [\w'’-]+(?: [\w'’-]+){0,2},? (?:and|or) [\w'’-]+")
_GREETING_LINE = re.compile(r"^(?:hi|hello|hey|dear)\b[^\n]{0,40}$", re.I)


@dataclass(frozen=True)
class Rules:
    phrases: tuple[str, ...] = DEFAULT_PHRASES
    openers: tuple[str, ...] = DEFAULT_OPENERS
    caps: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_CAPS))
    partner_caps: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_CAPS))
    partner_tone: str = DEFAULT_PARTNER_TONE
    retry: bool = False


@dataclass(frozen=True)
class Problem:
    rule: str
    detail: str

    @property
    def flag(self) -> str:
        return f"Writing rule: {self.detail}"


def _clean(values: object, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(values, list):
        return fallback
    seen = dict.fromkeys(item.strip().lower() for item in values if isinstance(item, str) and item.strip())
    return tuple(word[:MAX_PHRASE_CHARS] for word in list(seen)[:MAX_PHRASES])


def rules_from(stored: object) -> Rules:
    """What's stored, with anything missing or odd falling back to the defaults, so a half-saved list never turns the check off by accident."""
    data = stored if isinstance(stored, dict) else {}
    tone = data.get("partner_tone")
    return Rules(
        phrases=_clean(data.get("phrases"), DEFAULT_PHRASES), openers=_clean(data.get("openers"), DEFAULT_OPENERS), caps=_caps(data.get("caps")), partner_caps=_caps(data.get("partner_caps")), retry=data.get("retry") is True,
        partner_tone=tone.strip()[:MAX_TONE_CHARS] if isinstance(tone, str) and tone.strip() else DEFAULT_PARTNER_TONE,
    )  # fmt: skip


def _caps(given: object) -> dict[str, int]:
    caps = {kind: DEFAULT_CAPS[kind] for kind in KINDS}
    for kind, value in (given.items() if isinstance(given, dict) else ()):
        if kind in caps and isinstance(value, int) and not isinstance(value, bool) and MIN_CAP <= value <= MAX_CAP:
            caps[kind] = value
    return caps


def caps_for(rules: Rules, of: str | None) -> dict[str, int]:
    """Partnerships' own caps, else the shared ones."""
    return rules.partner_caps if of == PARTNER else rules.caps


def _words_of(text: str) -> int:
    return len(text.split())


def _body(own: str) -> str:
    first, _, rest = own.partition("\n")
    return rest if _GREETING_LINE.match(first.strip()) else own


def problems(text: str | None, kind: str, rules: Rules, of: str | None = None) -> list[Problem]:
    """``kind`` is a message type with a word cap (email, linkedin_message, linkedin_connect) or any other, such as a deal-cycle email, which has none."""
    own = own_words(text)
    if not own:
        return []
    found: list[Problem] = []
    plain = own.replace("’", "'").lower()
    if "—" in own or "–" in own or " -- " in own:
        found.append(Problem(EM_DASH, "It has a dash used as punctuation. Use a full stop or a comma."))
    banned = [phrase for phrase in rules.phrases if re.search(rf"(?<![\w-]){re.escape(phrase)}", plain)]
    if banned:
        found.append(Problem(BANNED, f"Buzzword: \"{banned[0]}\". Say the plain thing."))
    openers = [phrase for phrase in rules.openers if phrase in plain]
    if openers:
        found.append(Problem(STOCK_OPENER, f"Stock line: \"{openers[0].capitalize()}\". Start and finish with something specific."))
    if _NOT_JUST.search(own):
        found.append(Problem(NOT_JUST, "It says \"not just X, but Y\". Just say Y."))
    if any(_AND_LIST.search(sentence) for sentence in sentences_of(_body(own).replace("\n", " "))):
        found.append(Problem(THREE_LIST, "It lists three things. Pick the one that matters."))
    cap = caps_for(rules, of).get(kind)
    words = _words_of(_body(own) if kind != "linkedin_connect" else own)
    if cap is not None and words > cap:
        found.append(Problem(TOO_LONG, f"It's {words} words and this kind of message should be under {cap}."))
    return found


def avoid_list(found: list[Problem]) -> list[str]:
    """What to tell the agent, in plain words, when it's asked to try once more."""
    return [item.detail for item in found]
