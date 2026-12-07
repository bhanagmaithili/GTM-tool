"""The v0 lead scoring rules (Raghav's scoring document, 27-29 Nov 2026) as one plain dict, so a person can change a value without code (the rules live in the Marketing settings map under ``KEY``; whatever is not saved falls back to these).

Every number is a starting point to tune after the first 90 days of data. Nothing here sends anything: scoring only sets a band.
"""
from __future__ import annotations

from typing import Any

KEY = "lead_scoring_rules"  # in the Marketing settings map: the saved changes only, merged over DEFAULTS
DEFAULTS: dict[str, Any] = {
    "employees": [[1000, 25], [500, 20], [200, 15], [50, 8], [0, 0]],  # [at least, points]
    "revenue_usd": [[500_000_000, 20], [100_000_000, 16], [25_000_000, 12], [5_000_000, 6], [0, 0]],
    "industry_core": ["saas", "software", "cloud", "enterprise software"],
    "industry_adjacent": ["information technology", "it services", "technology", "internet", "fintech", "hr tech", "professional services"],
    "industry_points": {"core": 10, "adjacent": 5},
    "title_tiers": {
        "p0": {"points": 40, "words": ["chief customer officer", "chief services officer", "vp professional services", "vp implementation", "vp client delivery", "head of implementation", "vice president professional services", "vice president implementation", "vice president client delivery"]},
        "p1": {"points": 25, "words": ["director of professional services", "director of implementation", "director of customer success", "head of delivery operations", "director professional services", "director implementation", "director customer success"]},
        "p2": {"points": 10, "words": ["revops", "revenue operations", "business operations", "transformation", "enterprise applications", "program management", "program manager", "it manager", "head of it", "director of it"]},
    },
    "seniority_bonus": {"chief": 5, "vp": 5, "vice president": 5, "head": 4, "director": 3, "senior": 1},  # 0 to 5 inside a tier; never earns title points alone
    "not_a_fit_words": ["student", "intern", "job seeker", "seeking opportunities", "consultant", "agency", "freelance", "vendor"],
    "personal_domains": ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "proton.me", "protonmail.com", "aol.com"],
    "profile_max": 100,
    "activity": {"demo_request": 50, "contact_sales": 50, "content_download": 20, "event": 25, "partnership": 0, "other": 0, "unsubscribe": -50, "personal_email": -10,
                 "email_open": 5, "email_click": 5, "email_reply": 25, "meeting_request": 40, "not_interested": -50, "page_visit": 2, "pricing_page": 10, "case_study_page": 5},  # opens, clicks, replies and visits come from the activity the CRM logs (Brevo, Gmail replies, the website)
    "activity_cap": 100,
    "activity_floor": -100,
    "decay": [[7, 100], [30, 75], [60, 50], [90, 25]],  # [up to this many days old, % kept]; older than the last is 0
    "hot": {"profile": 70, "activity": 40},
    "ready": {"profile": 50, "activity": 40, "combined": 100},
    "nurture_profile": 50,
}


META_KEY = "lead_scoring_rules_meta"  # who saved the rules last, and when (kept beside the rules, never read as one)


class RulesError(ValueError):
    """A rule value that cannot be used; the message says which one, in plain words."""


def _table(name: str, value: Any, *, top: float | None = None) -> list[list[float]]:
    if not isinstance(value, list) or not value:
        raise RulesError(f"{name}: add at least one row.")
    rows: list[list[float]] = []
    for row in value:
        if not isinstance(row, list) or len(row) != 2 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in row):
            raise RulesError(f"{name}: every row is two numbers.")
        if row[0] < 0 or row[1] < 0 or (top is not None and row[1] > top):
            raise RulesError(f"{name}: numbers can't be negative" + (f" or above {top:g}." if top is not None else "."))
        rows.append([row[0], row[1]])
    return rows


