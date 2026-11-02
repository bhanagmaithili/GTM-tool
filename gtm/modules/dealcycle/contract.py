"""Reading what the deal_cycle workflow sends back. Studio confirmed these shapes on 2026-10-31 (docs/DEAL_CYCLE_STUDIO.md):

meeting_booked, brief_refresh: {brief: {brief_markdown, highlights_text, attendees[]}, intro: {drafts[]}}
meeting_ended: {assessment: {suggested_updates: {next_meeting: {agreed, when, who}}}, pack: {invite}, documents: {documents[], roi_model}, prep}
deal_watch: {prep}
reply_received: {reply: {classification, answers[], proposed_slots[], return_date, new_attendees[], ae_alert, drafts[]}}
closed_lost: {loss_review: {reason_category, reason, evidence[], lessons[], reengage_date, nurture}}

Spec 33.11's own fields (drafts, deal_note, momentum, commitments, alerts) are read from the top level, the assessment or the pack, wherever they come.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from gtm.modules.dealcycle.mermaid import charts_from_flow, strip_charts
from gtm.modules.dealcycle.vocabulary import BEFORE_AFTER_KEY

ANSWERED, RESCHEDULE, DECLINE, COLLEAGUES, OUT_OF_OFFICE = "answered_questions", "reschedule", "decline", "added_colleagues", "out_of_office"
POSITIVE = (ANSWERED, RESCHEDULE, COLLEAGUES)
# The CRM writes these once it has checked Beacon's calendars, so a run can't promise a time nobody's looked at (spec 33.2).
CALENDAR_DRAFTS = ("deal.reschedule_confirm", "deal.reschedule_options", "deal.cancelled")
KNOWN = frozenset({"deal_id", "event", "brief", "highlights", "intro", "assessment", "suggested_updates", "pack", "documents", "prep", "deal_note", "momentum", "momentum_reason", "commitments", "drafts", "alerts", "reply", "loss_review", "usage", "crm_run_id"})


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _missing(value: Any) -> str | None:
    """What the agent says it still needs, in words."""
    if isinstance(value, dict):
        value = [*value.keys()] if all(isinstance(item, (bool, type(None))) for item in value.values()) else [*value.values()]
    items = [str(item).strip().rstrip(".") for item in _list(value) if str(item).strip()]
    return "; ".join(items) or (_text(value) or "").rstrip(".") or None


def unwrap_prep(value: Any) -> Any:
    """Studio can send the prep inside a block with the note and momentum beside it, and rows saved like that are read through this too."""
    inner = _dict(value).get("prep")
    return value if inner in (None, "", [], {}) else inner


@dataclass
class Reading:
    brief: str | None = None
    highlights: str | None = None
    attendees: list[dict[str, Any]] = field(default_factory=list)
    assessment: dict[str, Any] | None = None
    has_updates: bool = False
    updates: list[dict[str, Any]] = field(default_factory=list)
    next_meeting: dict[str, Any] = field(default_factory=dict)
    invite: dict[str, Any] = field(default_factory=dict)
    deal_note: Any = None
    momentum: Any = None
    momentum_reason: str | None = None
    prep: Any = None
    commitments: Any = None
    alerts: list[Any] = field(default_factory=list)
    drafts: list[dict[str, Any]] = field(default_factory=list)
    documents: Any = None
    reply: dict[str, Any] | None = None
    loss_review: str | None = None
    loss_detail: dict[str, Any] | None = None
    intro_missing: str | None = None
    unread: list[str] = field(default_factory=list)


def _updates_of(raw: Any) -> list[dict[str, Any]]:
    """A list of {field, value, reason} as in the spec, or Studio's object with one key per field."""
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict) and item.get("field")]
    found = []
    for name, value in _dict(raw).items():
        if name == "next_meeting" or value in (None, "", [], {}):
            continue
        found.append({"field": name, "value": value.get("value"), "reason": value.get("reason")} if isinstance(value, dict) and "value" in value else {"field": name, "value": value})
    return found


def _evidence_line(item: Any) -> str:
    """Studio can send a piece of evidence as an object, with the fact, where it came from and when."""
    if not isinstance(item, dict):
        return str(item).strip()
    fact = next((str(item[key]).strip() for key in ("quote_or_fact", "fact", "quote", "text", "detail", "lesson") if item.get(key)), "")
    where = ", ".join(str(item[key]).strip() for key in ("source", "date") if item.get(key))
    return f"{fact} ({where})" if fact and where else fact or where


