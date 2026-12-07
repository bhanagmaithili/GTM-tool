"""The scoring itself: pure functions, no database and no clock of their own. A person gets a profile score (fit, 0 to 100), an activity score (intent, -100 to 100, after decay) and a band from the pair.

Every contribution comes back with its points and a reason in plain words (the "Why this score" view reads exactly these). The bands are checked from the top, so Hot is never shown as plain Ready for SDR.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

HOT, READY, NURTURE, LOW, OUT = "hot", "ready_for_sdr", "p1_nurture", "p2_low_priority", "disqualified"
NOT_ENOUGH = "Not enough data"


@dataclass(frozen=True)
class Reason:
    label: str
    points: int


@dataclass(frozen=True)
class Signal:
    """One thing the person did: its kind (a key of rules["activity"]), when, and an id so the same event is never counted twice."""

    kind: str
    at: datetime
    ident: str
    label: str = ""


@dataclass(frozen=True)
class Person:
    title: str | None = None
    email: str | None = None
    employees: int | None = None
    revenue_usd: float | None = None
    industry: str | None = None
    not_a_fit: str | None = None  # a person (or the qualifier) already marked it, with the reason: always Disqualified
    competitor: bool = False


@dataclass
class Scored:
    profile: int | None
    activity: int
    combined: int | None
    band: str
    profile_reasons: list[Reason] = field(default_factory=list)
    activity_reasons: list[Reason] = field(default_factory=list)
    disqualified_for: str | None = None


def _fold(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _step(table: list[list[float]], value: float) -> int:
    return next((int(p) for floor, p in table if value >= floor), 0)


def title_points(title: str | None, rules: dict[str, Any]) -> tuple[int, str]:
    """(points, why): the best tier whose words the title contains, plus 0 to 5 for seniority inside that tier. A title in no tier scores 0 (never a deduction)."""
    t = _fold(title)
    if not t:
        return 0, "No job title"
    for name in ("p0", "p1", "p2"):
        tier = rules["title_tiers"][name]
        if any(_fold(w) in t for w in tier["words"]):
            bonus = max((b for w, b in rules["seniority_bonus"].items() if _fold(w) in t.split() or _fold(w) in t), default=0)
            return int(tier["points"]) + min(int(bonus), 5), f"{name.upper()} job title ({title})"
    return 0, f"Job title outside the ICP ({title})"


def profile(person: Person, rules: dict[str, Any]) -> tuple[int | None, list[Reason]]:
    """None (shown as "Not enough data") when there is no company information and no title to go on."""
    if person.employees is None and person.revenue_usd is None and not person.industry and not person.title:
        return None, []
    out: list[Reason] = []
    if person.employees is not None:
        out.append(Reason(f"Company size {person.employees:,} employees", _step(rules["employees"], person.employees)))
    else:
        out.append(Reason("Company size not known", 0))
    if person.revenue_usd is not None:
        out.append(Reason(f"Company revenue about ${person.revenue_usd / 1e6:,.0f}M", _step(rules["revenue_usd"], person.revenue_usd)))
    else:
        out.append(Reason("Company revenue not known", 0))
    ind = _fold(person.industry)
    kind = "core" if any(_fold(w) in ind for w in rules["industry_core"]) and ind else "adjacent" if any(_fold(w) in ind for w in rules["industry_adjacent"]) and ind else None
    out.append(Reason(f"Industry: {kind} target ({person.industry})" if kind else f"Industry not a target ({person.industry or 'not known'})", int(rules["industry_points"].get(kind, 0)) if kind else 0))
    pts, why = title_points(person.title, rules)
    out.append(Reason(why, pts))
    return min(sum(r.points for r in out), int(rules["profile_max"])), out


def _kept(age_days: float, decay: list[list[float]]) -> int:
    for up_to, pct in decay:
        if age_days <= up_to:
            return int(pct)
    return 0


def activity(signals: list[Signal], person: Person, now: datetime, rules: dict[str, Any]) -> tuple[int, list[Reason]]:
    """Positive points fade with age and are capped; deductions do not fade. The same event id counts once."""
    seen: set[tuple[str, str]] = set()
    gain: list[Reason] = []
    loss: list[Reason] = []
    for s in sorted(signals, key=lambda s: s.at, reverse=True):
        base = int(rules["activity"].get(s.kind, 0))
        if not base or (s.kind, s.ident) in seen:
            continue
        seen.add((s.kind, s.ident))
        age = max((now - s.at).total_seconds() / 86400, 0)
        if base < 0:
            loss.append(Reason(s.label or s.kind.replace("_", " "), base))
            continue
        pct = _kept(age, rules["decay"])
        kept = round(base * pct / 100)
        when = "today" if age < 1 else f"{int(age)} days ago"
        gain.append(Reason(f"{s.label or s.kind.replace('_', ' ')} ({when}, {pct}% kept)", kept))
    domain = (person.email or "").rpartition("@")[2].lower()
    if domain and domain in rules["personal_domains"]:
        loss.append(Reason("Personal email address", int(rules["activity"]["personal_email"])))
    positive = min(sum(r.points for r in gain), int(rules["activity_cap"]))
    total = max(positive + sum(r.points for r in loss), int(rules["activity_floor"]))
    return total, [*gain, *loss]


def band_of(prof: int | None, act: int, rules: dict[str, Any], disqualified: bool) -> str:
    """From the top: disqualified, Hot, Ready for SDR, P1 nurture, P2 low priority."""
    if disqualified:
        return OUT
    p = prof or 0
    if p >= rules["hot"]["profile"] and act >= rules["hot"]["activity"]:
        return HOT
    ready = rules["ready"]
    if p >= ready["profile"] and act >= ready["activity"] and p + act >= ready["combined"]:
        return READY
    return NURTURE if p >= rules["nurture_profile"] else LOW


def disqualified_for(person: Person, rules: dict[str, Any]) -> str | None:
    """Why this person leaves scoring and routing (a student, a competitor, one already marked Not a fit), or None."""
    if person.not_a_fit:
        return person.not_a_fit
    if person.competitor:
        return "Competitor"
    t = _fold(person.title)
    hit = next((w for w in rules["not_a_fit_words"] if re.search(rf"\b{re.escape(_fold(w))}\b", t)), None) if t else None
    return f"Not a fit by job title ({person.title})" if hit else None


def score(person: Person, signals: list[Signal], now: datetime, rules: dict[str, Any]) -> Scored:
    prof, p_reasons = profile(person, rules)
    act, a_reasons = activity(signals, person, now, rules)
    why = disqualified_for(person, rules)
    return Scored(prof, act, None if prof is None else prof + act, band_of(prof, act, rules, why is not None), p_reasons, a_reasons, why)
