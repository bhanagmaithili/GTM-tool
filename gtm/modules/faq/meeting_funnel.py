"""Funnel diagnostics for the rule-based meetings source: why '?' sentences are dropped, stage by stage, with anonymised shapes. Pure, no database, no AI, never real text beyond the first three words (a capitalised word after the first is hidden)."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

SHAPES_PER_REASON = 3


def shape_of(text: str) -> str:
    """'does it support ... (12w)': the first three words, lower-cased, a capitalised later word shown as <N>, and the word count."""
    parts = text.split()
    head = [("<N>" if i and re.match(r"^[A-Z]", w) else w.lower().strip("?,.;:")) for i, w in enumerate(parts[:3])]
    return f"{' '.join(head)}{' ...' if len(parts) > 3 else ''} ({len(parts)}w)"


class Funnel:
    """Counts per stage and reason. ``first`` is the first failing rule, ``sole`` the sentences for which it was the ONLY failing rule (what loosening that rule alone would recover)."""

    def __init__(self) -> None:
        self.first: dict[str, Counter] = defaultdict(Counter)
        self.sole: dict[str, Counter] = defaultdict(Counter)
        self.shapes: dict[tuple[str, str], list[str]] = defaultdict(list)
        self.passed: Counter = Counter()

    def reject(self, stage: str, reasons: list[str] | str, text: str) -> None:
        reasons = [reasons] if isinstance(reasons, str) else reasons
        self.first[stage][reasons[0]] += 1
        if len(reasons) == 1:
            self.sole[stage][reasons[0]] += 1
        kept = self.shapes[(stage, reasons[0])]
        if len(kept) < SHAPES_PER_REASON:
            kept.append(shape_of(text))

    def render(self) -> list[str]:
        out = []
        for stage, reasons in self.first.items():
            out.append(f"\n{stage}: rejected {sum(reasons.values())}, passed {self.passed[stage]}")
            out.append(f"  {'count':>6}  {'only-reason':>11}  reason")
            for reason, n in reasons.most_common():
                out.append(f"  {n:6d}  {self.sole[stage][reason]:11d}  {reason}")
                out.extend(f"            e.g. {s}" for s in self.shapes[(stage, reason)])
        return out