def loss_text(detail: dict[str, Any]) -> str:
    """What the AE reads, edits and confirms."""
    lines = [" ".join(part for part in (f"Why we lost ({detail['reason_category']}):" if detail.get("reason_category") else "Why we lost:", _text(detail.get("reason"))) if part)]
    for title, key in (("Evidence", "evidence"), ("Lessons", "lessons")):
        items = [line for item in _list(detail.get(key)) if (line := _evidence_line(item))]
        if items:
            lines.append(f"{title}:\n" + "\n".join(f"- {item}" for item in items))
    if detail.get("reengage_date"):
        lines.append(f"Re-engage: {detail['reengage_date']}")
    if detail.get("nurture") not in (None, ""):
        lines.append(f"Nurture: {'yes' if detail['nurture'] is True else 'no' if detail['nurture'] is False else detail['nurture']}")
    return "\n\n".join(lines)


def read(output: dict[str, Any]) -> Reading:
    assessment, pack, intro = _dict(output.get("assessment")), _dict(output.get("pack")), _dict(output.get("intro"))
    brief = output.get("brief")
    block = _dict(brief)
    suggested = output.get("suggested_updates", assessment.get("suggested_updates"))

    def first(key: str) -> Any:
        return next((source[key] for source in (output, assessment, pack, _dict(output.get("prep"))) if source.get(key) not in (None, "", [], {})), None)

    loss = output.get("loss_review")
    reading = Reading(
        brief=_text(block.get("brief_markdown")) or _text(brief), highlights=_text(block.get("highlights_text")) or _text(output.get("highlights")),
        attendees=[item for item in _list(block.get("attendees")) if isinstance(item, dict)], assessment=assessment or None, has_updates=suggested is not None, updates=_updates_of(suggested),
        next_meeting=_dict(_dict(suggested).get("next_meeting")), invite=_dict(pack.get("invite")), deal_note=first("deal_note"), momentum=first("momentum"), prep=unwrap_prep(output.get("prep")), momentum_reason=_text(first("momentum_reason")), intro_missing=None if _list(intro.get("drafts")) else _missing(intro.get("missing_collateral")), commitments=first("commitments"),
        alerts=_list(first("alerts")), drafts=[item for source in (output, intro, pack) for item in _list(source.get("drafts")) if isinstance(item, dict)], documents=output.get("documents") or pack.get("documents"),
        reply=output["reply"] if isinstance(output.get("reply"), dict) else None, loss_review=loss_text(loss) if isinstance(loss, dict) else _text(loss), loss_detail=loss if isinstance(loss, dict) else None,
    )  # fmt: skip
    reading.unread = sorted({*(key for key in output if key not in KNOWN), *(f"pack.{key}" for key in pack if key not in ("invite", "drafts", "documents", "deal_note", "momentum", "commitments", "alerts"))})
    return reading


def newest_answers(answers: list[Any]) -> list[Any]:
    """Someone who corrects an answer changes it: the latest one to each question stands, where the first one was."""
    kept: dict[Any, Any] = {}
    for position, item in enumerate(answers):
        question = str(item.get("question") or "").strip().lower() if isinstance(item, dict) else ""
        kept[question or position] = item
    return list(kept.values())


def reply_drafts(reply: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in _list(reply.get("drafts")) if isinstance(item, dict) and item.get("prompt_key") not in CALENDAR_DRAFTS]


def _part_number(item: dict[str, Any]) -> int:
    return item["part"] if isinstance(item.get("part"), int) else 0


def documents_of(raw: Any) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The documents and the ROI model. A before/after comes in two parts with one prompt_key, and carries the flow its charts are drawn from (spec 33.16)."""
    bundle = raw if isinstance(raw, dict) else {"documents": raw}
    items = [item for item in _list(bundle.get("documents")) if isinstance(item, dict)]
    parts = sorted((item for item in items if item.get("prompt_key") == BEFORE_AFTER_KEY), key=_part_number)
    documents = [item for item in items if item.get("prompt_key") != BEFORE_AFTER_KEY]
    if parts:
        documents.append(_joined(parts, bundle.get("flow")))
    roi = bundle.get("roi_model")
    return documents, roi if isinstance(roi, dict) else None


def _joined(parts: list[dict[str, Any]], outer_flow: Any) -> dict[str, Any]:
    flow = next((part["flow"] for part in parts if part.get("flow")), outer_flow)
    texts = [text for text in (_text(part.get("content_markdown")) for part in parts) if text]
    flags: list[str] = []
    charts = charts_from_flow(flow)
    if charts:
        # The flow's the source for the charts. Anything drawn by hand in the words would only repeat them.
        texts = [strip_charts(text).strip() for text in texts]
        texts.insert(1 if texts else 0, charts)
    elif flow:
        flags.append("The agent's flow couldn't be read, so the two charts weren't drawn from it. Check the doc before approving.")
    joined: dict[str, Any] = {key: next((part[key] for part in parts if part.get(key)), None) for key in ("prompt_key", "title", "why", "contains_pricing")}
    joined["content_markdown"] = "\n\n".join(texts)
    joined["ae_checklist"] = list(dict.fromkeys(str(item) for part in parts for item in _list(part.get("ae_checklist"))))
    joined["flags"] = flags
    return joined
