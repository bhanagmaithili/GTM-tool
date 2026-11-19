"""The seam between reading a call and judging what was read.

Everything BEFORE the seam is an extractor: it turns one parsed call into question/answer pairs. Everything AFTER is shared and does not care how the pairs were found: privacy cleaning (``meeting_parse.clean_pair``: names, company, domain, figures, the no-digit rule), grouping by key, the single_call rule, the per-run cap, the notification, the per-source counts and errors, and the card's source label (``meetings_source.read`` and ``suggest._propose``).

``RulesExtractor`` is the current behaviour (speaker turns, strict question shape, answer pairing). ``ModelExtractor`` is a marked, NOT IMPLEMENTED placeholder for a later model-based extractor: it makes no model call, holds no prompt, and is never selected (``EXTRACTOR`` is "rules"). Whatever extractor runs, its pairs pass the same filters unchanged.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal, Protocol

from gtm.modules.faq import meeting_parse as mp

EXTRACTOR: Literal["rules", "model"] = "rules"  # the selector: "model" stays unselectable until a decision says otherwise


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


class ModelExtractor:
    """NOT IMPLEMENTED. A later model-based extractor goes here and returns the same ``QAPair`` list (method='model'). No model call, no prompt, no spend exists in this code."""

    method = "model"

    async def extract(self, call: ParsedCall) -> list[QAPair]:
        raise NotImplementedError("the model extractor is not built; EXTRACTOR must stay 'rules'")


def extractor() -> QuestionExtractor:
    """The selected extractor. 'model' gives the stub, whose call raises, so the source reports an error instead of guessing."""
    return RulesExtractor() if EXTRACTOR == "rules" else ModelExtractor()
