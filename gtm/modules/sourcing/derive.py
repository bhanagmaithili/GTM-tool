"""Working out the filter columns from a research object (spec 18.4 and 19).

Studio's money, dates and durations are written for people ("£40M", "Aug 2024", "6-9 months"), so what can't be read is
left empty rather than guessed: an account with no readable figure simply doesn't match a "revenue over" filter, and the
evidence panel still shows what Studio wrote.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import and_, case, or_

from gtm.modules.sourcing.models import SourcingAccountRecord

POSITIVE_SIGNALS = ("ps_impl_hiring", "leadership_org_moves", "pr_funding_expansion", "events_thought_leadership", "reviews_case_studies")
NEGATIVE_SIGNALS = ("internal_ai_overlap", "ma_ipo_constraints", "ps_cs_contraction", "build_vs_buy", "ai_acquisition_for_impl")
DEFAULT_RATES: dict[str, float] = {"GBP": 1.27, "EUR": 1.08, "INR": 0.012}
OWNERSHIPS = ("public", "PE-backed", "VC-backed", "subsidiary", "private")

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"thousand|million|billion|crore|lakh|lac|mn|bn|cr|k|m|b"
_AMOUNT = re.compile(rf"({_NUMBER})\s*(?:(?:-|–|—|to)\s*({_NUMBER})\s*)?({_UNIT})?\b", re.IGNORECASE)
_SCALES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "cr": 1e7, "crore": 1e7, "lakh": 1e5, "lac": 1e5}
_YEAR_MONTH = re.compile(r"\b((?:19|20)\d\d)(?:-(\d{1,2}))?(?:-(\d{1,2}))?\b")
_MONTHS = {name: index + 1 for index, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "thirty": 30}
_CYCLE_AMOUNT = rf"\d+(?:\.\d+)?|{'|'.join(_NUMBER_WORDS)}"
_CYCLE = re.compile(rf"\b({_CYCLE_AMOUNT})\s*(?:(?:-?\s*to\s*-?|-|–|—)\s*({_CYCLE_AMOUNT})\s*)?\+?[\s-]*(years?|yrs?|months?|mos?|weeks?|wks?|days?)\b", re.IGNORECASE)
_CYCLE_MONTHS = {"y": 12.0, "m": 1.0, "w": 12.0 / 52.0, "d": 12.0 / 365.0}
_NO_OWNERSHIP = frozenset({"unknown", "n/a", "none"})
# Who to believe first: what the company itself reported, over a third party's estimate.
_AUTHORITATIVE = ("filing", "10-k", "10k", "s-1", "annual report", "press", "investor", "earnings", "company")


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    cleaned = str(value).strip() if value is not None and not isinstance(value, (dict, list)) else ""
    return cleaned or None


def _rate(text: str, rates: dict[str, float]) -> float | None:
    if "£" in text or "gbp" in text:
        return rates.get("GBP")
    if "€" in text or "eur" in text:
        return rates.get("EUR")
    if "₹" in text or "inr" in text or re.search(r"\brs\.?\b", text):
        return rates.get("INR")
    return 1.0


def money_usd(value: Any, rates: dict[str, float]) -> float | None:
    """A written amount in US dollars. A range counts as its lower end, so a filter never overstates it."""
    text = str(value or "").lower()
    rate = _rate(text, rates)
    if rate is None:
        return None
    matches = list(_AMOUNT.finditer(text))
    if not matches:
        return None
    # A figure with a unit beats a bare number, which may be a year ("2024 revenue $10M").
    chosen = next((match for match in matches if match.group(3)), None)
    if chosen is None:
        chosen = next((match for match in matches if text[max(0, match.start() - 1)] in "$£€₹ " and not _YEAR_MONTH.fullmatch(match.group(1).replace(",", ""))), None)
    if chosen is None:
        return None
    amount = float(chosen.group(1).replace(",", ""))
    scale = _SCALES.get((chosen.group(3) or "").lower(), 1.0)
    return round(amount * scale * rate, 2)


def _period(value: Any) -> tuple[int, int]:
    """(year, month) in a date-like text, or (0, 0). Used to find the newest figure."""
    text = str(value or "").lower()
    found = _YEAR_MONTH.search(text)
    if not found:
        return (0, 0)
    month = int(found.group(2)) if found.group(2) else next((number for name, number in _MONTHS.items() if name in text), 0)
    return (int(found.group(1)), month if 1 <= month <= 12 else 0)


def _authority(source_name: Any, metric: Any = None) -> int:
    name = str(source_name or "").lower()
    if "estimat" in str(metric or "").lower():
        return 1
    return 0 if any(mark in name for mark in _AUTHORITATIVE) else 1


def best_revenue(metrics: Any, rates: dict[str, float]) -> dict[str, Any] | None:
    """The figure to believe: the company's own over estimates, then the newest, of those we can read."""
    readable = [
        (metric, usd) for metric in _list(metrics) if isinstance(metric, dict) and (usd := money_usd(metric.get("value"), rates)) is not None
    ]  # fmt: skip
    if not readable:
        return None

    def rank(entry: tuple[dict[str, Any], float]) -> tuple[int, int, int]:
        metric = entry[0]
        year, month = max(_period(metric.get("as_of")), _period(metric.get("period")))
        return (_authority(metric.get("source_name"), metric.get("metric")), -year, -month)

    metric, usd = min(readable, key=rank)
    return {"usd": usd, "value": _text(metric.get("value")), "source": _text(metric.get("source_name"))}


