"""The written contract between the CRM and a Studio content agent (Slice 0). Pure code: no database, no network, nothing is sent or spent here.

One contract per agent ACTION x CHANNEL TYPE (piece, ai_answers, community_answer first). It says (1) which input fields must be present BEFORE the CRM sends (the pre-send check names the missing one),
and (2) what the answer must look like AFTER it arrives (the post-receive check gives ONE plain reason, in Studio's own words when it gave one). Both checks are used only for a channel on the new content
flow (mp_channel.new_flow); every other channel keeps today's behaviour byte for byte.

The shared envelope (contract_version "1.0", the Studio agent family plan): {workflow, crm_run_id, status succeeded|partial|failed, errors[], contract_version, result{}, usage}. A new agent's answer is read
through ``normalise`` into the shape the CRM already takes in (draft{title, body}, check, package); the v9/v10 Content Pipeline answers are valid as they are and pass through unchanged.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

CONTRACT_VERSION = "1.0"
CUT_OFF = re.compile(r"cut off|truncat", re.IGNORECASE)
TOKEN_ENV = "_truncated_repaired"  # Studio's result step sets this when it had to close a JSON string that the model's token cap cut
AGENT_FIELD = "studio_agent"  # the step field CP1's channel template (marketing_plan.channel_template, not imported here) uses to name the Studio agent; a plain string key on purpose
NEEDS_ATTENTION = "Needs attention"  # the one visible state a bad answer gives a piece and its My day row


@dataclass(frozen=True)
class Contract:
    action: str  # draft (the only action checked in Slice 0)
    channel_type: str  # a key of marketing_plan.channel_types
    required: tuple[str, ...]  # dotted input paths that must be non-empty before the call: "request.channel", "format"
    any_of: tuple[tuple[str, ...], ...]  # at least one of each group must be non-empty ("theme", "notes", "cluster")
    needs_title: bool  # the answer must carry a title (or an h1)
    min_chars: int  # the body's length range, in characters (a structured page draft is counted as its JSON)
    max_chars: int


_COMMON = ("request.asset_type", "request.channel", "format")
_TOPIC = (("request.theme", "request.notes"),)  # the program alone is not a topic
CONTRACTS: dict[tuple[str, str], Contract] = {
    ("draft", "piece"): Contract("draft", "piece", _COMMON, _TOPIC, True, 200, 120_000),
    ("draft", "ai_answers"): Contract("draft", "ai_answers", _COMMON, _TOPIC, True, 200, 60_000),
    ("draft", "community_answer"): Contract("draft", "community_answer", _COMMON, _TOPIC, False, 20, 6_000),
}


def contract_for(action: str, channel_type: str | None) -> Contract | None:
    """None for an action or channel type with no written contract yet: nothing is checked for it."""
    return CONTRACTS.get((action, channel_type or ""))


def _get(data: Any, path: str) -> Any:
    for key in path.split("."):
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _present(value: Any) -> bool:
    return bool(value.strip()) if isinstance(value, str) else bool(value)


def missing_input(contract: Contract, payload: dict[str, Any]) -> list[str]:
    """The names of the inputs the call would go without, e.g. ["request.channel", "one of theme, notes, program"]. Empty when it can be sent."""
    gone = [path for path in contract.required if not _present(_get(payload, path))]
    for group in contract.any_of:
        if not any(_present(_get(payload, path)) for path in group):
            gone.append("one of " + ", ".join(path.split(".")[-1] for path in group))
    return gone


def pre_send_message(contract: Contract, gone: list[str]) -> str:
    return "Not sent to Studio: missing " + "; ".join(gone) + ". Nothing was spent; it is sent once this is set."


def normalise(parsed: dict[str, Any]) -> dict[str, Any]:
    """A contract_version 1.0 answer ({result: {title, body, check, package}}) read as the CRM's own shape ({draft, check, package}); a v9/v10 answer, or any answer with no result, is returned unchanged."""
    result = parsed.get("result")
    if parsed.get("contract_version") is None or not isinstance(result, dict):
        return parsed
    out = {key: value for key, value in parsed.items() if key != "result"}
    for key in ("check", "package", "brief"):
        if key in result and key not in out:
            out[key] = result[key]
    if "draft" not in out:
        out["draft"] = result["draft"] if isinstance(result.get("draft"), (dict, str)) else {key: result[key] for key in ("title", "h1", "body", "text", "content") if key in result}
    return out


def _flag_cut(parsed: dict[str, Any]) -> bool:
    parts = [parsed, *(parsed.get(key) for key in ("brief", "draft", "check", "package", "result"))]
    if any(isinstance(part, dict) and part.get(TOKEN_ENV) for part in parts):
        return True
    return any(isinstance(e, str) and CUT_OFF.search(e) or isinstance(e, dict) and CUT_OFF.search(json.dumps(e, default=str)) for e in parsed.get("errors") or [])


def _title_of(parsed: dict[str, Any], draft: dict[str, str] | None) -> str:
    part = parsed.get("draft")
    inner = part if isinstance(part, dict) else {}
    for value in ((draft or {}).get("title"), inner.get("title"), inner.get("h1"), inner.get("meta_title")):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def answer_problem(contract: Contract, parsed: dict[str, Any] | None, draft: dict[str, str] | None, saying: str | None) -> str | None:
    """Why this answer is no draft, as one plain sentence; None when it fits the contract. ``saying`` is the CRM's own reading of a failed or partial status (Studio's reason inside it); ``draft`` is the draft the CRM took out of it, if any.

    The order is: unreadable, Studio said failed or partial, cut off, empty, no title, outside the length range."""
    if parsed is None:
        return "Studio's answer could not be read"
    if saying:
        return saying
    if _flag_cut(parsed):
        return "Studio's answer was cut off (it hit its output limit), so it is not taken as a draft"
    body = ((draft or {}).get("body") or "").strip()
    if not body:
        return "Studio sent back no draft text"
    if contract.needs_title and not _title_of(parsed, draft):
        return "Studio's draft has no title"
    if len(body) < contract.min_chars:
        return f"Studio's draft is too short ({len(body)} characters; at least {contract.min_chars})"
    if len(body) > contract.max_chars:
        return f"Studio's draft is too long ({len(body)} characters; at most {contract.max_chars})"
    return None
