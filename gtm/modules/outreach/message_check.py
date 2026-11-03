"""The one check on everything that goes out, for how it reads. Pure: no database, no network, no AI, so it can run wherever words are written, shown or sent.

It aims for the shape of the deal cycle's intro email (deal.intro_email): greeting, blank line, short paragraphs, sign-off. It finds three things.
``text`` is the message with what's safe to fix by itself: a draft takes this, and a rep's own typing only has it offered.
``stops`` is what keeps the message from going: a long single block, a leftover placeholder.
``flags`` is what a person should look at, and it never stops anything: raw markup and how it sounds.

Everything meant to be edited is in the lists just below. No AI reads the tone yet, because that costs money on every draft: when one does, pass it as ``read_tone``.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from gtm.integrations.gmail import plain_links

Kind = Literal["email", "linkedin_message", "linkedin_connect"]

# A message this long with no line break can't be read, and a paragraph this long gets split.
BLOCK_CHARS = 280
PARAGRAPH_CHARS = 240
# Split paragraphs aim for this, and a one-paragraph wall of this length stops even inside a longer message.
PARAGRAPH_TARGET = 200
WALL_CHARS = 600
# A one-line LinkedIn message is fine, so it has to be longer than an email before it's a block.
LINKEDIN_BLOCK_CHARS = 400
CONNECT_NOTE_LIMIT = 200
TOO_LONG_WORDS: dict[str, int] = {"email": 220, "linkedin_message": 90}

STOCK_PHRASES = (
    "hope this email finds you", "hope this finds you", "hope you're doing well", "hope you are doing well", "i'm reaching out", "i am reaching out", "i wanted to reach out", "just checking in", "just following up", "circle back", "touch base", "pick your brain",
    "low-hanging fruit", "best-in-class", "game-changer", "game changer", "cutting-edge", "revolutionize", "synergy", "synergies", "at your earliest convenience",
)  # fmt: skip
# Words that may stay in capitals. Anything else of five letters or more reads as shouting.
ALLOWED_CAPITALS = frozenset({"HIPAA", "MEDDPICC", "SAAS", "ERP", "API", "TSIA", "CPAAS", "HNWI", "TEST"})
NOT_A_NAME = frozenset({"test", "there", "unknown", "none", "null", "first", "prospect", "contact", "team", "admin", "info", "sales", "support", "hello", "customer", "user"})

_GREETING_WORDS = r"(?:hi|hello|hey|dear|greetings|good morning|good afternoon|good evening)"
_GREETING = re.compile(rf"^{_GREETING_WORDS}\b", re.I)
_GREETING_ALONE = re.compile(rf"^{_GREETING_WORDS}(?: [^\s,!.:]+){{0,3}}[,!:]?$", re.I)
_GREETING_INLINE = re.compile(rf"^({_GREETING_WORDS}(?: [^\s,!.:]+){{0,3}})[,!:]\s+(\S.*)$", re.I | re.S)
_SIGN_OFF_WORDS = r"(?:best|best regards|best wishes|all the best|regards|kind regards|warm regards|warmly|thanks|thank you|many thanks|thanks so much|cheers|sincerely|yours|talk soon|speak soon|take care)"
_SIGN_OFF = re.compile(rf"^[-–— ]*(?i:{_SIGN_OFF_WORDS})[ ,.!]*(?:[A-Z][^\W\d_'’-]*(?: [A-Z][^\W\d_'’-]*)?)?\.?$")
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]\s|\*\*|\d+[.)]\s|[a-z][.)]\s)")
_QUOTED = re.compile(r"^(?:>|On .{5,200} wrote:\s*$|-{3,}\s*Original Message)", re.M)
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"”’)]*\s+(?=[\"“(\[]?[A-Z0-9])")
_NOT_AN_END = re.compile(r"(?:\b(?:e\.g|i\.e|vs|etc|mr|mrs|ms|dr|inc|ltd|co|no|st|jr|sr|a\.m|p\.m|u\.s)\.|\b[A-Z]\.|\b\d+\.)$", re.I)
_PLACEHOLDERS = re.compile(
    r"\{\{[^{}]*\}\}|\{[A-Za-z_][\w ]{0,30}\}|<<[^<>]{1,40}>>|(?-i:%[A-Z_]{3,}%|\bXXX+\b)|\bTBD\b|\blorem ipsum\b"
    r"|\[\s*(?:your|first|last|full|company|name|insert|title|date|time|day|link|calendar|account|role|x+)\b[^\]\n]{0,30}\](?!\()"
    r"|<\s*(?:your|first|last|company|insert|name)\b[^<>\n]{0,30}>",
    re.I,
)  # fmt: skip
_HTML = re.compile(r"</?(?:p|br|div|span|a|b|i|u|strong|em|ul|ol|li|table|tr|td|html|body|h[1-6])\b[^<>]*>", re.I)
_QUESTION = re.compile(r"^\s*(\d)[).]\s+(.+)$")
_FIRST_OPTION = re.compile(r"(?<![\w*])a\)(?=\s)")
_OPTION = re.compile(r"(?<![\w*])([a-h])\)(?=\s)")
# What the sender turns into formatting, on an email. LinkedIn can't carry it, so there it's taken out.
_FORMATTING = re.compile(r"\*\*[^*\n]+\*\*|\[[^\]\n]+\]\(https?://")
# What nothing turns into anything, so it'd show as typed.
_STRAY_MARKUP = re.compile(r"^#{1,6} |`[^`\n]+`", re.M)
_OPENS_ON_ROLE = re.compile(r"^(?:as|for) (?:a|an|the)\s+(?:[\w&/'’-]+\s+){0,5}?(?:head|vp|svp|evp|vice president|director|manager|chief|ceo|cto|coo|cfo|cro|president|leader|lead|officer)\b|(?:^|\b(?:since|as|because|given that)\s+)you (?:lead|run|head|manage|oversee)\b", re.I)
_SHOUTED = re.compile(r"\b[A-Z]{5,}\b")


@dataclass(frozen=True)
class Checked:
    text: str
    fixes: tuple[str, ...] = ()
    stops: tuple[str, ...] = ()
    # What would still stop it once ``text`` is taken, as a draft does.
    stops_after_fix: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()


def real_first_name(value: str | None) -> str | None:
    """Someone's first name, if it's really a name: a mailbox word or a test record doesn't get "Hi Sales,"."""
    word = (value or "").strip().split(" ")[0].rstrip(",.")
    if len(word) < 2 or word.lower() in NOT_A_NAME or not re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", word):
        return None
    return word.capitalize() if word.isupper() or word.islower() else word