MONEY_BAR_USD = 50_000_000
REVENUE_BAND, FUNDING_BAND, BELOW_BAND = "Revenue ≥ $50M", "Funding ≥ $50M", "Below M1 bar"
_CHECKED_BANDS = (REVENUE_BAND, FUNDING_BAND, BELOW_BAND)  # another motion's own bar ("ARR ≥ $20M") is left as the agent gave it
_SOURCES_DISAGREE = 0.25


def money_band(revenue_usd: Any, funding_usd: Any, told: str | None) -> str | None:
    """The band the numbers on the row put it in. With no numbers there's nothing to check the agent's word against."""
    if told is not None and told not in _CHECKED_BANDS:
        return told
    if revenue_usd is not None and float(revenue_usd) >= MONEY_BAR_USD:
        return REVENUE_BAND
    if funding_usd is not None and float(funding_usd) >= MONEY_BAR_USD:
        return FUNDING_BAND
    return BELOW_BAND if revenue_usd is not None or funding_usd is not None else told


def money_band_column(a: Any) -> Any:
    """``money_band`` for the queue's filter and its list of choices, so they say what the rows say."""
    return case(
        (and_(a.money_band.is_not(None), a.money_band.not_in(_CHECKED_BANDS)), a.money_band),
        (a.revenue_best_usd >= MONEY_BAR_USD, REVENUE_BAND),
        (a.funding_total_usd >= MONEY_BAR_USD, FUNDING_BAND),
        (or_(a.revenue_best_usd.is_not(None), a.funding_total_usd.is_not(None)), BELOW_BAND),
        else_=a.money_band,
    )


def sources_disagree(metrics: Any) -> bool:
    """Two sources more than a quarter apart, among the figures already in dollars: the reviewer should know it's a judgment."""
    figures = [usd for metric in _list(metrics) if isinstance(metric, dict) and (usd := money_usd(metric.get("value"), {})) is not None]
    return len(figures) > 1 and max(figures) > 0 and (max(figures) - min(figures)) / max(figures) > _SOURCES_DISAGREE


def round_date(value: Any) -> date | None:
    year, month = _period(value)
    if not year:
        return None
    found = _YEAR_MONTH.search(str(value))
    day = int(found.group(3)) if found and found.group(3) else 1
    try:
        return date(year, month or 1, day)
    except ValueError:
        return date(year, month or 1, 1)


