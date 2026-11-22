"""The exact words a person reads when something is refused, empty or waiting (mock screen 6, final wording: builders may not change them without Reqs). Used verbatim in 409 details, banners and run messages."""
from __future__ import annotations

from datetime import date


def day(value: date) -> str:
    """'12 Dec' as the mock writes it (no leading zero)."""
    return f"{value.day} {value.strftime('%b')}"


# AI answers
NEVER_RAN = 'The monitor has not run yet. It runs on Monday at 06:00, or press "Run the monitor now".'
NO_BEACONTRACK = "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent."
NO_COMPETITORS = "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking."
NOT_NEW_FLOW_GAP = "Not added: this channel is not on the new flow yet. Raghav approves the setup, then the CEO switches it on."
NO_ADDRESS = "Not tracked yet: the live address of this page is missing, so citations cannot be matched. Enter it in Publish."
NOT_CITED_YET = 'Not cited yet after 4 weeks. The page stays in "Answer pages we published" and is checked every week.'

# Technical SEO
AUDITS_OFF = "Audit not run: audits are switched off. A marketing admin turns them on."
OWN_OFF_SITE = "Audit not run: this audit is switched off. A marketing admin turns it on."  # hand C's words (audits_words.AUDIT_OFF)
OWN_OFF_MONITOR = "Monitor not run: this audit is switched off. A marketing admin turns it on."  # NEW wording (screen 6 has no own-switch line for the monitor): to add to the mock
NO_PAGES = "Audit not run: the site map has no pages. Nothing was sent to Studio and nothing was spent."
NO_SEARCH_CONSOLE = "Audit ran without Search Console: pages are not ordered by weight. Connect it in Connections."
NOT_NEW_FLOW_FINDING = 'Not added: this channel is not on the new flow yet. Use "Fix it (make a task)" meanwhile.'
NO_FIX_OWNER = "No task made: the channel has no fix owner. Set one under Audit in the channel setup."


def website_fix_made() -> str:  # NEW wording (screen 6 has no success line for Add to Plan on a finding)
    return "Website fix made: it is a draft piece in Pieces. Nothing was published or sent."


def website_fix_already() -> str:
    return "Already made: this finding has a Website fix. Open it from the row."


NOT_ADDED_IGNORED = "Not added: this gap is ignored. Reopen it first."  # NEW wording (the screen hides the button; the API says it plainly)


def not_ignored_in_plan(slot_date: date) -> str:  # NEW wording
    return f"Not ignored: this gap is already in Plan (slot {day(slot_date)}). Open the slot instead."


def no_answers(week: date) -> str:
    return f"Monitor not run: BeaconTrack returned no answers for the week of {day(week)}. Nothing was spent."


def already_in_plan(slot_date: date) -> str:
    return f"Already in Plan: slot {day(slot_date)}."


def needs_input(what: str) -> str:
    return f"Needs input: {what}. The preflight shows what was sent. No paid run was made."


def no_answer_in_time() -> str:
    return "The audit did not finish: no answer from Studio after 30 minutes. It will try again on the next run."


def no_findings(pages: int, on: date) -> str:
    return f"No findings: {pages} pages checked on {day(on)}, nothing wrong."


def hidden(count: int, threshold: str) -> str:
    return f'{count} {"low " if threshold == "medium" else ""}finding{"s are" if count != 1 else " is"} hidden by "Show findings at least: {threshold.capitalize()}".'


def fixed_check(on: date) -> str:
    return f"Fixed on {day(on)}: please check."


def still_there(seen: date, closed: date, name: str) -> str:
    return f"Still there on {day(seen)}, although the task was closed on {day(closed)}. The task was reopened for {name}."
