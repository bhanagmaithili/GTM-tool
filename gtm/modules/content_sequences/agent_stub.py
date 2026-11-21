"""S3: the STUB agent. It lives inside the CRM: no Studio call, no paid call, no network. It answers in the contract_version 1.0 shape with a short, plausible title and body built from the slot's brief,
and it is only ever reached through a NEW-FLOW channel's Draft step that names it (agent_binding). Its mode says what kind of answer it gives, so each way a draft can go wrong can be tested without paying:

  good       a complete draft.
  truncated  status "partial", ``_truncated_repaired`` set and the body ending "cut off" (what a Studio answer cut at its limit looks like).
  malformed  text that is not JSON.
  empty      a succeeded answer with no title and no text.

The mode comes from the run's notes ("stub: truncated") or, as a test-only setting, ``stub_mode`` in the channel's setup; the notes win; anything else is ``good``. The answer is handed to the same ``agent.finish``
a Studio answer goes through, so what lands (a piece in Review and send, or a task for a person with the reason) is exactly what a real answer of that kind would do. Nothing here posts or sends.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

MODES = ("good", "truncated", "malformed", "empty")
CONTRACT_VERSION = "1.0"
_NOTES = re.compile(r"stub:\s*(good|truncated|malformed|empty)\b", re.IGNORECASE)


def mode_of(notes: str | None, setup: dict[str, Any] | None) -> str:
    found = _NOTES.search(notes or "")
    if found:
        return found.group(1).lower()
    chosen = str((setup or {}).get("stub_mode") or "").lower()
    return chosen if chosen in MODES else "good"


def answer(mode: str, *, theme: str | None, notes: str | None, name: str, channel: str | None, persona: str | None) -> tuple[str, bool]:
    """(the answer as Studio would send it, whether it is partial)."""
    topic = (theme or "").strip() or name
    who = (persona or "").strip() or "the team"
    where = (channel or "").strip() or "the channel"
    brief = re.sub(r"stub:\s*\w+", "", notes or "", flags=re.IGNORECASE).strip()
    title = f"{topic}: what {who} should know"[:120]
    body = (f"{topic} matters for {who}. This is a test draft written inside the CRM for {where}; no agent was called and nothing was paid for.\n\n"
            f"The brief said: {brief or 'no extra notes'}.\n\nIt ends with one clear next step for the reader.")
    envelope: dict[str, Any] = {"contract_version": CONTRACT_VERSION, "status": "succeeded", "brief": brief or topic, "check": "pass", "draft": {"title": title, "body": body}}
    if mode == "truncated":
        envelope.update(status="partial", _truncated_repaired=True)
        envelope["draft"] = {"title": title, "body": body[: len(body) // 2].rstrip() + " … cut off"}
        return json.dumps(envelope), True
    if mode == "malformed":
        return '{"contract_version": "1.0", "status": "succeeded", "draft": {"title": "' + title[:20], False
    if mode == "empty":
        envelope["draft"] = {"title": "", "body": ""}
    return json.dumps(envelope), False


async def settle(session: Any, studio: Any, run: Any, seq: Any, setup: dict[str, Any] | None, now: datetime) -> None:
    """Answer the queued run on the spot, through the normal finish."""
    from gtm.modules.content_sequences import agent  # lazy: agent imports agent_binding, which imports this module

    output, partial = answer(mode_of(run.notes, setup), theme=run.theme, notes=run.notes, name=seq.name, channel=seq.channel, persona=seq.persona)
    await agent.finish(session, studio, status="succeeded", output=output, error=None, now=now, partial=partial)
