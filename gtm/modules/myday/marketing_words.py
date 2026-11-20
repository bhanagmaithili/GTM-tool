"""The words of the Marketing My day rows: a verb-first title and a one-line reason for each KIND of item, and the place a row opens.

Everything here is a pure function of the item's kind (and a few facts the read model already has); nothing is free text from a person, and nothing is read or written.
``what_of`` names the kind, ``task_words`` / ``piece_words`` give (title, reason), ``place_of`` the in-app path a row opens when it is not the default (the task drawer or the piece).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from gtm.modules.content import checker_words

SEQUENCES_PAGE = "/marketing/sequences"
SYNC_SETTINGS = "/settings/integrations"
_THEME_TITLE = re.compile(r"^Give the theme for (.+?)(?: \(\d{4}-\d{2}-\d{2}\))?$")
_SYNC_TITLE = re.compile(r"^(.+?) sync failed(?: for (.+))?$")
_APPROVE_SEQUENCES = re.compile(r"^\s*Approve the \d+ content sequences?\b", re.I)
_DECIDE_TITLE = re.compile(r"^\s*(decide|decision)\b[\s:]*", re.I)
PIECE_KINDS = {"post": "Post", "blog": "Blog", "blog_post": "Blog", "article": "Article", "newsletter": "Newsletter", "case_study": "Case study", "comparison_page": "Comparison page", "review_site": "Review site", "linkedin_post": "LinkedIn post"}


def short_date(day: date | datetime | None) -> str:
    return f"{day.day} {day:%b}" if day else ""


def decision_of(payload: Any) -> dict | None:
    """The decision an agent asked for: action_payload.decision = {question, options[], place?: {url, label}}. Nothing else counts as the payload."""
    found = payload.get("decision") if isinstance(payload, dict) else None
    return found if isinstance(found, dict) and isinstance(found.get("options"), list) and found["options"] else None


def is_decision_row(title: str, system_key: str | None, payload: Any) -> bool:
    """A decision task: it carries the payload, or (the existing ones, made by hand with no payload) it is called one: 'Decide ...', 'Decision: ...', or a decision: system key."""
    return decision_of(payload) is not None or bool(_DECIDE_TITLE.match(title or "")) or (system_key or "").startswith("decision:")


def what_of(kind: str, title: str, source: str | None, system_key: str | None, payload: Any, step_kind: str | None) -> str:
    """The item's kind for its words: theme, draft_by_hand, step, sequences_approval, sync_failed, decision, measure, staged_page, audit_finding, lead, backlog_todo, event, task."""
    if kind == "content_step" and step_kind == "theme_request":
        return "theme"
    if kind == "content_step" and step_kind == "agent":
        return "draft_by_hand"
    if kind == "content_step":
        return "step"
    if source in ("tool_sync", "google_sync") or (system_key or "").startswith(("tool_sync_failed:", "google_sync_failed")):
        return "sync_failed"
    if _APPROVE_SEQUENCES.match(title or ""):
        return "sequences_approval"
    if kind in ("measure", "staged_page", "audit_finding", "lead", "backlog_todo"):
        return kind
    if kind in ("event_item", "event_logistics", "event_task"):
        return "event"
    return "decision" if is_decision_row(title, system_key, payload) else "task"


def place_of(what: str) -> str | None:
    """Where the work is done, when that is not the task drawer: the sequences page, the sync settings. Theme and decision rows open the task drawer (the default)."""
    return {"sequences_approval": SEQUENCES_PAGE, "sync_failed": SYNC_SETTINGS}.get(what)


def _late(days_late: int) -> str:
    return f"{days_late} {'day' if days_late == 1 else 'days'} late. " if days_late > 0 else ""


ABM_SETUP = ("Name the play for this account", "Draft the account page", "Check three persona contacts are on the account", "Check the account is on the ad list")  # marketing_abm.service.SETUP_TASKS
_LINE = re.compile(r"\S")
MEANINGFUL = 12  # a description shorter than this ("fyi", "todo") says nothing


def purpose_of(title: str, *, source: str | None, entity_type: str | None, description: str | None, done_when: str | None) -> str | None:
    """What a hand-made or module-made task is FOR, in one plain sentence, from what the task itself carries; None when it carries nothing meaningful (the row then has no second line).
    Never who created it and never a date: neither is a reason. Mapped: source expansion / community, the four ABM setup tasks (title), 'Done when' text, the task's own description.
    Not mapped (no second line unless the task has a description or 'Done when'): everything else, including manual tasks, briefs and plan items with nothing written on them."""
    if source == "expansion":
        return "A customer reached a moment worth growing. Accepting or declining the play decides whether Marketing starts it."
    if source == "community":
        return "A community thread waits for a reply. Answering it, or closing the card, finishes this."
    if entity_type == "company" and any(title.startswith(f"{t}:") for t in ABM_SETUP):
        return "Part of setting up this Tier 1 account. The account is not fully set up until it is done."
    said = plain_text(_one_line(done_when, 140)) if (done_when or "").strip() else None
    if said:
        return f"Done when: {said}"
    text = plain_text(_one_line(description, 140)) or "" if description else ""
    return text if len(text) >= MEANINGFUL and text.lower() != title.strip().lower() else None