def _tidy(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _split_quoted(text: str) -> tuple[str, str]:
    """What they wrote back to stays as it is, and only the rep's own words are checked."""
    found = _QUOTED.search(text)
    return (text[: found.start()], text[found.start() :].rstrip()) if found else (text, "")


def sentences_of(line: str) -> list[str]:
    parts: list[str] = []
    start = 0
    for found in _SENTENCE_END.finditer(line):
        piece = line[start : found.start()]
        if not _NOT_AN_END.search(piece.rstrip("\"”’)")):
            parts.append(line[start : found.end()].strip())
            start = found.end()
    parts.append(line[start:].strip())
    return [part for part in parts if part]


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _greeting_apart(text: str, first_name: str | None) -> tuple[str, bool]:
    """Puts a greeting on its own line. Short notes are left alone: nobody needs "Hi Ana," split from "thanks!"."""
    head, _, rest = text.partition("\n")
    if (found := _GREETING_INLINE.match(head)) and len(found.group(2)) >= 40:
        return f"{found.group(1)},\n\n{_capital(found.group(2))}" + (f"\n{rest}" if rest else ""), True
    if first_name and (found := re.match(rf"^{re.escape(first_name)},\s+(\S.*)$", head, re.I | re.S)) and len(found.group(1)) >= 40:
        return f"Hi {first_name},\n\n{_capital(found.group(1))}" + (f"\n{rest}" if rest else ""), True
    if _GREETING_ALONE.match(head) and rest and not rest.startswith("\n"):
        return f"{head}\n\n{rest}", True
    return text, False


def _greeting_added(text: str, first_name: str | None) -> tuple[str, bool]:
    head = text.split("\n", 1)[0]
    # "Thanks Dana, this helps" is already talking to them.
    addressed = first_name and re.search(rf"\b{re.escape(first_name)}\b", head[:40], re.I)
    if not first_name or addressed or _GREETING.match(head):
        return text, False
    return f"Hi {first_name},\n\n{text}", True


def _paragraphs_of(line: str) -> list[str]:
    groups: list[list[str]] = [[]]
    for sentence in sentences_of(line):
        if groups[-1] and len(" ".join(groups[-1])) + len(sentence) >= PARAGRAPH_TARGET:
            groups.append([])
        groups[-1].append(sentence)
    return [" ".join(group) for group in groups]


def _split_long(text: str) -> tuple[str, bool]:
    out: list[str] = []
    changed = False
    for paragraph in text.split("\n\n"):
        if "\n" not in paragraph and len(paragraph) >= PARAGRAPH_CHARS and not _LIST_ITEM.match(paragraph) and len(sentences_of(paragraph)) > 1:
            out.extend(_paragraphs_of(paragraph))
            changed = True
        else:
            out.append(paragraph)
    return "\n\n".join(out), changed


def _is_sign_off(paragraph: str, sender_first: str | None) -> bool:
    lines = [line.strip() for line in paragraph.split("\n") if line.strip()]
    return bool(lines) and (any(_SIGN_OFF.match(line) for line in lines) or (sender_first is not None and lines[-1].lower().lstrip("-–— ") == sender_first.lower()))


def _closing_question_apart(text: str, sender_first: str | None) -> tuple[str, bool]:
    paragraphs = text.split("\n\n")
    index = len(paragraphs) - 1 - (1 if _is_sign_off(paragraphs[-1], sender_first) else 0)
    if index < 0 or len(text) < 160 or "\n" in paragraphs[index]:
        return text, False
    parts = sentences_of(paragraphs[index])
    if len(parts) < 2 or not parts[-1].rstrip("\"”’)").endswith("?"):
        return text, False
    paragraphs[index : index + 1] = [" ".join(parts[:-1]), parts[-1]]
    return "\n\n".join(paragraphs), True


def _has_sign_off(text: str, sender_first: str | None) -> bool:
    return any(_is_sign_off(paragraph, sender_first) for paragraph in text.split("\n\n")[-2:])


_SIGN_OFF_ALONE = re.compile(rf"^[-–— ]*(?i:{_SIGN_OFF_WORDS})[ ,.!]*$")
_SIGN_OFF_NAMED = re.compile(rf"^([-–— ]*(?i:{_SIGN_OFF_WORDS})[ ,.!]*)([A-Z][^\W\d_'’-]*(?: [A-Z][^\W\d_'’-]*){{0,2}})\.?$")
_NAME_LINE = re.compile(r"^[-–— ]*([A-Z][^\W\d_]*(?:['’-][^\W\d_]+)*)(?: [A-Z][^\W\d_'’-]*){0,2}\.?$")
# "Best Regards" is a sign-off, not someone called Regards.
_SIGN_OFF_VOCAB = frozenset(re.findall(r"[a-z]+", _SIGN_OFF_WORDS)) - {"r"}


def _a_name(word: str | None) -> str | None:
    return word if word and word.lower() not in _SIGN_OFF_VOCAB and real_first_name(word) else None


def _signed_as_someone_else(text: str, sender_first: str, signed: bool, to_first: str | None = None) -> tuple[str, str | None]:
    """The sign-off names someone other than who sends it, as when the AE's mailbox sends a reply signed by the SDR.

    Only the closing block is read: "Best,\\nJacob", "Best, Jacob" or a last line that's just a name. Names in the body stay.
    "Thanks Dana" to Dana is thanking them, not signed by them, and a one-line message is never read as a sign-off.
    The sender's name goes in, or none when their inbox signature signs it anyway."""
    paragraphs = text.split("\n\n")
    lines = paragraphs[-1].split("\n")
    last = lines[-1].strip()
    if len(lines) >= 2 and _SIGN_OFF_ALONE.match(lines[-2].strip()) and (found := _NAME_LINE.match(last)) and (name := _a_name(found.group(1))):
        lines = lines[:-1] if signed else [*lines[:-1], sender_first]
    elif len(paragraphs) > 1 and (found := _SIGN_OFF_NAMED.match(last)) and (name := _a_name(found.group(2).split(" ")[0])):
        lines[-1] = found.group(1).rstrip() if signed else f"{found.group(1)}{sender_first}"
    elif len(lines) == 1 and len(paragraphs) > 1 and (found := _NAME_LINE.match(last)) and (name := _a_name(found.group(1))):
        lines = [] if signed else [sender_first]
    else:
        return text, None
    if name.lower() in (sender_first.lower(), (to_first or "").lower()):
        return text, None
    paragraphs[-1] = "\n".join(lines)
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph.strip()), name


