"""Hand H2: the community-answer drafter on the Marketing v2 workflows (Community answers, Reddit and communities). New module, plugs into CP1's registry with ONE line; nothing in v2_inputs / v2_specs / v2_wire / agent.py is edited.

``build(src)`` is the drafter's input ("Mkt v2 Community Answer Drafter"): channel head, ``thread{title, body, community, url}``, ``allow_links`` (false unless the brief says true), ``limits{max_words}`` (default 220, Studio accepts 40 to 500),
``approved_facts`` (F1..Fn, the same ids the other v2 drafters use) and ``client_permissions``. ``build_check(src, answer)`` is the second call's input (checker-short-formats, ``format community``, ``piece.body_md`` = the answer).
``read(result)`` lifts the drafter's answer (``answer_md``, ``key_points``, ``disclosure_note``, ``word_count``, ``has_link``, ``claims_used``, ``open_questions``, ``markers_left``, ``truncated``) into the draft the CRM stores, plus the
reasons it must NOT be taken as ready (a link nobody allowed, leftover markers, a cut-off answer, no text). Nothing here sends, writes or spends: a person still posts the answer by hand and states the disclosure.

THE THREAD is the one input the CRM cannot fill: a person pastes it into the slot brief (``brief.thread`` = {title, body, community, url}, or the flat ``thread_title`` / ``thread_body`` / ``thread_community`` / ``thread_url``). Until then the
older fallback applies (topic as the title, notes as the body); with neither, the call is refused BEFORE sending, naming ``thread.title`` / ``thread.body``."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from gtm.modules.content_sequences import v2_inputs, v2_results
from gtm.modules.content_sequences.v2_inputs import Refused, Source
from gtm.modules.content_sequences.v2_specs import SPECS, Spec

NAME = "community-answer"
CHECKER = "checker-short-formats"
FORMAT = "community"
CHANNELS = ("Community answers", "Reddit and communities")
DEFAULT_WORDS, MIN_WORDS, MAX_WORDS = 220, 40, 500  # Studio's own bounds for limits.max_words
LIMIT, CHECK_LIMIT = 40_000, 80_000  # Studio's own input limits (Marketing agent, 22 Nov): community-answer 40 000, checker-short-formats 80 000; held here so the registry's per-workflow budget change cannot break this module
BODY_CAP = 6_000  # a pasted thread longer than this is cut (Studio's input is capped well below; the budget check still applies)
# the short-format checker needs only the answer, the facts and the thread's topic: a community answer has no reader, angle or call to action (the registry's spec for the checker call must not ask for them)
CHECK_REQUIRED = ("format", "channel", "piece.body_md", "approved_facts", "brief.topic", "brief.reader", "brief.angle", "brief.proof_points")  # Studio's checker-short-formats needs the slot's reader, angle and proof points for every format, community included
CHECK_KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "brief", "limits", "approved_facts")
CHECK_SPEC = Spec(CHECKER, None, CHECK_REQUIRED, CHECK_KEYS)
THREAD_MISSING = "Not sent to Studio: paste the thread (its title and text) into the slot brief first. Nothing was spent."
LINK = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|io|ai|li|org|net|co)/", re.IGNORECASE)


@dataclass
class CommunityRead:
    title: str  # the thread's title when known, else the answer's first words: a community answer has no title block
    body: str  # answer_md
    history: str  # key points, disclosure, length, claims, open questions: the run's notes text, never a check
    disclosure_note: str = ""
    key_points: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # reasons it must not be taken as ready; empty means it can go on to the check
    truncated: bool = False
    check: v2_results.CheckOut | None = None


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _url(value: Any) -> str | None:
    link = _text(value)
    if not link:
        return None
    parts = urlsplit(link)
    return link if parts.scheme in ("http", "https") and parts.netloc else None  # a pasted word that is not an address is dropped, never sent as one


def thread_of(src: Source) -> dict[str, str]:
    """The thread as the brief carries it; only the keys that have a value."""
    raw = src.brief.get("thread") if isinstance(src.brief.get("thread"), dict) else {}
    flat = {k: src.brief.get(f"thread_{k}") for k in ("title", "body", "community", "url")}
    title = _text(raw.get("title")) or _text(flat["title"]) or _text(src.brief.get("topic")) or _text(src.theme)
    body = _text(raw.get("body")) or _text(flat["body"]) or _text(src.notes)
    out = {"title": title, "body": body[:BODY_CAP] if body else None, "community": _text(raw.get("community")) or _text(flat["community"]), "url": _url(raw.get("url")) or _url(flat["url"])}
    return {k: v for k, v in out.items() if v}


def max_words(src: Source) -> int:
    """limits.max_words: the brief's own number when it is a whole number inside Studio's bounds, else 220."""
    raw = src.brief.get("max_words")
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and MIN_WORDS <= raw <= MAX_WORDS else DEFAULT_WORDS


def allow_links(src: Source) -> bool:
    return src.brief.get("allow_links") is True  # only an explicit true; anything else, and anything missing, is false


def _head(src: Source, step: str) -> dict[str, Any]:
    return {"channel": src.channel, "channel_type": src.channel_type, "step": step or src.step, "format": FORMAT}


def _refuse_big(out: dict[str, Any], limit: int) -> None:
    if (n := v2_inputs.size_of(out)) > limit:
        biggest = max(out, key=lambda k: len(str(out[k])))
        raise Refused(f"Not sent to Studio: the input is too large ({n:,} characters, limit {limit:,}): {biggest} is the big one. Nothing was spent.")


def build(src: Source) -> dict[str, Any]:
    """The drafter's input. Raises ``Refused`` (pre-send, nothing spent) naming what is missing or too large."""
    spec = SPECS[NAME]
    thread = thread_of(src)
    out = {**_head(src, "draft"), "thread": thread, "allow_links": allow_links(src), "limits": {"max_words": max_words(src)}, "client_permissions": src.old.get("client_permissions") or []}
    out["approved_facts"] = v2_inputs._facts(src, LIMIT - 8_000)  # noqa: SLF001 - the shared F1..Fn builder; the facts leave 8 000 characters for the thread (cut at 6 000) and the head
    out = {k: v for k, v in out.items() if k in spec.keys}
    if not thread.get("title") or not thread.get("body"):
        raise Refused(THREAD_MISSING)
    _refuse_big(out, LIMIT)
    if gone := v2_inputs.missing(spec, out):
        raise Refused(v2_inputs.contract.pre_send_message(v2_inputs._contract(spec), gone))  # noqa: SLF001
    return out