def _one_line(text: str | None, limit: int) -> str:
    first = next((ln.strip() for ln in (text or "").splitlines() if _LINE.search(ln)), "")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


KNOWN_TOKENS = (r"Q\d", r"H\d", r"FY\d*", "GA4", "B2[BC]", "G2", "P[1-3]", "L[1-3]", "S3", "E2E")  # letter+digit words that are NOT spec codes: quarters, halves, fiscal years, GA4, B2B/B2C, the review site G2, priorities, levels, S3, E2E
_ID = rf"(?!(?:{'|'.join(KNOWN_TOKENS)})\b)[A-Z]{{1,3}}-?\d+(?:[.-]\d+)*"  # B1, D1, R5.2, X-11, E47-1, A2-3 (a letter A-Z then digits; never a KNOWN_TOKENS word)
_REF = (
    rf"(?:\b(?:on|in|of|per|under|see|from|for)\s+)?(?:\({_ID}[^)]*\)\s*|(?:\bsections?\s+|§\s*)\d+(?:\.\d+)*|\b{_ID}(?:\s+\d+(?:\.\d+)+)?(?:\s+items?\s+\d+(?:\s*(?:,|and|&)\s*\d+)*)?"
    r"|\bitems?\s+\d+(?:\s*(?:,|and|&)\s*\d+)*)"
)
_CODES = re.compile(_REF)
_RUN = re.compile(rf"(?:\b(?:[Tt]he|[Tt]hese|[Tt]hose)\s+)?\b{_ID}(?:\s*(?:,|&|\band\b|\bto\b|\bthrough\b|[-–])\s*{_ID})+")  # "C1 to C4 and K1": a run of codes; it names a set, so it becomes words, never a hole
_PREP_CODE = re.compile(rf"\b(on|in|of|per|under|see|from|for)\s+{_ID}(?=\s+[a-z])(?!\s+items?\b)")  # "in C1 pack": the code stood for a noun's owner, so "in the pack", not "in pack"
_OBJECT = re.compile(rf"(?<![\w$]){_ID}(?!\s+\d)\s+(?:before|after|and|or|to|for|in|on|of|by|with|until|from|is|are)\b")  # a code that is the thing acted on ("Fix X-11 before launch"): no code-free wording survives
_BROKEN = re.compile(r"\b(?:to|and|or|of|in|on|for|the|a|an)\s*[,.;:]|\b(?:to|and|or)\s+(?:and|or|to)\b|\b(?:to|and|or|of|in|on|for|the|a|an)$|^\W|,\s*,", re.I)
_RAW_SYNC = re.compile(r"^The sync hit an unexpected error", re.I)
_RAW_LOG = re.compile(r"server log|traceback|the log has", re.I)
SYNC_STOPPED = "The sync stopped with an error. Ask an admin to check Settings > Integrations."
STOPPED = "It stopped with an error. Ask an admin to check it."


def _words_for_codes(text: str) -> str:
    """Codes that cannot just be deleted become plain words first: a run of codes -> "the listed items", "in C1 pack" -> "in the pack"."""
    return _PREP_CODE.sub(r"\1 the", _RUN.sub("the listed items", text))