def _stops(own: str, kind: Kind) -> list[str]:
    found: list[str] = []
    placeholders = list(dict.fromkeys(item.group(0) for item in _PLACEHOLDERS.finditer(own)))
    if placeholders:
        found.append(f"It still has a placeholder in it: {', '.join(placeholders[:3])}. Fill that in first.")
    if kind == "linkedin_connect":
        if len(own) >= CONNECT_NOTE_LIMIT:
            found.append(f"A connection note has to be under {CONNECT_NOTE_LIMIT} characters.")
        return found
    limit = LINKEDIN_BLOCK_CHARS if kind == "linkedin_message" else BLOCK_CHARS
    if ("\n" not in own and len(own) >= limit) or any(len(line) >= WALL_CHARS for line in own.split("\n")):
        found.append("It's one long block with no line breaks, so it can't be read. Break it into short paragraphs first.")
    return found


def _bold_answers(text: str) -> tuple[str, bool]:
    """The shape the deal cycle's intro email is written to: **1)** the question on its line, **a)** its options on the next, a blank line between questions. The words stay as they are."""
    done: list[str] = []
    for line in text.split("\n"):
        question = _QUESTION.match(line)
        if question and (asked := _FIRST_OPTION.search(question[2])):
            if done and done[-1].strip():
                done.append("")
            done.append(f"**{question[1]})** {question[2][:asked.start()].strip().rstrip(':').strip()}")
            done.append(_OPTION.sub(r"**\1)**", question[2][asked.start():].strip()))
        elif question:
            if done and done[-1].strip():
                done.append("")
            done.append(f"**{question[1]})** {question[2].strip()}")
        elif _FIRST_OPTION.match(line.strip()):
            done.append(_OPTION.sub(r"**\1)**", line.strip()))
        else:
            done.append(line)
    result = "\n".join(done)
    return result, result != text


