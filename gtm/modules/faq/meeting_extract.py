"""The seam between reading a call and judging what was read.

Everything BEFORE the seam is an extractor: it turns one parsed call into question/answer pairs. Everything AFTER is shared and does not care how the pairs were found: privacy cleaning (``meeting_parse.clean_pair``: names, company, domain, figures, the no-digit rule), grouping by key, the single_call rule, the per-run cap, the notification, the per-source counts and errors, and the card's source label (``meetings_source.read`` and ``suggest._propose``).

``RulesExtractor`` is the default (speaker turns, strict question shape, answer pairing). ``model_extract.ModelExtractor`` (one model call per transcript) is selected only while the switch ``faq_model_extract_on`` is ON (default off); see ``select``. Whatever extractor runs, its pairs pass the same filters unchanged.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Literal, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import meeting_parse as mp

if TYPE_CHECKING:
    from gtm.modules.faq.model_extract import ModelRun

EXTRACTOR: Literal["rules", "model"] = "rules"  # the default; the switch (faq_model_extract_on) selects "model", see select()


@dataclass(frozen=True)
class QAPair:
    """One client question and the rep's answer. ``names`` is everyone who spoke (the privacy filter refuses these words)."""

    question: str
    answer: str
    call: uuid.UUID
    names: frozenset[str] = frozenset()
    side: str = "theirs"  # whose question it was; only prospect questions are ever extracted
    source: str = "meeting"
    method: Literal["rules", "model"] = "rules"


@dataclass(frozen=True)
class ParsedCall:
    """One call as the extractors see it: the id, the speaker turns, which names are ours and theirs, and whether anyone outside Beacon is on the invite."""

    call: uuid.UUID
    turns: list[mp.Turn]
    ours: set[str] = field(default_factory=set)
    theirs: set[str] = field(default_factory=set)
    has_outsider: bool = False


class QuestionExtractor(Protocol):
    async def extract(self, call: ParsedCall) -> list[QAPair]:
        """Prospect questions with the rep's answer. Must return plain text only (no markup), prospect questions only, and may return anything: every pair is cleaned afterwards."""
        ...


class RulesExtractor:
    method = "rules"

    async def extract(self, call: ParsedCall) -> list[QAPair]:
        return [QAPair(q, a, call.call, names, method="rules") for q, a, names in mp.pairs_of(call.turns, call.ours, call.theirs, call.has_outsider)]


async def select(session: AsyncSession, now: datetime) -> tuple[QuestionExtractor, ModelRun | None]:
    """The extractor for this run, a function of the switch: rules unless ``faq_model_extract_on`` is on. The ModelRun carries the cap, spend and fallback reasons for the per-source note (None for rules)."""
    from gtm.modules.faq import model_extract

    if EXTRACTOR == "rules" and not await model_extract.switch_on(session):
        return RulesExtractor(), None
    run = await model_extract.start(session, now)
    return model_extract.ModelExtractor(run), run


def extractor() -> QuestionExtractor:
    """The default (rules) extractor, for callers with no database session; ``select`` is the switch-aware choice."""
    return RulesExtractor()