def _words(name: str, value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(w, str) for w in value):
        raise RulesError(f"{name}: a list of words.")
    return list(dict.fromkeys(" ".join(w.split()).lower() for w in value if w and w.strip()))


def _int_map(name: str, value: Any, keys: tuple[str, ...], low: int, high: int) -> dict[str, int]:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise RulesError(f"{name}: needs exactly {', '.join(keys)}.")
    out: dict[str, int] = {}
    for k in keys:
        v = value[k]
        if not isinstance(v, int) or isinstance(v, bool) or not low <= v <= high:
            raise RulesError(f"{name} / {k}: a whole number from {low} to {high}.")
        out[k] = v
    return out


def validate(rules: dict[str, Any]) -> dict[str, Any]:
    """The rules checked and cleaned: only known keys, each of the right shape and in a sensible range. Raises RulesError naming the first rule that cannot be used."""
    out: dict[str, Any] = {}
    for key, value in rules.items():
        if key not in DEFAULTS:
            raise RulesError(f"{key}: not a scoring rule.")
        if key == "employees":
            out[key] = sorted(_table("Company size", value), key=lambda r: -r[0])
        elif key == "revenue_usd":
            out[key] = sorted(_table("Company revenue", value), key=lambda r: -r[0])
        elif key == "decay":
            out[key] = sorted(_table("Decay", value, top=100), key=lambda r: r[0])
        elif key in ("industry_core", "industry_adjacent", "not_a_fit_words", "personal_domains"):
            out[key] = _words(key.replace("_", " "), value)
        elif key == "industry_points":
            out[key] = _int_map("Industry points", value, ("core", "adjacent"), 0, 100)
        elif key == "seniority_bonus":
            if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 5 for k, v in value.items()):
                raise RulesError("Seniority bonus: each word gets 0 to 5 points.")
            out[key] = {" ".join(k.split()).lower(): v for k, v in value.items() if k.strip()}
        elif key == "title_tiers":
            if not isinstance(value, dict) or set(value) != {"p0", "p1", "p2"}:
                raise RulesError("Title tiers: needs p0, p1 and p2.")
            tiers = {}
            for name, tier in value.items():
                if not isinstance(tier, dict) or not isinstance(tier.get("points"), int) or isinstance(tier.get("points"), bool) or not 0 <= tier["points"] <= 100:
                    raise RulesError(f"Title tier {name}: points are a whole number from 0 to 100.")
                tiers[name] = {"points": tier["points"], "words": _words(f"Title tier {name} words", tier.get("words"))}
            out[key] = tiers
        elif key == "activity":
            if not isinstance(value, dict) or set(value) != set(DEFAULTS["activity"]) or not all(isinstance(v, int) and not isinstance(v, bool) and -100 <= v <= 100 for v in value.values()):
                raise RulesError("Activity points: every kind needs a whole number from -100 to 100.")
            out[key] = dict(value)
        elif key in ("profile_max", "activity_cap"):
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 500:
                raise RulesError(f"{key.replace('_', ' ')}: a whole number from 1 to 500.")
            out[key] = value
        elif key == "activity_floor":
            if not isinstance(value, int) or isinstance(value, bool) or not -500 <= value <= 0:
                raise RulesError("Activity floor: a whole number from -500 to 0.")
            out[key] = value
        elif key == "hot":
            out[key] = _int_map("Hot", value, ("profile", "activity"), 0, 500)
        elif key == "ready":
            out[key] = _int_map("Ready for SDR", value, ("profile", "activity", "combined"), 0, 1000)
        elif key == "nurture_profile":
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 500:
                raise RulesError("Nurture: a whole number from 0 to 500.")
            out[key] = value
    return out


def merged(saved: dict[str, Any] | None) -> dict[str, Any]:
    """The rules in force: the defaults with any saved top-level change on top. A saved value of the wrong kind is ignored, never trusted."""
    out = dict(DEFAULTS)
    for k, v in (saved or {}).items():
        if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
            out[k] = v
    return out