def _sounds(own: str, kind: Kind, read_tone: Callable[[str], Iterable[str]] | None) -> list[str]:
    flags: list[str] = []
    if _HTML.search(own):
        flags.append("It has HTML tags in it, and they'd show as typed.")
    if _STRAY_MARKUP.search(own):
        flags.append("It has markdown in it (# or `). Take it out so it reads as a person wrote it.")
    plain = own.replace("’", "'").lower()
    stock = [phrase for phrase in STOCK_PHRASES if phrase in plain]
    if stock:
        flags.append(f"Stock phrase: \"{stock[0].capitalize()}\". Say it in your own words.")
    body = own.split("\n\n", 1)[1] if _GREETING.match(own) and "\n\n" in own else own
    if _OPENS_ON_ROLE.search(sentences_of(body.split("\n")[0])[0] if body.strip() else ""):
        flags.append("It opens on their job title. Open with them, or with why you're writing.")
    shouted = [word for word in _SHOUTED.findall(own) if word not in ALLOWED_CAPITALS]
    if shouted or "!!" in own or own.count("!") >= 3:
        flags.append("It reads as shouting: capitals or exclamation marks.")
    words = len(own.split())
    if kind in TOO_LONG_WORDS and words > TOO_LONG_WORDS[kind]:
        flags.append(f"It's long, at {words} words. Under {TOO_LONG_WORDS[kind]} reads better.")
    if read_tone is not None:
        flags.extend(read_tone(own))
    return flags


