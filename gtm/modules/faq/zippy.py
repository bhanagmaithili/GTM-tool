"""Zippy adds FAQ suggestions: cleaned of anything naming a person, merged with what is already there, and only ever written to Suggestions.

There is no path from here to Approved: an admin accepts a suggestion on Settings → FAQs, as for any other. Plain word checks do the cleaning, so a model's wording is checked, never trusted.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import words
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.platform import workspace

VIA = "zippy"
NEEDS_ANSWER = "NEEDS ANSWER"
PREVIEW_OVER, MAX_BATCH, MAX_NAMES = 10, 60, 40
_f, _s = FaqRecord, FaqSuggestionRecord
_NO_ANSWER = {"", "unknown", "n/a", "na", "none", "tbd", "needs answer", "?"}
_STRAY = re.compile(r"\s{2,}")
# Beacon talking about itself as a third party ("the vendor delivers it"): said as Beacon instead. Only the definite forms, so "vendor registration" or "vendor-native" are left alone.
_SELF = re.compile(r"\b(?:the|our|this)\s+(?:(?:software|platform|solution|implementation|service)\s+)?(?:vendor|provider|supplier)(?:s)?(?:(?:['’]s)?)\b", re.I)


def _strip_names(text: str, names: list[str]) -> str:
    """The people and companies the caller named, taken out of the text."""
    for name in sorted({n.strip() for n in names if n and len(n.strip()) >= 2}, key=len, reverse=True):
        text = re.sub(rf"(?<![\w]){re.escape(name)}(?:['’]s)?(?![\w])", "", text, flags=re.I)
    return _STRAY.sub(" ", text).strip(" ,;-")


def as_beacon(text: str) -> str:
    """\"The vendor\" and \"the provider\" in an answer are Beacon: \"Beacon\", or \"Beacon's\" when owned."""
    return _SELF.sub(lambda m: "Beacon's" if m.group(0).lower().endswith(("'s", "’s")) else "Beacon", text)