def build_check(src: Source, answer: str) -> dict[str, Any]:
    """The checker's input for the answer text (format community): the answer as ``piece.body_md``, the slot's own brief (topic, reader, angle, call to action, proof points: the same brief the draft used, proof text included; the thread's title is the topic when the slot has none), the same approved facts and the same word limit the drafter was held to."""
    thread = thread_of(src)
    body = _text(answer)
    out = {**_head(src, "check"), "piece": {"body_md": body} if body else {}, "brief": {"topic": thread.get("title") or "", **v2_inputs._brief(src)}, "limits": {"max_words": max_words(src)},
           "approved_facts": v2_inputs._facts(src, CHECK_LIMIT - 8_000)}  # noqa: SLF001
    out = {k: v for k, v in out.items() if k in CHECK_KEYS}
    _refuse_big(out, CHECK_LIMIT)
    if gone := v2_inputs.missing(CHECK_SPEC, out):
        raise Refused(v2_inputs.contract.pre_send_message(v2_inputs._contract(CHECK_SPEC), gone))  # noqa: SLF001
    return out


def _lines(result: dict[str, Any], body: str) -> list[str]:
    lines: list[str] = []
    if points := v2_results._words(result.get("key_points")):  # noqa: SLF001
        lines.append("Key points: " + "; ".join(points))
    if note := _text(result.get("disclosure_note")):
        lines.append("Disclosure (the poster must say this): " + note)
    words = result.get("word_count") if isinstance(result.get("word_count"), int) else len(body.split())
    lines.append(f"Length: {words} words")
    if claims := v2_results._words(result.get("claims_used")):  # noqa: SLF001
        lines.append("Claims used: " + "; ".join(claims))
    if questions := v2_results._words(result.get("open_questions")):  # noqa: SLF001
        lines.append("Open questions: " + "; ".join(questions))
    if markers := v2_results._words(result.get("markers_left")):  # noqa: SLF001
        lines.append("Markers left in the text: " + "; ".join(markers))
    return lines


def problems_of(result: dict[str, Any], body: str, allowed: bool) -> list[str]:
    """Why an answer must not go on as ready (plain words). A link the brief did not allow is one, whether Studio says ``has_link`` or the text has an address in it."""
    out: list[str] = []
    if not body:
        out.append("The drafter returned no answer text.")
    if result.get("truncated"):
        out.append("The answer may be cut off.")
    if result.get("markers_left") not in (None, False, [], ""):
        out.append("The answer still has markers to resolve (" + "; ".join(v2_results._words(result.get("markers_left"))) + ")." if v2_results._words(result.get("markers_left")) else "The answer still has markers to resolve.")  # noqa: SLF001
    if not allowed and (result.get("has_link") is True or LINK.search(body)):
        out.append("The answer has a link, and links are not allowed for this thread.")
    return out


def read(result: dict[str, Any] | None, src: Source | None = None) -> CommunityRead | None:
    """The drafter's ``result`` as the draft the CRM stores; None when it has no ``answer_md`` at all (not a drafter answer). ``src`` (when given) supplies the thread's title and whether links were allowed."""
    r = result if isinstance(result, dict) else {}
    if not isinstance(r.get("answer_md"), str):
        return None
    body = r["answer_md"].strip()
    thread = thread_of(src) if src is not None else {}
    title = thread.get("title") or " ".join(body.split()[:10])[:300] or "Community answer"
    allowed = allow_links(src) if src is not None else False
    return CommunityRead(title=title, body=body, history="\n".join(_lines(r, body)), disclosure_note=_text(r.get("disclosure_note")) or "", key_points=v2_results._words(r.get("key_points")),  # noqa: SLF001
                         problems=problems_of(r, body, allowed), truncated=bool(r.get("truncated")))


def read_check(result: dict[str, Any] | None) -> v2_results.CheckOut | None:
    """The checker's answer (same envelope as every short format): verdict, six checks, claims, open questions."""
    return v2_results.check_from(result)
