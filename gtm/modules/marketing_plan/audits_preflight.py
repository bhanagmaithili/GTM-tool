"""The audit run's gate, used by the real run (``audits_run.start``) AND by the dry run, so a preview can never disagree with what a run does. Nothing here sends, writes or spends.

``gate`` runs the checks that need no run row, in the order a run applies them: the audit's own inputs (nothing to send = a plain reason), then the inputs the Studio agent requires (a missing one is named, no paid call), then the warnings that do not stop a run
(Search Console not connected). ``dry_run`` adds the switch checks first and returns the exact key list with the size of each key, never a value: that is the preflight the audit screen shows ("The preflight shows what was sent").
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_in_site, audits_inputs, audits_site_query, audits_words
from gtm.modules.marketing_plan.audit_models import AuditRecord

REQUIRED: dict[str, tuple[str, ...]] = {"site": tuple(audits_words.LABELS)}  # the Site audit agent's required input (22 Nov). website_sanity runs the same agent without a mode and has worked without site_default_meta, so it requires none: Studio adds the sitemap itself
ALWAYS_SENT = tuple(audits_words.LABELS)  # these keys are sent even when empty ([] or {}): the agent reports a missing key as 'not provided'
WORDED = ("site", "website_sanity")  # the audits whose refusals use the mock's words (screen 6, Technical SEO)


@dataclass
class Gate:
    refusal: tuple[str, str, str] | None = None
    inputs: dict[str, Any] = field(default_factory=dict)
    warnings: list[tuple[str, str, str]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    keys: dict[str, int] = field(default_factory=dict)  # key name -> characters as sent (never a value)
    plan: Any = None  # the AI answers monitor's plan (its calls), for the run to send
    calls: int = 0  # how many calls to the agent the run makes (5 pages each); 0 for an audit sent in one call of its own

    @property
    def total(self) -> int:
        return sum(self.keys.values())


def sizes(data: dict[str, Any]) -> dict[str, int]:
    return {k: len(json.dumps(v, ensure_ascii=False, default=str)) for k, v in data.items()}


def lacking(key: str, data: dict[str, Any]) -> list[str]:
    """The required keys the input does not have: absent or None, or (site_default_meta) empty text. An empty list is a value: nothing known yet is sent as [], and is not 'missing'."""
    return [k for k in REQUIRED.get(key, ()) if data.get(k) is None or (k == "site_default_meta" and not str(data.get(k)).strip())]


async def _monitor_gate(session: AsyncSession) -> Gate:
    """The AI answers monitor (hand B's plan): its refusal words come back unchanged, the run and the dry run read the SAME plan."""
    from gtm.modules.marketing_plan import audits_in_ai_answers

    plan, skip, _notes = await audits_in_ai_answers.plan(session)
    if skip or plan is None:
        return Gate(refusal=("skipped", skip or "Monitor not run.", ""))
    first = plan.query_of(0)
    return Gate(inputs=first, plan=plan, calls=len(plan.chunks), keys=sizes(first))


async def gate(session: AsyncSession, audit: AuditRecord, subject: dict | None = None, event: dict | None = None) -> Gate:
    if audit.key == "ai_answers":
        return await _monitor_gate(session)
    data, skip = await audits_inputs.build(session, audit.key, subject, event)
    if skip:
        word = audits_words.NO_PAGES if audit.key in WORDED and skip.startswith("No data yet: no live page") else ("skipped", skip, "")
        return Gate(refusal=word)
    out = Gate(inputs=data)
    out.missing = lacking(audit.key, data)
    if out.missing:
        out.refusal = audits_words.needs_input(out.missing)
    if audit.key == "site" and not await audits_in_site.weights(session):
        out.warnings.append(audits_words.NO_SEARCH_CONSOLE)
    if audit.key in WORDED and not data.get("approved_facts"):
        out.warnings.append(audits_words.NO_FACTS)  # the agent accepts none, but then has nothing to match a number against
    out.calls = len(audits_site_query.parts(data.get("pages") or [])) if audit.key in WORDED else 0
    out.keys = sizes({k: v for k, v in data.items() if k != "callback"})
    return out


def calls_text(calls: int) -> str | None:
    """'2 calls of up to 5 pages' (the agent audits 5 pages a call; the calls go one after another); None for an audit that is sent in one call."""
    return f"{calls} call{'' if calls == 1 else 's'} of up to {audits_in_site.PAGES} pages" if calls else None


def sent_of(data: dict[str, Any]) -> dict[str, Any]:
    """What a run records about its input: the key names and their sizes."""
    keys = sizes({k: v for k, v in data.items() if k != "callback"})
    return {"keys": keys, "total_chars": sum(keys.values())}


def blocked_words(audit: AuditRecord, why: str | None) -> tuple[str, str, str] | None:
    """The run's own refusal (``audits_run.blocked``'s plain text) as the mock's words for the audits that have them."""
    if why is None:
        return None
    if audit.key in WORDED:
        if why.startswith("Audit runs are switched off"):
            return audits_words.OFF
        if why == "This audit is switched off.":
            return audits_words.AUDIT_OFF
    return ("blocked", why, "")


async def dry_run(session: AsyncSession, key: str, subject: dict | None = None, event: dict | None = None) -> dict[str, Any]:
    """What a run of this audit would do right now, with the same checks in the same order, without making a run or calling Studio:
    ``{key, would_run, refusal: {code, text, what_to_do}|None, warnings: [...], keys: {name: chars}, total_chars, missing: [...]}``."""
    from sqlalchemy import select

    from gtm.modules.marketing_plan import audits_run

    audit = await session.scalar(select(AuditRecord).where(AuditRecord.key == key))
    if audit is None:
        return {"key": key, "would_run": False, "refusal": audits_words.refusal(("unknown", "That audit isn't in the plan.", "")), "warnings": [], "keys": {}, "total_chars": 0, "missing": [], "calls": 0, "calls_text": None}
    blocked = blocked_words(audit, audits_run.blocked(audit, await audits_run.enabled(session)))
    seen = await audits_run.is_running(session, audit) if blocked is None else False
    word, g = blocked, Gate()
    if word is None and seen:
        word = audits_words.BUSY
    if word is None and audit.kind == "studio":
        g = await gate(session, audit, subject, event)
        word = g.refusal
    return {"key": key, "would_run": word is None, "refusal": audits_words.refusal(word) if word else None, "warnings": [audits_words.refusal(w) for w in g.warnings], "keys": g.keys, "total_chars": g.total, "missing": g.missing, "calls": g.calls, "calls_text": calls_text(g.calls)}
