"""The exact words a person sees when an audit run is refused, empty or waiting (the approved mock, screen 6, Technical SEO table; builders may not change them without Reqs) and what to do about each.

A refusal is stored on the run (``run.output["refusal"] = {code, text, what_to_do}``) and ``describe(run)`` returns it for the API, so the audit screen, the Runs table and the Control panel all show the same line. Nothing here sends, writes or spends.
"""
from __future__ import annotations

from typing import Any

OFF = ("off", "Audit not run: audits are switched off. A marketing admin turns them on.", "A marketing admin switches audits on.")
AUDIT_OFF = ("audit_off", "Audit not run: this audit is switched off. A marketing admin turns it on.", "A marketing admin switches this audit on.")  # same words as OFF with "this audit": the mock names only the whole-site switch
NO_PAGES = ("no_pages", "Audit not run: the site map has no pages. Nothing was sent to Studio and nothing was spent.", "Load the site map (Connections).")
NO_SEARCH_CONSOLE = ("no_search_console", "Audit ran without Search Console: pages are not ordered by weight. Connect it in Connections.", "Connect it (admin).")  # a warning: the run still goes
NO_FACTS = ("no_facts", "Approved facts are empty: every number on a page will be reported as an unsourced claim.", "Add approved facts (Client facts).")  # a warning: the run still goes
NO_ANSWER = ("no_answer", "The audit did not finish: no answer from Studio after 30 minutes. It will try again on the next run.", "Run now, or wait.")
NO_OWNER = ("no_owner", "No task made: the channel has no fix owner. Set one under Audit in the channel setup.", "Set the fix owner.")
BUSY = ("running", "This audit is already running.", "Wait for it to finish.")
LABELS = {"pages": "the pages", "site_default_meta": "the site default meta description", "naming_rules": "naming rules", "approved_facts": "approved facts", "known_urls": "known URLs", "max_link_checks": "the link-check limit"}


def needs_input(missing: list[str]) -> tuple[str, str, str]:
    """'Needs input: naming rules were not provided. The preflight shows what was sent. No paid run was made.' (several: 'the pages and naming rules were not provided')."""
    names = [LABELS.get(m, m) for m in missing]
    what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    verb = "was" if len(names) == 1 and not what.endswith("s") else "were"
    return ("needs_input", f"Needs input: {what} {verb} not provided. The preflight shows what was sent. No paid run was made.", "Nothing for you to do: the builder looks at the preflight.")


def hidden(count: int, level: str) -> str:
    """'2 low findings are hidden by "Show findings at least: Medium".' The count is of findings below the chosen level, whichever level each one has."""
    return f'{count} finding{"" if count == 1 else "s"} {"is" if count == 1 else "are"} hidden by "Show findings at least: {level.capitalize()}".'


def no_findings(pages: int, on: str) -> str:
    return f"No findings: {pages} pages checked on {on}, nothing wrong."


def refusal(word: tuple[str, str, str]) -> dict[str, str]:
    return {"code": word[0], "text": word[1], "what_to_do": word[2]}


def describe(run: Any) -> dict[str, Any]:
    """What the person is told about one run: ``{code, text, what_to_do}`` when it was refused, waiting or failed in a known way, else None. Read from the run (never recomputed), so it stays what was shown at the time."""
    out = run.output if isinstance(getattr(run, "output", None), dict) else {}
    said = out.get("refusal")
    return dict(said) if isinstance(said, dict) and said.get("text") else None
