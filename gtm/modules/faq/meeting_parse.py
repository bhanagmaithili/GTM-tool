"""Reading a call transcript: speaker turns, whose side a speaker is on, what a real prospect question is, and the rep's answer to it. Pure functions, no database, no AI.

Real Gemini shape (checked on production text): CRLF line ends, a BOM, Gemini's own summary first, then the transcript with a timestamp on its OWN line (hh:mm:ss, once per chunk) and turns as plain ``Full Name: text`` lines with no time prefix. A line with no label continues the turn above; a stray non-ASCII character may sit before a name.
The older ``[hh:mm:ss] Name: text`` shape and tl;dv segments ("speaker: text" lines) still read.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any

from gtm.modules.faq import words
from gtm.platform.domains import is_internal_address

# Every tunable of the meetings source lives here, in one place (the funnel diagnostics print them next to the counts).
MIN_Q_WORDS, MAX_Q_WORDS = 6, 40  # a question is 6 to 40 words
MIN_ANSWER_WORDS = 25  # a question asked in ONE call needs a rep answer of at least this many words
ANSWER_TURN_WINDOW = 3  # the rep's answer is looked for in the next three turns
ANSWER_SPAN_WORDS = 225  # about 90 seconds of speech: stop looking after this much text
INTERJECTION_WORDS = 8  # a client turn shorter than this ("right", "okay", "got it") is skipped
DIGIT_RULE = True  # no digit anywhere in a question or an answer (spelled-out numbers are fine)
SINGLE_CALL_CAP = 5  # at most 5 single-call suggestions a day
SINGLE_CALL_WORDS, MAX_ANSWER_TURNS = MIN_ANSWER_WORDS, ANSWER_TURN_WINDOW  # older names
LABEL_MIN, LABEL_MAX = 2, 20  # a one-word speaker label is 2 to 20 characters
_UP = "A-ZÀ-ÖØ-Þ"
_STAMP_LINE = re.compile(r"^\s*\[?\(?\d{1,2}:\d{2}:\d{2}\)?\]?\s*$")
_STAMPED = re.compile(rf"^\s*\[?\(?\d{{1,2}}:\d{{2}}(?::\d{{2}})?\)?\]?\s*\**([{_UP}][^:\n*]{{1,40}}?)\**\s*:\**\s*(\S.*)$")
_PLAIN = re.compile(rf"^[^A-Za-z*]{{0,2}}\**([{_UP}][^:\n*]{{1,40}}?)\**\s*:\**\s+(\S.*)$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_NOT_SPEAKERS = frozenset("notes note summary action items next steps transcript attendees agenda details decisions topics highlights overview recap questions answers update key points".split())
# One-word labels (first name only) are accepted, but never these: headings and words that precede a colon in running speech.
_NOT_ONE_WORD = _NOT_SPEAKERS | frozenset("question answer item todo todos follow followup ups outcome outcomes takeaways takeaway context background issue issues risk risks decision example examples important reminder warning however also okay ok yes no yeah yep so well right sure thanks thank sorry hello hi hey and but or because then now today tomorrow monday tuesday wednesday thursday friday saturday sunday http https ftp mailto www pm am".split())
_PARTICLES = frozenset("van von de der den di da la le bin al el".split())
_NAME_TOKEN = re.compile(rf"^[{_UP}][\w'.-]*$")
_FILLERS = frozenset("and so but yeah yep okay ok right well um uh like yes no now also then actually".split())  # leading discourse markers: skipped before the question-word test
_STARTERS = frozenset("what how why when where which who whose can could do does did is are was were will would should shall may might have has am".split())
_PRONOUN_AUX = frozenset("i you we they he she it me us them my your our their this that these those is are was were be been am do does did have has had can could would should will shall may might the a an and or of to in on at".split())
_LOGISTICS = re.compile(r"\b(hear me|see my screen|see the screen|share (?:your|my) screen|waiting for|recording|on mute|unmute|next call|next meeting|send (?:me )?the (?:invite|deck)|calendar)\b", re.I)


@dataclass(frozen=True)
class Turn:
    speaker: str
    text: str


def _normalise(transcript: str) -> list[str]:
    return transcript.replace("﻿", "").replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _label(line: str, *, real: bool) -> tuple[str, str] | None:
    found = _STAMPED.match(line) or _PLAIN.match(line)
    if not found:
        return None
    name, spoken = found.group(1).strip(), found.group(2).strip()
    tokens = name.split()
    if not 1 <= len(tokens) <= 4 or set(name_key(name).split()) <= _NOT_SPEAKERS:
        return None
    if real and len(tokens) == 1 and not _one_word_ok(name, spoken):
        return None  # a first name alone is a speaker only when it cannot be a heading, a scheme or a time
    if not all(_NAME_TOKEN.match(t) or t in _PARTICLES for t in tokens) or any(c.isdigit() for c in name):
        return None
    return name, spoken


def _one_word_ok(name: str, spoken: str) -> bool:
    return LABEL_MIN <= len(name) <= LABEL_MAX and name.lower() not in _NOT_ONE_WORD and not spoken.startswith("//") and not spoken.replace(":", "").replace(".", "").replace(" ", "").isdigit()


def turns_of(transcript: str) -> list[Turn]:
    """Speaker turns. With standalone hh:mm:ss lines (Gemini), everything above the first is the summary and is ignored, the lines are chunk markers, and a label is a name (a first name alone counts unless it is a heading word, a link scheme or a time). Without them, bullet lines are skipped and any capitalised label counts. A text with no labels gives none."""
    lines = _normalise(transcript)
    first = next((i for i, line in enumerate(lines) if _STAMP_LINE.match(line)), None)
    real = first is not None
    turns: list[list[str]] = []
    for line in lines[first or 0 :]:
        if not line.strip() or _STAMP_LINE.match(line):
            continue
        if not real and line.lstrip().startswith(("* ", "- ", "• ")):
            continue
        found = _label(line, real=real)
        if found:
            turns.append([found[0], found[1]])
        elif turns:
            turns[-1][1] += " " + line.strip()
    merged: list[Turn] = []
    for speaker, spoken in turns:
        if merged and merged[-1].speaker == speaker:
            merged[-1] = Turn(speaker, f"{merged[-1].text} {spoken}".strip())
        elif spoken:
            merged.append(Turn(speaker, spoken))
    return merged


def segment_turns(recording: dict[str, Any] | None) -> list[Turn]:
    """tl;dv's stored transcript segments ({speaker, text}) as turns."""
    payload = (recording or {}).get("transcript")
    segments = payload.get("data") if isinstance(payload, dict) else None
    lines = [f"{str(s.get('speaker') or '').strip()}: {str(s.get('text') or '').strip()}" for s in segments if isinstance(s, dict) and s.get("speaker") and s.get("text")] if isinstance(segments, list) else []
    return turns_of("\n".join(lines))


