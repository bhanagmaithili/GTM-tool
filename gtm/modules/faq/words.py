"""Plain word handling for FAQs: no database, no AI. Matching a message to FAQs, spotting a question, and the checks that keep anything identifying out of a suggestion.

When any check is unsure it says no: a suggestion that might name a person is dropped, never edited into shape.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

STOP = frozenset(
    "a an the and or but if of to in on at for with from by is are was were be been it its this that these those i you we they he she do does did can could would should will shall may might have has had not no yes so as about into than then there here what which who whom how why when where please thanks thank hi hello hey also just our your their my me us them any some".split()
)  # fmt: skip
MIN_CONTENT_WORDS, SAME_QUESTION = 3, 0.6
MAX_QUESTION, MAX_ANSWER, MIN_ANSWER = 300, 1200, 20
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_LINK = re.compile(r"https?://|www\.|\b[\w-]+\.(?:com|io|co|net|org|ai|li|dev|app)\b", re.I)
_PHONE = re.compile(r"(?:\+?\d[\s().-]?){7,}")
_FIGURE = re.compile(r"[$€£₹]\s?\d|\d\s?%|\b\d{3,}\b|\b\d+(?:\.\d+)?\s?(?:k|m|mm|bn|million|billion|thousand|usd|eur|gbp|inr)\b", re.I)
_WORD = re.compile(r"[a-z0-9']+")
# What an admin must look at closely before it's approved: money, legal, security, and promises.
REVIEW_TERMS: dict[str, tuple[str, ...]] = {
    "price": ("price", "pricing", "cost", "costs", "fee", "fees", "discount", "quote", "budget", "per user", "per seat", "license", "licence", "subscription"),
    "legal": ("contract", "legal", "liability", "indemnity", "terms", "agreement", "msa", "nda", "gdpr", "warranty", "compliance", "dpa", "privacy"),
    "security": ("security", "secure", "encrypt", "encryption", "soc 2", "soc2", "iso 27001", "hipaa", "pen test", "penetration", "vulnerability", "certified", "certification", "sso"),
    "commitment": ("guarantee", "guaranteed", "promise", "commit", "committed", "we will", "we'll", "sla", "uptime", "by the end of", "within a week", "within 30 days", "no later than"),
}  # fmt: skip
_GREETING = re.compile(r"^(?:hi|hello|hey|dear|thanks|thank you|best|regards|cheers|sincerely)\b", re.I)
_QUOTED = re.compile(r"^(?:>|On .{5,200} wrote:\s*$|-{3,}\s*Original Message|From:\s)", re.M)


def own_text(text: str | None) -> str:
    """Only what they wrote, without the email under it."""
    found = _QUOTED.search(text or "")
    return (text or "")[: found.start()].strip() if found else (text or "").strip()


def content_words(text: str) -> frozenset[str]:
    return frozenset(word for word in _WORD.findall(text.lower()) if word not in STOP and len(word) > 2)


def similarity(first: frozenset[str], second: frozenset[str]) -> float:
    union = first | second
    return len(first & second) / len(union) if union else 0.0


def same_question(first: str, second: str) -> bool:
    one, two = content_words(first), content_words(second)
    return min(len(one), len(two)) >= MIN_CONTENT_WORDS and similarity(one, two) >= SAME_QUESTION


def group_questions(found: Iterable[tuple[object, str, str, object]], max_answers: int = 3) -> list[dict]:
    """Groups near-identical questions from (source, question, answer, link) rows. ``sources`` holds the distinct emails or calls that asked it."""
    groups: list[dict] = []
    for source, question, answer, link in found:
        for group in groups:
            if same_question(group["question"], question):
                group["sources"].add(source)
                group["links"].setdefault(source, link)
                if answer not in group["answers"] and len(group["answers"]) < max_answers:
                    group["answers"].append(answer)
                if len(answer) > len(group["answer"]):
                    group["answer"] = answer
                break
        else:
            groups.append({"question": question, "answer": answer, "answers": [answer], "sources": {source}, "links": {source: link}})
    return groups


def key_of(question: str) -> str:
    return " ".join(sorted(content_words(question)))[:120]


def questions_in(text: str) -> list[str]:
    """The sentences that ask something: a real question mark, not a guess from the wording."""
    found = []
    for sentence in (part.strip() for part in _SENTENCE.split(own_text(text))):
        if 15 <= len(sentence) <= MAX_QUESTION and not _GREETING.match(sentence) and sentence.endswith("?"):
            found.append(sentence)
    return found


def answer_of(text: str | None) -> str:
    """A rep's reply without greeting and sign-off lines."""
    lines = [line.strip() for line in own_text(text).split("\n")]
    kept = [line for line in lines if line and not _GREETING.match(line) and len(line.split()) > 2]
    return " ".join(kept)[:MAX_ANSWER].strip()


def identity_words(*names: str | None) -> frozenset[str]:
    """Everything that names the person, their company or the rep: the words that must not appear."""
    words: set[str] = set()
    for name in names:
        words.update(word for word in _WORD.findall((name or "").lower()) if len(word) >= 3 and word not in STOP)
    return frozenset(words)


def is_clean(text: str, identity: Iterable[str], *, strict: bool) -> bool:
    """No address, link, phone number or identifying word. ``strict`` (a question, which is short) also refuses any capitalised word mid-sentence that isn't the product's own name: unsure means no."""
    if _EMAIL.search(text) or _LINK.search(text) or _PHONE.search(text) or _FIGURE.search(text):
        return False
    words = set(_WORD.findall(text.lower()))
    if any(word in words for word in identity):
        return False
    if strict:
        for sentence in _SENTENCE.split(text):
            mid = re.findall(r"\b[A-Z][a-z]+\b", sentence.split(" ", 1)[1] if " " in sentence else "")
            if [word for word in mid if word not in {"Beacon", "I", "CRM"}]:
                return False
    return True


def review_reasons(text: str) -> list[str]:
    """Why an answer needs an admin's second look: it talks about money, legal terms, security or a promise."""
    plain = f" {' '.join(_WORD.findall(text.lower()))} "
    return [reason for reason, terms in REVIEW_TERMS.items() if any(f" {term} " in plain for term in terms)]


def score(question: str, query: str) -> int:
    """How many content words a FAQ question and a message have in common."""
    return len(content_words(question) & content_words(query))


def pick(faqs: list[tuple[str, str, str, str | None]], query: str, *, top: int = 5, least: int = 2) -> list[dict[str, str]]:
    """The best matches for a message by shared words, best first. Nothing that shares fewer than ``least`` words. Each is (id, question, answer, tags)."""
    ranked = sorted(((score(f"{question} {tags or ''}", query), faq_id, question, answer) for faq_id, question, answer, tags in faqs), key=lambda row: (-row[0], row[2]))
    return [{"id": faq_id, "question": question, "answer": answer} for found, faq_id, question, answer in ranked[:top] if found >= least]