def plain_text(text: str | None, minimum: int = 2) -> str | None:
    """A task's words with the internal codes taken out: spec and section ids (B1 6.1, D1 3.3, R5.2, X-11, E47-1, A2-3, § 4, section 2.1), 'item N' / 'items 1, 2 and 18' references and the preposition in front
    of them ('on', 'in', 'per'...). A raw 'It is in the server log' line becomes an action (the sync words, or a plain 'ask an admin'). None when fewer than ``minimum`` words are left: the row then has no second line."""
    if not text:
        return None
    if _RAW_SYNC.match(text.strip()):
        return SYNC_STOPPED
    if _RAW_LOG.search(text):
        return STOPPED
    out = _CODES.sub(" ", _words_for_codes(text))
    out = re.sub(r"\(\s*\)", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    out = re.sub(r"^[\s,;:&-]+|(?<=,)\s*,", "", out)
    out = re.sub(r"^(?:and|or)\s+", "", out.strip(), flags=re.I)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out if len(re.findall(r"[A-Za-z]{2,}", out)) >= minimum else None


_INTERNAL_LINE = re.compile(r"^\s*(?:Type|Owner \(from the backlog\)|Source)\s*:", re.I)  # the import's bookkeeping lines: they stay on the record, never shown


def plain_details(text: str | None) -> str | None:
    """The task drawer's Details for Marketing: the import's bookkeeping lines (Type, Owner (from the backlog), Source) dropped and the codes taken out of every other line (display only: the record keeps its text).
    None when fewer than two words are left, so the drawer shows nothing rather than an empty block."""
    if not text:
        return None
    lines = [plain_text(line, 1) for line in text.splitlines() if not _INTERNAL_LINE.match(line)]
    out = "\n".join(line for line in lines if line)
    return out if len(re.findall(r"[A-Za-z]{2,}", out)) >= 2 else None


def plain_title(title: str) -> str:
    """A task's title for My day AND its drawer (one function, so the two always match). Codes that stand alone (a tag, a section number: "Plan B1 6.1 review") go; a run of codes becomes "the listed items"; a single
    code after "the" goes ("the C2 illustration"). The ORIGINAL title stays whenever the result would be broken (a hole such as "to and,", a code that was the object, fewer than two words) and wherever the
    codes are not codes: G2, Q4, H1, B2B... (KNOWN_TOKENS), so "(G2, Capterra, Gartner)" is never touched."""
    if not _CODES.search(title) or _OBJECT.search(_RUN.sub("the listed items", title)):
        return title
    out = plain_text(title, 2)
    return out if out and not _BROKEN.search(out) else title


def task_words(what: str, title: str, payload: Any, **more: Any) -> tuple[str, str | None]:
    """(title, reason) of a task row (``_task_words``), with no internal code in either and no raw 'server log' line."""
    said, reason = _task_words(what, title, payload, **more)
    return plain_title(said), plain_text(reason, 1)


def _task_words(what: str, title: str, payload: Any, *, days_late: int, since: date | datetime | None, event: str | None, creator: str | None = None, channel: str | None = None,
               source: str | None = None, entity_type: str | None = None, description: str | None = None, done_when: str | None = None) -> tuple[str, str | None]:
    """(title, reason) of a task row, verb first. A task about nothing in particular keeps the words its author gave it, with its real purpose when it has one (``purpose_of``) and no second line when it has none.
    ``creator`` is kept for callers; it is never used as a reason."""
    waiting = f"Waiting since {short_date(since)}." if since else ""
    if what == "theme":
        m = _THEME_TITLE.match(title)
        return f"Choose the theme: {m.group(1) if m else channel or title}", f"{_late(days_late)}The agent drafts after you choose."
    if what == "draft_by_hand":
        return f"Draft by hand: {title.removeprefix('Draft ')}", "The agent's draft did not come through."
    if what == "sequences_approval":
        return title, f"Drafting starts only after this. {waiting}".strip()
    if what == "sync_failed":
        m = _SYNC_TITLE.match(title)
        return (f"Fix the {m.group(1)} sync" if m else f"Fix: {title}"), (f"It failed for {m.group(2)}. Nothing syncs until it is fixed." if m and m.group(2) else "Nothing syncs until it is fixed.")
    if what == "decision":
        question = (decision_of(payload) or {}).get("question")
        text = str(question) if question else _DECIDE_TITLE.sub("", title).strip() or title
        return f"Decide: {text}", f"Your answer is needed before the work goes on. {waiting}".strip()
    if what == "measure":
        return title, "Record how it did. Measuring starts 14 days after it was posted."
    if what == "staged_page":
        return title, "Staged pages wait for you to deploy them in Framer."
    if what == "audit_finding":
        return f"Fix: {title}", "Found by the website audit."
    if what == "lead":
        return f"Follow up: {title}", "A lead from Marketing's signals."
    if what == "backlog_todo":
        return title, "Accepted ideas wait for your go-ahead before drafting."
    if what == "event":
        return title, f"For {event}." if event else "A London event task."
    if what == "step":
        return title, "A step of your content sequence."
    return title, purpose_of(title, source=source, entity_type=entity_type, description=description, done_when=done_when)


def checker_part(verdict: str | None, rows: list[dict]) -> str | None:
    """The Checker's line (content/checker_words.py, the one wording) for a fail or a flag; nothing for a pass or no verdict (nothing to look at)."""
    return checker_words.line(verdict, rows) if verdict in ("fail", "flag") else None


def piece_words(piece: Any, user_id: Any, *, approver_name: str | None, check_rows: list[dict], theme_waiting: bool = False) -> tuple[str, str]:
    """(title, reason) of a Review & send piece row: Approve it (I am the approver), Fix it (sent back), Finish the draft, Make it live, or wait (in review with someone else).
    ``theme_waiting``: the Sequences page's next step for this empty draft is the theme (content_sequences/piece_next.py), so the row says so instead of "Finish the draft"."""
    status, kind = piece.status, PIECE_KINDS.get(piece.kind or "", (piece.kind or "Piece").replace("_", " ").capitalize())
    if theme_waiting and status in ("draft", "sent_back"):
        return f"Choose the theme: {piece.title}", " · ".join([kind, "Waiting for a theme", f"waiting since {short_date(piece.updated_at)}"])
    if status == "in_review" and piece.approver_id == user_id:
        title, lead = f"Approve: {piece.title}", None
    elif status == "in_review":
        title, lead = f"In review with {approver_name or 'the approver'}: {piece.title}", "Nothing to do now"
    elif status == "sent_back":
        title, lead = f"Fix: {piece.title}", "Sent back"
    elif status == "approved":
        title, lead = f"Make live: {piece.title}", "Approved"
    else:
        title, lead = f"Finish the draft: {piece.title}", "Draft"
    parts = [kind, lead, checker_part(piece.check_verdict, check_rows), f"waiting since {short_date(piece.updated_at)}"]
    return title, " · ".join(p for p in parts if p)