def name_key(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z ]", " ", plain).split())


def sides(attendees: Any, team: set[str], internal: set[str]) -> tuple[set[str], set[str]]:
    """(our names, their names) as keys, from the invite and our users."""
    ours, theirs = {name_key(t) for t in team}, set()
    for person in attendees if isinstance(attendees, list) else []:
        if not isinstance(person, dict):
            continue
        email = str(person.get("email") or "").strip().lower()
        keys = {k for k in (name_key(str(person.get("name") or "")), name_key(email.split("@")[0].replace(".", " "))) if k}
        (ours if is_internal_address(email, internal) else theirs).update(keys)
    return ours, theirs


def _same_person(key: str, other: str) -> bool:
    a, b = key.split(), other.split()
    return key == other or (len(a) >= 2 and len(b) >= 2 and a[0] == b[0] and a[-1] == b[-1])


def side_of(speaker: str, ours: set[str], theirs: set[str], has_outsider: bool) -> str | None:
    """'ours', 'theirs', or None when unsure. Whole name or first+last tokens, any case or spacing; a first name alone counts when exactly one side has it."""
    key = name_key(speaker)
    if not key:
        return None
    mine, other = any(_same_person(key, k) for k in ours), any(_same_person(key, k) for k in theirs)
    if mine != other:
        return "ours" if mine else "theirs"
    if mine and other:
        return None
    first = key.split()[0]
    mine, other = any(k.split()[0] == first for k in ours), any(k.split()[0] == first for k in theirs)
    if mine != other:
        return "ours" if mine else "theirs"
    if mine and other:
        return None
    return "theirs" if has_outsider else None


Q_REASONS = ("too short", "too long", "no leading question word/modal", "contains digit", "filler/fragment rule", "call logistics")