def own_words(body: str | None) -> str:
    """What they wrote, without the email they're answering underneath it."""
    return _tidy(_split_quoted(body or "")[0])


def check(
    body: str | None, *, kind: Kind = "email", first_name: str | None = None, sender_name: str | None = None, signed: bool = False, bold_answers: bool = False,
    read_tone: Callable[[str], Iterable[str]] | None = None, edited: bool = False,
) -> Checked:  # fmt: skip
    """``signed``: something signs it off anyway, such as the inbox's own signature. ``bold_answers``: it's an email of numbered questions and lettered options, which has a shape of its own.
    ``edited``: a rep wrote or changed it, so what's fixed is only offered, and a sign-off in someone else's name is also flagged."""
    typed, quoted = _split_quoted(body or "")
    own = _tidy(typed)
    if not own:
        return Checked(text=(body or "").strip())
    stops = _stops(own, kind)
    text, fixes = own, []
    name, sender_first = real_first_name(first_name), real_first_name(sender_name)
    if kind != "email" and _FORMATTING.search(text):
        # What LinkedIn gets is plain words and line breaks, so the box shouldn't promise more.
        text = plain_links(text)
        fixes.append("Took out the bold and links LinkedIn can't show")
    if bold_answers:
        text, shaped = _bold_answers(text)
        if shaped:
            fixes.append("Put the questions and their options in bold, on their own lines")
    if kind != "linkedin_connect":
        # A greeting isn't asked of LinkedIn, but the lines are still handled the same way.
        text, moved = _greeting_apart(text, name if kind == "email" else None)
        if moved:
            fixes.append("Put the greeting on its own line")
        if kind == "email":
            text, added = _greeting_added(text, name)
            if added:
                fixes.append(f"Added a greeting: Hi {name}")
        if kind == "email" or len(text) >= LINKEDIN_BLOCK_CHARS:
            text, split = _split_long(text)
            if split:
                fixes.append("Split the long block into short paragraphs")
        if kind == "email":
            text, apart = _closing_question_apart(text, sender_first)
            if apart:
                fixes.append("Put the closing question on its own line")
            wrong = None
            if sender_first:
                text, wrong = _signed_as_someone_else(text, sender_first, signed, name)
            if wrong:
                fixes.append(f"Signed as {wrong}; took the name off, as {sender_first}'s signature signs it" if signed else f"Signed as {wrong}; changed to {sender_first}, who sends it")
            if not signed and sender_first and not _has_sign_off(text, sender_first):
                text = f"{text}\n\nBest,\n{sender_first}"
                fixes.append(f"Added a sign-off: Best, {sender_first}")
    if text != own and text.split() == own.split() and not fixes:
        fixes.append("Tidied the line breaks")
    full = f"{text}\n\n{quoted}" if quoted else text
    flags = _sounds(text, kind, read_tone)
    if edited and kind == "email" and sender_first and (wrong := _signed_as_someone_else(own, sender_first, signed, name)[1]):
        flags.insert(0, f"Signed as {wrong} but sent from {sender_first}")
    return Checked(text=full, fixes=tuple(fixes), stops=tuple(stops), stops_after_fix=tuple(_stops(text, kind)), flags=tuple(flags))
