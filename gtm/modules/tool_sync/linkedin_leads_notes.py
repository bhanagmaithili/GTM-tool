"""The lead forms tool's dry run and last run, in plain words: what was read, from when, how many are new and how many are already in the inbox."""
from __future__ import annotations

from datetime import UTC, datetime

from gtm.modules.intake.linkedin_pull import PullResult
from gtm.modules.tool_sync.pull_window import IS_DRY

TOP = 5


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def describe(result: PullResult, since: datetime, cursor: datetime | None = None) -> list[str]:
    dry = IS_DRY.get()
    start = f"{cursor:%d %b %Y %H:%M} UTC" if cursor else None
    if dry:
        days = max((datetime.now(UTC).date() - since.date()).days, 0)
        notes = [f"This dry run counts responses submitted since {since:%d %b %Y} 00:00 UTC ({_n(days, 'day')} back), only to show what LinkedIn holds."]
        notes.append(f"A real run only imports responses from {start} on; nothing older is ever imported." if start else "No start point is set yet: the first real run sets it to that moment and imports nothing; after that it adds leads from then on.")
    else:
        notes = [f"Read responses submitted since {since:%d %b %Y %H:%M} UTC (the start point {start}, minus one hour of overlap that the response-id check makes safe). Nothing older is ever imported."]
    if not result.on:
        notes.append("Switch off: 'Pull LinkedIn lead form leads' (Lead automation) is off, so a run adds nothing." + (" Turn it on and run again to add leads." if not dry else ""))
        if not result.counted_only:
            return notes
    forms = result.forms
    if not forms:
        return [*notes, "LinkedIn lists no lead forms for this ad account."]
    responses = sum(f.responses for f in forms)
    tests = sum(f.tests for f in forms)
    head = f"{_n(len(forms), 'lead form')} read, {_n(responses, 'response')} in that time"
    new, same, bad = result.added, sum(f.duplicates for f in forms), sum(f.bad for f in forms)
    verb = "would become leads" if dry or result.counted_only else "became leads"
    why: dict[str, int] = {}
    for f in forms:
        for reason, count in f.reasons.items():
            why[reason] = why.get(reason, 0) + count
    refused = f"{bad} refused" + (f" ({'; '.join(f'{r}: {c}' for r, c in why.items())})" if why else "")
    notes.append(f"{head}: {new} {verb}, {same} already in the inbox (including any uploaded from the lead form CSV), {refused}.")
    if result.truncated:
        notes.append("LinkedIn holds more responses than one run reads (the cap per run); the rest are read by the next runs only if they are newer, so use the CSV upload for older ones.")
    if tests:
        notes.append(f"{_n(tests, 'test lead')} (made from Campaign Manager to try a form) skipped.")
    busiest = sorted((f for f in forms if f.responses), key=lambda f: -f.responses)
    if busiest:
        shown = "; ".join(f"{f.form}: {_n(f.responses, 'response')}, {f.added} new, {f.bad} refused" for f in busiest[:TOP])
        notes.append(f"By form: {shown}" + (f"; and {_n(len(busiest) - TOP, 'more form')}" if len(busiest) > TOP else "") + ".")
    if failed := [f for f in forms if f.error]:
        notes.append(f"{_n(len(failed), 'form')} could not be read ({failed[0].form}: {failed[0].error}).")
    return notes