def clean(item: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """(cleaned row, None), or (None, why it was left out). A question or answer that still has an address, link, phone number, figure or an unsure capital after the named names are removed is left out whole, never edited into shape."""
    names = [str(n) for n in (item.get("names_to_remove") or [])][:MAX_NAMES]
    identity = words.identity_words(*names)
    question = as_beacon(_strip_names(str(item.get("question") or ""), names))[: words.MAX_QUESTION].strip()
    if len(question) < 15 or not question.endswith("?"):
        return None, "not a clear question (write it as one sentence ending in a question mark)"
    if not words.is_clean(question, identity, strict=True):
        return None, "the question still has a name, company, link, address or figure: reword it in general terms"
    raw = as_beacon(_strip_names(str(item.get("answer") or ""), names))
    answer: str | None = raw[: words.MAX_ANSWER].strip()
    if raw.strip().lower() in _NO_ANSWER or len(answer or "") < words.MIN_ANSWER:
        answer = None
    elif not words.is_clean(answer or "", identity, strict=False):
        return None, "the answer still has a name, link, address, phone number or figure: reword it in general terms"
    topic = re.sub(r"[^\w &/-]", "", str(item.get("topic") or ""))[:60].strip() or None
    return {"question": question, "answer": answer, "topic": topic}, None


def _merge_into(row: FaqSuggestionRecord, answer: str | None) -> bool:
    """Counts another time this came up, and keeps a new answer when it adds one. True when anything changed."""
    row.asked_count = (row.asked_count or 1) + 1
    if answer and answer not in (row.answers or []) and len(row.answers or []) < 3:
        row.answers = [*(row.answers or []), answer]
    if answer and (row.rep_answer is None or len(answer) > len(row.rep_answer or "")):
        row.rep_answer, row.review_for = answer, words.review_reasons(answer)
    return True


async def add(session: AsyncSession, user_id: uuid.UUID, items: list[dict[str, Any]], now: datetime, *, confirmed: bool) -> dict[str, Any]:
    """Cleans every item, then adds the new ones to Suggestions, counts duplicates, and says what it left out and why. More than ten rows are only previewed until the person says yes (``confirmed``). Nothing is written on a preview."""
    here = workspace.current(session)
    approved = [q for (q,) in (await session.execute(select(_f.question).where(_f.status == "approved", _f.workspace.in_([here, "both"])))).all()]
    pending = list((await session.scalars(select(_s).where(_s.status == "pending", _s.workspace.in_([here, "both"])))).all())
    dismissed = set((await session.scalars(select(_s.question_key).where(_s.status == "dismissed"))).all())
    out: dict[str, Any] = {"added": [], "merged": [], "skipped": [], "needs_answer": 0, "previewed": False}
    todo: list[tuple[dict[str, Any], FaqSuggestionRecord | None]] = []
    seen: list[dict[str, Any]] = []
    for index, item in enumerate((items or [])[:MAX_BATCH], start=1):
        cleaned, why = clean(item if isinstance(item, dict) else {})
        if cleaned is None:
            out["skipped"].append({"n": index, "why": why})
            continue
        question = cleaned["question"]
        if any(words.same_question(question, other) for other in approved):
            out["skipped"].append({"n": index, "question": question, "why": "already an approved FAQ"})
        elif words.key_of(question) in dismissed:
            out["skipped"].append({"n": index, "question": question, "why": "an admin rejected this before"})
        elif (twin := next((c for c in seen if words.same_question(question, c["question"])), None)) is not None:
            twin["answer"] = twin["answer"] or cleaned["answer"]
            out["merged"].append({"question": question, "into": "another row of this batch"})
        else:
            seen.append(cleaned)
            todo.append((cleaned, next((p for p in pending if words.same_question(question, p.question)), None)))
    if len(items or []) > PREVIEW_OVER and not confirmed:
        out["previewed"] = True
        out["would_add"] = [c["question"] for c, existing in todo if existing is None]
        out["would_merge"] = [c["question"] for c, existing in todo if existing is not None]
        return out
    for cleaned, existing in todo:
        if existing is not None:
            _merge_into(existing, cleaned["answer"])
            out["merged"].append({"question": cleaned["question"], "into": "a suggestion already waiting"})
            continue
        answer = cleaned["answer"]
        session.add(_s(id=uuid.uuid4(), question=cleaned["question"], rep_answer=answer, answers=[answer] if answer else [], review_for=words.review_reasons(answer or ""), workspace=here, question_key=words.key_of(cleaned["question"]), asked_count=1, status="pending", created_at=now, added_by=user_id, added_via=VIA))
        out["added"].append(cleaned["question"])
        out["needs_answer"] += 0 if answer else 1
    await session.flush()
    return out


def report(result: dict[str, Any]) -> str:
    """What Zippy tells the model to say back: what was added, merged, left out and why, so the person can correct it before an admin sees it."""
    if result.get("previewed"):
        lines = [f"PREVIEW ONLY, NOTHING ADDED: {len(result['would_add'])} new, {len(result['would_merge'])} would merge into suggestions already waiting, {len(result['skipped'])} left out."]
        lines += [f"  + {q}" for q in result["would_add"]]
        lines += [f"  skipped #{s['n']}: {s['why']}" if "n" in s else f"  skipped: {s['why']}" for s in result["skipped"]]
        lines.append("Show the person this list and ask for a yes. Only then call add_faq_suggestions again with confirmed=true and the same items.")
        return "\n".join(lines)
    lines = [f"Added {len(result['added'])} to Suggestions (an admin reviews them on Settings → FAQs; nothing is used by agents until then)."]
    lines += [f"  + {q}" for q in result["added"]]
    if result["needs_answer"]:
        lines.append(f"{result['needs_answer']} of these have no answer yet and are marked {NEEDS_ANSWER}: an admin or rep has to write one.")
    lines += [f"  merged: {m['question']} ({m['into']})" for m in result["merged"]]
    lines += [(f"  left out #{s['n']}: {s['why']}" if "question" not in s else f"  left out: {s['question']} ({s['why']})") for s in result["skipped"]]
    if result["skipped"]:
        lines.append("Say plainly which were left out and why, so the person can reword and send them again.")
    return "\n".join(lines)
