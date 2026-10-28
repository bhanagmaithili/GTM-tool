"""Starting points for a new sequence. Each is ordinary steps the builder can change; nothing about them is special."""
from __future__ import annotations

from typing import Any


def _email(wait: int, subject: str | None, body: str, *, mode: str = "auto", unit: str = "business_days") -> dict[str, Any]:
    # No subject: a follow-up in the same thread as the email before it.
    return {"kind": "email", "wait_amount": wait, "wait_unit": unit, "email_mode": mode, "subject": subject, "body": body,
            "thread_reply": subject is None}  # fmt: skip


def _task(kind: str, wait: int, title: str, notes: str = "", condition: str | None = None, unit: str = "business_days") -> dict[str, Any]:
    return {"kind": kind, "wait_amount": wait, "wait_unit": unit, "title": title, "notes": notes, "condition": condition}


TEMPLATES: dict[str, dict[str, Any]] = {
    "blank": {"name": "New sequence", "summary": "Start from nothing and add the steps you want.", "steps": []},
    "enterprise_outbound": {
        "name": "Enterprise cold outbound",
        "summary": "Seven touches over three weeks: LinkedIn, email and calls, with a polite close.",
        "steps": [
            _task("linkedin", 0, "Connect with {{first_name}} on LinkedIn", "View their profile first, then send a short invite without a pitch."),
            _email(0, "{{company}} and implementation timelines",
                   "Hi {{first_name}},\n\nTeams like {{company}} usually lose weeks getting new software live. We help cut that in half.\n\n"
                   "Worth a 20-minute look next week?\n\n{{sender_first_name}}"),
            _task("call", 2, "Call {{first_name}}", "Mention the email. Ask how they roll out new tools today.", "has_phone"),
            _email(2, None, "Hi {{first_name}}, a quick example: a team like yours went live in six weeks instead of four months. "
                            "Happy to share how.\n\n{{sender_first_name}}"),
            _task("linkedin", 3, "Message {{first_name}} on LinkedIn", "Short note referencing your email.", "linkedin_connected"),
            _task("call", 3, "Call {{first_name}} again", "", "has_phone"),
            _email(4, None, "Hi {{first_name}}, I'll stop here. If implementation speed becomes a priority at {{company}}, "
                            "I'm one reply away.\n\n{{sender_first_name}}"),
        ],
    },
    "inbound_follow_up": {
        "name": "Inbound lead follow-up",
        "summary": "Fast follow-up for someone who asked for a demo: first email reviewed, then calls and two short emails.",
        "steps": [
            _email(0, "Your demo request", "Hi {{first_name}},\n\nThanks for reaching out. When works for a 30-minute walkthrough this week?\n\n"
                                           "{{sender_first_name}}", mode="review"),
            _task("call", 1, "Call {{first_name}} about their demo request", "", "has_phone", unit="hours"),
            _email(1, None, "Hi {{first_name}}, following up on your demo request. Do any of these times work?\n\n{{sender_first_name}}"),
            _task("call", 2, "Call {{first_name}} again", "", "has_phone"),
            _email(3, None, "Hi {{first_name}}, still keen to show you around when it suits you.\n\n{{sender_first_name}}"),
        ],
    },
    "event_follow_up": {
        "name": "Event follow-up",
        "summary": "After meeting someone at an event: a personal note, LinkedIn, and one follow-up.",
        "steps": [
            _email(0, "Good to meet you", "Hi {{first_name}},\n\nGood to meet you at the event. You mentioned implementation timelines; "
                                          "happy to share how others handle it.\n\n{{sender_first_name}}", mode="review"),
            _task("linkedin", 1, "Connect with {{first_name}} on LinkedIn", "Mention the event."),
            _email(3, None, "Hi {{first_name}}, would a short call next week be useful?\n\n{{sender_first_name}}"),
        ],
    },
    "re_engage": {
        "name": "Re-engage a quiet account",
        "summary": "Three touches for someone who went quiet months ago.",
        "steps": [
            _email(0, "Checking back in", "Hi {{first_name}},\n\nIt's been a while. Is improving how {{company}} rolls out new software "
                                          "on the list this year?\n\n{{sender_first_name}}"),
            _email(4, None, "Hi {{first_name}}, one more nudge, then I'll leave it with you.\n\n{{sender_first_name}}"),
            _task("call", 3, "Call {{first_name}}", "", "has_phone"),
        ],
    },
}
