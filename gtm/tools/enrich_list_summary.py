"""The text a dry run of enrich_listed_contacts prints about a plan: batches, Studio's and Apollo's worst cases, who is not asked and why."""
from __future__ import annotations

from typing import Any

from gtm.modules.enrichment import providers


def chunks(rows: list[Any], size: int) -> list[list[Any]]:
    """The people to ask, grouped by account and cut into batches of about ``size``."""
    asked = sorted((row for row in rows if row.verdict == "asked"), key=lambda row: (str(row.company_id), row.name))
    return [asked[start : start + size] for start in range(0, len(asked), size)]


def summary(rows: list[Any], size: int, settings: Any) -> list[str]:
    asked = [row for row in rows if row.verdict == "asked"]
    batches_ = chunks(rows, size)
    records = sum(row.records for row in asked)
    return [
        f"{len(rows)} people in the list; {len(asked)} would be asked, {len(rows) - len(asked)} not.",
        f"Studio (MoltSets): up to {records} records in {len(batches_)} batches of {size}; the hourly limit is {settings.records_per_hour}, so about {max(1, round(records / max(1, settings.records_per_hour) * 60))} minutes of limit.",
        f"Apollo: worst case {sum(row.credits for row in asked)} credits (1 an email, 5 a phone, LinkedIn 0), only for what Studio leaves blank and only after the identity check.",
        "By field asked: " + ", ".join(f"{name} {sum(1 for row in asked if name in row.wanted)}" for name in ("phone", "linkedin_url", "email")),
        _below_line(rows),
        f"Phones: {sum(1 for row in asked if 'phone' in row.studio)} go to MoltSets first and {sum(1 for row in asked if 'phone' in row.wanted and 'phone' not in row.studio)} to Apollo alone (MoltSets tokens above the floor, or not served right now); Apollo covers whatever MoltSets leaves blank, so its worst case is for every phone.",
        f"Phone below Director, listed by Rakesh (--phone-for-listed): {sum(1 for row in asked if row.phone_listed)} people, worst case {sum(providers.CREDITS['phone'] for row in asked if row.phone_listed)} Apollo credits (included above).",
        f"Apollo already answered within 30 days (not asked again): {sum(1 for row in rows if row.recent)} people, {sum(len(row.recent) for row in rows)} fields; {sum(1 for row in rows if row.verdict.endswith('within 30 days'))} of them have nothing left to ask.",
        "Not asked: " + (", ".join(f"{count} {why}" for why, count in _counts(row.verdict for row in rows if row.verdict != "asked").items()) or "nobody"),
    ]


def _below_line(rows: list[Any]) -> str:
    left = sum(1 for row in rows if row.note.startswith("phone needed by the step"))
    if not left:
        return "Phone steps below Director: none are left out."
    return f"Phone steps below Director and above, NOT asked: {left} people. They stay without a phone and their call step is untouched until Rakesh decides (a rep's Re-enrich click does ask); --phone-for-listed asks for them."


def _counts(values: Any) -> dict[str, int]:
    found: dict[str, int] = {}
    for value in values:
        found[value] = found.get(value, 0) + 1
    return found