def question_faults(sentence: str) -> list[str]:
    """Every rule a sentence ending '?' fails, in the order of ``Q_REASONS`` (empty: a real question). A complete interrogative is 6 to 40 words, starts (after any leading discourse marker) with a question word or modal, has no digit, is not a fragment or backchannel and not call logistics."""
    sentence = sentence.strip()
    tokens = re.findall(r"[a-z']+", sentence.lower())
    count = len(sentence.split())
    lead = 0
    while lead < len(tokens) and tokens[lead] in _FILLERS:
        lead += 1
    faults = []
    if count < MIN_Q_WORDS:
        faults.append("too short")
    if count > MAX_Q_WORDS or len(sentence) > words.MAX_QUESTION:
        faults.append("too long")
    if not (lead < len(tokens) and tokens[lead] in _STARTERS):
        faults.append("no leading question word/modal")
    if DIGIT_RULE and any(c.isdigit() for c in sentence):
        faults.append("contains digit")
    lowered = sentence.lower()
    if (
        (lead and count - lead < MIN_Q_WORDS)  # "and ... ?" with too little after the marker
        or ("you know" in lowered and count < 8)
        or sum(t in _PRONOUN_AUX for t in tokens) / max(len(tokens), 1) > 0.6
        or len(words.content_words(sentence)) < words.MIN_CONTENT_WORDS
    ):
        faults.append("filler/fragment rule")
    if _LOGISTICS.search(sentence):
        faults.append("call logistics")
    return faults if sentence.endswith("?") else ["not a question mark", *faults]


def is_real_question(sentence: str) -> bool:
    return not question_faults(sentence)


def questions_in(spoken: str) -> list[str]:
    return [s for s in (p.strip() for p in _SENTENCE.split(spoken)) if is_real_question(s)]


def pairs_of(turns: list[Turn], ours: set[str], theirs: set[str], has_outsider: bool, trace: Callable[[str, str], None] | None = None) -> list[tuple[str, str, frozenset[str]]]:
    """(question, the rep's answer, everyone's names) for each prospect question the rep answered within the next three turns. A short client interjection ("right", "got it") is skipped; a client turn with a real question or more to say ends the search. A cut transcript's last line has no answer and is left out."""
    spoke = Counter(t.speaker for t in turns)
    kinds = [side_of(t.speaker, ours, theirs, has_outsider and spoke[t.speaker] >= 2) for t in turns]  # a name that matches nobody counts as theirs only if it speaks at least twice
    names = frozenset(w for t in turns for w in words.identity_words(t.speaker))
    found = []
    for index, turn in enumerate(turns):
        asked = questions_in(turn.text) if kinds[index] == "theirs" else []
        if not asked:
            continue
        reply: list[str] = []
        span = 0
        for later, kind in zip(turns[index + 1 : index + 1 + ANSWER_TURN_WINDOW], kinds[index + 1 :], strict=False):
            count = len(later.text.split())
            span += count
            if kind == "ours":
                reply.append(later.text)
            elif kind == "theirs" and count < INTERJECTION_WORDS and not questions_in(later.text):
                pass
            else:
                break
            if span > ANSWER_SPAN_WORDS:
                break
        answer = " ".join(reply)[: words.MAX_ANSWER].strip()
        if reply and len(answer) >= words.MIN_ANSWER:
            found.extend((question, answer, names) for question in asked)
        elif trace:  # the funnel diagnostics: why a strict question got no answer
            for question in asked:
                trace("rep answer too short (<20 characters)" if reply else "no rep answer found in the next turns", question)
    return found


def single_call_ok(answer: str, already: int) -> bool:
    """May a question asked in ONE call become a suggestion: a substantive rep answer, and the day's cap of such suggestions not yet reached."""
    return already < SINGLE_CALL_CAP and len(answer.split()) >= MIN_ANSWER_WORDS


def clean_pair(question: str, answer: str, identity: frozenset[str] | set[str]) -> bool:
    """The email cleaning (no names, company, domain, address, link, phone, money, percentage or big number; a strict question) plus, for spoken text, no digit at all in the question or the answer."""
    return not (DIGIT_RULE and any(c.isdigit() for c in question + answer)) and words.is_clean(question, identity, strict=True) and words.is_clean(answer, identity, strict=False)