def cycle_months(summary: Any) -> float | None:
    """The longest duration a summary mentions, in months, written in figures or words."""
    longest = None
    for found in _CYCLE.finditer(str(summary or "")):
        said = (found.group(2) or found.group(1)).lower()
        months = float(_NUMBER_WORDS.get(said, said)) * _CYCLE_MONTHS[found.group(3)[0].lower()]
        longest = months if longest is None else max(longest, months)
    return round(longest, 1) if longest is not None else None


def normalize_ownership(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    if not text or text in _NO_OWNERSHIP:
        return None
    if re.search(r"\bpe\b|private equity|pe-backed", text):
        return "PE-backed"
    if re.search(r"\bvc\b|venture|vc-backed", text):
        return "VC-backed"
    if "subsidiar" in text or "acquired" in text or "parent" in text:
        return "subsidiary"
    if "public" in text or "listed" in text or "nyse" in text or "nasdaq" in text:
        return "public"
    if "private" in text or "founder" in text or "bootstrap" in text:
        return "private"
    return str(value).strip()


def _employees(value: Any) -> str | None:
    if isinstance(value, list):
        entries = [entry for entry in value if isinstance(entry, dict) and entry.get("value")]
        if not entries:
            return None
        best = min(entries, key=lambda entry: (_authority(entry.get("source_name")), tuple(-part for part in _period(entry.get("as_of")))))
        return _text(best.get("value"))
    return _text(value)


def signal_lists(research: dict[str, Any], key: str, names: tuple[str, ...]) -> dict[str, list[Any]]:
    found = _dict(research.get(key))
    return {name: _list(found.get(name)) for name in names}


def apply(row: SourcingAccountRecord, research: dict[str, Any], rates: dict[str, float]) -> None:
    """Fill the row's filter columns. An older result without these keys falls back to its old fields, or leaves them empty."""
    funding, last_round = _dict(research.get("funding")), _dict(_dict(research.get("funding")).get("last_round"))
    revenue = best_revenue(research.get("revenue_metrics"), rates)
    negative = signal_lists(research, "negative_signals", NEGATIVE_SIGNALS)
    positive = signal_lists(research, "positive_signals", POSITIVE_SIGNALS)
    metrics = [metric for metric in _list(research.get("revenue_metrics")) if isinstance(metric, dict)]
    row.category, row.region, row.core_sor = _text(research.get("category")), _text(research.get("region")), _text(research.get("core_sor"))
    row.hq = _text(research.get("hq")) or _text(research.get("hq_country"))
    row.fit_type = _text(research.get("fit_type")) or _text(research.get("fit"))
    row.money_band = _text(research.get("money_band")) or _text(research.get("money"))
    row.money_bar_met = research.get("money_bar_met") if isinstance(research.get("money_bar_met"), bool) else None
    row.revenue_best_usd = revenue["usd"] if revenue else None
    row.revenue_best_value = revenue["value"] if revenue else None
    row.revenue_best_source = revenue["source"] if revenue else None
    row.revenue_source_count = len({str(metric.get("source_name") or "").strip().lower() for metric in metrics if metric.get("source_name")})
    row.ownership, row.owner_or_investors = normalize_ownership(funding.get("ownership")), _text(funding.get("owner_or_investors"))
    row.funding_total_usd = money_usd(funding.get("total_raised"), rates)
    row.last_round_type, row.last_round_date = _text(last_round.get("type")), round_date(last_round.get("date"))
    row.employees_best = _employees(research.get("employees"))
    row.impl_cycle_max_months = cycle_months(_dict(research.get("implementation_cycle")).get("summary"))
    row.negative_signal_types = [name for name, items in negative.items() if items]
    row.has_negative_signal = bool(row.negative_signal_types)
    row.has_ps_hiring = bool(positive["ps_impl_hiring"])
