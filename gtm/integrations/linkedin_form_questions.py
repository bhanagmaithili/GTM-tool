"""Lead form questions: a response answers by QUESTION ID, the form definition says what each question is.

LinkedIn's lead form (``leadForms``, ``content.questions``) lists each question with its ``questionId``, a ``predefinedField`` (EMAIL, FIRST_NAME, COMPANY_NAME ...) or, for a custom question, its label/text, and for a
multiple choice its options. A response (``leadFormResponses``) carries ``formResponse.answers[]`` with only ``questionId`` and ``answerDetails`` (a text answer, or chosen option ids). This module joins the two, so the row reader
(gtm/modules/intake/linkedin_csv.py) gets columns it knows: Email, First name, Last name, Company name, Job title, Phone number ... Shapes follow LinkedIn's lead sync docs for version 202611 (read 20 Nov 2026); never run
against a real response with answers other than those of the production forms.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

# predefinedField -> the column header the CSV reader recognises (its aliases are in linkedin_csv._ALIASES); the others keep the question's own text
STANDARD: dict[str, str] = {
    "FIRST_NAME": "First name",
    "LAST_NAME": "Last name",
    "EMAIL": "Email",
    "WORK_EMAIL": "Work email",
    "PHONE_NUMBER": "Phone number",
    "WORK_PHONE_NUMBER": "Work phone",
    "COMPANY_NAME": "Company name",
    "JOB_TITLE": "Job title",
    "COUNTRY": "Country",
    "LINKEDIN_PROFILE_LINK": "LinkedIn profile",
}


def _text(value: Any) -> str:
    """A LinkedIn multi-locale string ({"localized": {"en_US": "..."}}) or a plain string, as text."""
    if isinstance(value, dict):
        loc = value.get("localized") if isinstance(value.get("localized"), dict) else value
        pick = loc.get("en_US") or next((v for v in loc.values() if isinstance(v, str) and v), "")
        return str(pick or "").strip()
    return str(value or "").strip()


WEBSITE = "Company website"
_WEBSITE_WORDS = re.compile(r"\b(web\s?site|domain|url|web\s?address|company\s+site)\b", re.I)  # LinkedIn has no predefined website field: a custom question whose label or text says so


@dataclass
class Question:
    header: str
    options: dict[int, str] = field(default_factory=dict)


def questions_of(form: dict[str, Any]) -> dict[str, Question]:
    """questionId -> the question's header (unique within the form) and its options, from a ``leadForms`` element."""
    raw = ((form.get("content") or {}).get("questions")) or form.get("questions") or []
    out: dict[str, Question] = {}
    used: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("questionId") is None:
            continue
        qid = str(item["questionId"])
        header = STANDARD.get(str(item.get("predefinedField") or "")) or str(item.get("label") or "").strip() or _text(item.get("question")) or str(item.get("name") or "").strip() or f"Question {qid}"
        if not item.get("predefinedField") and WEBSITE.lower() not in used and _WEBSITE_WORDS.search(" ".join((str(item.get("label") or ""), _text(item.get("question")), str(item.get("name") or "")))):
            header = WEBSITE
        if header.lower() in used:
            header = f"{header} ({qid})"
        used.add(header.lower())
        choice = ((item.get("questionDetails") or {}).get("multipleChoiceQuestionDetails")) or {}
        options = {int(o["id"]): _text(o.get("text")) or str(o.get("label") or "") for o in choice.get("options") or [] if isinstance(o, dict) and isinstance(o.get("id"), int)}
        out[qid] = Question(header, options)
    return out


def answers_of(response: dict[str, Any], questions: dict[str, Question]) -> dict[str, str]:
    """A response's answers keyed by the question's header. An unknown question id keeps 'Question <id>'; an unanswered question is left out."""
    found: dict[str, str] = {}
    for answer in (response.get("formResponse") or {}).get("answers") or []:
        qid = str(answer.get("questionId") if answer.get("questionId") is not None else "")
        question = questions.get(qid)
        details = answer.get("answerDetails") or {}
        text = str((details.get("textQuestionAnswer") or {}).get("answer") or "").strip()
        if not text:
            chosen = (details.get("multipleChoiceAnswer") or {}).get("options") or []
            text = ", ".join((question.options.get(o) if question else None) or str(o) for o in chosen)
        if text:
            found[question.header if question else str(answer.get("questionLabel") or "") or (f"Question {qid}" if qid else "Answer")] = text
    return found
