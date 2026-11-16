"""Reading a meeting's stored summary and next steps for topics, competitors and questions. Rules only: no model, no network."""
from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

# The only topics a mention can carry: the keyword that shows it, in a fixed vocabulary, so no text of the call is copied.
TOPICS: dict[str, tuple[str, ...]] = {
    "pricing": ("pricing", "price", "cost", "budget", "quote", "discount", "licen", "per seat", "subscription"),
    "implementation": ("implementation", "implement", "onboarding", "go-live", "go live", "rollout", "deployment", "configuration"),
    "integration": ("integration", "integrate", "api", "salesforce", "workday", "netsuite", "sap", "servicenow", "connector"),
    "security": ("security", "soc 2", "soc2", "iso 27001", "gdpr", "compliance", "penetration", "data residency", "sso"),
    "roi": ("roi", "return on investment", "business case", "payback", "savings", "efficiency"),
    "timeline": ("timeline", "deadline", "by q", "next quarter", "this quarter", "go-live date", "start date"),
    "migration": ("migration", "migrate", "data load", "legacy", "cutover", "conversion"),
    "ai": ("ai ", " ai", "agent", "automation", "automate", "machine learning", "llm"),
    "partnership": ("partner", "reseller", "referral", "co-sell", "alliance", "marketplace"),
    "reference": ("reference", "case study", "customer story", "similar customer"),
    "legal": ("contract", "msa", "dpa", "legal", "redline", "procurement", "terms"),
}
GENERAL = "general"
QUESTION_MAX = 140
QUESTIONS_PER_MEETING = 3
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+|\s*[•\-–]\s+")


@dataclass(frozen=True)
class Mention:
    topic: str
    competitor: str
    question: str


def sentences(*texts: str | None) -> list[str]:
    found: list[str] = []
    for text in texts:
        for part in _SENTENCE.split(text or ""):
            part = " ".join(part.split())
            if part:
                found.append(part)
    return found


def topic_of(sentence: str) -> str | None:
    low = f" {sentence.lower()} "
    for topic, words in TOPICS.items():
        if any(word in low for word in words):
            return topic
    return None


def competitor_in(sentence: str, names: Collection[str]) -> str:
    """The first competitor named, matched as a whole word, case-insensitive; the name as the competitor list spells it."""
    for name in sorted(names, key=len, reverse=True):
        if name and re.search(rf"(?<![\w]){re.escape(name.lower())}(?![\w])", sentence.lower()):
            return name
    return ""


def short(question: str) -> str:
    question = question.strip()
    return question if len(question) <= QUESTION_MAX else question[: QUESTION_MAX - 1].rstrip() + "…"


def read(texts: list[str | None], competitors: Collection[str]) -> list[Mention]:
    """Distinct mentions in a meeting's stored text: a sentence naming a topic or a competitor, and up to three questions asked."""
    found: dict[tuple[str, str, str], Mention] = {}
    asked = 0
    for sentence in sentences(*texts):
        topic, competitor = topic_of(sentence), competitor_in(sentence, competitors)
        is_question = sentence.endswith("?")
        if is_question:
            if asked >= QUESTIONS_PER_MEETING:
                is_question = False
            else:
                asked += 1
        if not (topic or competitor or is_question):
            continue
        mention = Mention(topic or (GENERAL if is_question or competitor else ""), competitor, short(sentence) if is_question else "")
        found.setdefault((mention.topic, mention.competitor, mention.question), mention)
    return list(found.values())
