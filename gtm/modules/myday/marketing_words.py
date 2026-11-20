"""The words of the Marketing My day rows: a verb-first title and a one-line reason for each KIND of item, and the place a row opens.

Everything here is a pure function of the item's kind (and a few facts the read model already has); nothing is free text from a person, and nothing is read or written.
``what_of`` names the kind, ``task_words`` / ``piece_words`` give (title, reason), ``place_of`` the in-app path a row opens when it is not the default (the task drawer or the piece).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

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
    if source == "tool_sync" or (system_key or "").startswith("tool_sync_failed:"):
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


def task_words(what: str, title: str, payload: Any, *, days_late: int, since: date | datetime | None, event: str | None, creator: str | None, channel: str | None = None) -> tuple[str, str]:
    """(title, reason) of a task row, verb first. A task about nothing in particular keeps the words its author gave it and says who added it."""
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
    return title, f"Added by {creator} on {short_date(since)}." if creator and since else f"Added on {short_date(since)}." if since else "A task on your list."


def checker_part(verdict: str | None, rows: list[dict]) -> str | None:
    """'Checker failed 2 of 12' / 'Checker flagged 1 of 12' from the Checker's own per-check answer; nothing for a pass or no verdict."""
    if verdict not in ("fail", "flag"):
        return None
    bad = sum(1 for r in rows if r.get("result") == ("fail" if verdict == "fail" else "warn"))
    word = "failed" if verdict == "fail" else "flagged"
    return f"Checker {word} {bad} of {len(rows)}" if rows and bad else f"Checker {word}"


def piece_words(piece: Any, user_id: Any, *, approver_name: str | None, check_rows: list[dict]) -> tuple[str, str]:
    """(title, reason) of a Review & send piece row: Approve it (I am the approver), Fix it (sent back), Finish the draft, Make it live, or wait (in review with someone else)."""
    status, kind = piece.status, PIECE_KINDS.get(piece.kind or "", (piece.kind or "Piece").replace("_", " ").capitalize())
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
