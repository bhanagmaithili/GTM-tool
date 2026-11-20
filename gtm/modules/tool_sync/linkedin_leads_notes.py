"""The lead forms tool's dry run and last run, in plain words: what was read, from when, how many are new and how many are already in the inbox."""
from __future__ import annotations

from datetime import UTC, datetime

from gtm.modules.intake.linkedin_pull import PullResult
from gtm.modules.tool_sync.pull_window import IS_DRY

TOP = 5


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def describe(result: PullResult, since: datetime) -> list[str]:
    dry = IS_DRY.get()
    days = max((datetime.now(UTC).date() - since.date()).days, 0)
    notes = [f"Looks at responses submitted since {since:%d %b %Y} 00:00 UTC ({_n(days, 'day')} before today). A run never looks further back than the day before it runs, so older responses and tests are never imported."]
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
    if result.counted_only:
        notes.append(f"{head}. This is a count only: with the switch off, nothing is compared with the inbox.")
    else:
        new, same, bad = result.added, sum(f.duplicates for f in forms), sum(f.bad for f in forms)
        verb = "would be added" if dry else "added"
        notes.append(f"{head}: {new} new ({verb} as leads), {same} already in the inbox (including any uploaded from the lead form CSV)" + (f", {bad} could not be used" if bad else "") + ".")
    if tests:
        notes.append(f"{_n(tests, 'test lead')} (made from Campaign Manager to try a form) skipped.")
    busiest = sorted((f for f in forms if f.responses), key=lambda f: -f.responses)
    if busiest:
        shown = "; ".join(f"{f.form}: {_n(f.responses, 'response')}" + ("" if result.counted_only else f", {f.added} new") for f in busiest[:TOP])
        notes.append(f"By form: {shown}" + (f"; and {_n(len(busiest) - TOP, 'more form')}" if len(busiest) > TOP else "") + ".")
    if failed := [f for f in forms if f.error]:
        notes.append(f"{_n(len(failed), 'form')} could not be read ({failed[0].form}: {failed[0].error}).")
    return notes
