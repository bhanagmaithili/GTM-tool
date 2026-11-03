"""Turning a run's output into queue rows: parse it, pass each account through the gate, insert, remember the rest.

Safe to run twice on the same output: a row already holding this run's research is left alone, and a routing note for
this run is added once.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import derive, known, past_context
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.dedupe import Dropped, Gate, Passed
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingOtherRecord, StudioRunRecord
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.modules.sourcing.vocabulary import CONFIDENCES, RESULT_MOTIONS, SECTION_OF, TIERS, VERDICTS
from gtm.platform.types import utc_now_naive

_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*|\s*```\s*$")


def parse_output(value: Any, *, many: bool = False) -> dict[str, Any] | None:
    """A step's output as an object. It may be a JSON string holding a JSON string, in code fences, or a list of just that object.

    With ``many``, the answer is meant to be a list of objects, which comes back under ``accounts``, with what they used added up.
    """
    for _ in range(5):
        if not isinstance(value, str):
            break
        try:
            value = json.loads(_FENCE.sub("", value))
        except ValueError:
            return _list_inside(value) if many and _list_inside(value) else _object_inside(value)
    if many and isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
        return _as_accounts(value)
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    return value if isinstance(value, dict) else None


def _as_accounts(items: list[dict[str, Any]]) -> dict[str, Any]:
    usage: dict[str, Any] = {}
    for item in items:
        for key, used in (item.get("usage") or {}).items() if isinstance(item.get("usage"), dict) else ():
            if isinstance(used, (int, float)) and not isinstance(used, bool):
                usage[key] = usage.get(key, 0) + used
    return {"accounts": items, "usage": usage}


def _list_inside(text: str) -> dict[str, Any] | None:
    """An agent that put words around its list."""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return None
    try:
        found = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return _as_accounts(found) if isinstance(found, list) and found and all(isinstance(item, dict) for item in found) else None


def _object_inside(text: str) -> dict[str, Any] | None:
    """An agent that put words around its JSON."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        found = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _score(value: Any) -> int | None:
    try:
        return max(0, min(10, int(float(value))))
    except (TypeError, ValueError):
        return None


def _one_of(value: Any, allowed: tuple[str, ...]) -> str | None:
    return value if value in allowed else None


def _text(value: Any) -> str | None:
    cleaned = str(value).strip() if value is not None else ""
    return cleaned or None


@dataclass
class Tally:
    inserted: int = 0
    cross_routed: int = 0
    duplicates_dropped: int = 0
    possible_duplicates: int = 0
    routed_to_existing: int = 0
    others_stored: int = 0
    skipped: list[dict[str, Any]] = field(default_factory=list)


def apply_research(row: SourcingAccountRecord, account: dict[str, Any], run_id: str | None, rates: dict[str, float]) -> None:
    row.research = account
    derive.apply(row, account, rates)
    row.run_id = run_id
    row.company_name = _text(account.get("company")) or row.company_name
    row.source_id = _text(account.get("source_id"))
    row.channel = _text(account.get("channel"))
    row.exa_fallback = bool(account.get("exa_fallback"))
    row.verdict = _one_of(account.get("verdict"), VERDICTS)
    row.tier = _one_of(account.get("tier"), TIERS)
    row.icp_fit = _score(account.get("icp_fit"))
    row.intent = _score(account.get("intent"))
    row.confidence = _one_of(account.get("confidence"), CONFIDENCES)
    row.lead_package = _text(account.get("lead_package"))


def _note_routing(row: SourcingAccountRecord, motion: str, account: dict[str, Any], run_id: str | None) -> bool:
    notes = list(row.routing_notes or [])
    if any(note.get("run_id") == run_id and note.get("motion") == motion for note in notes):
        return False
    notes.append(_routing_note(motion, account, run_id))
    # A new list: changing the JSONB value in place wouldn't be saved.
    row.routing_notes = notes
    row.updated_at = utc_now_naive()
    return True


async def _existing(session: AsyncSession, section: str, domain: str, *, is_test: bool, run_id: str | None) -> SourcingAccountRecord | None:
    stmt = select(SourcingAccountRecord).where(SourcingAccountRecord.section == section, SourcingAccountRecord.domain == domain, SourcingAccountRecord.is_test.is_(is_test))
    if is_test:
        stmt = stmt.where(SourcingAccountRecord.run_id == run_id)
    return await session.scalar(stmt)


def _routing_note(motion: str, account: dict[str, Any], run_id: str | None) -> dict[str, Any]:
    return {"motion": motion, "run_id": run_id, "reason": _text(account.get("reason")), "routed_from": _text(account.get("routed_from")), "at": utc_now_naive().isoformat()}


async def _place(session: AsyncSession, run: StudioRunRecord, account: dict[str, Any], motion: str, passed: Passed, contexts: dict, today: date, rates: dict[str, float], tally: Tally, *, cross: bool) -> None:
    section = SECTION_OF[motion]
    run_id = run.execution_id
    row = await _existing(session, section, passed.domain, is_test=run.is_test, run_id=run_id)
    if row is not None:
        if row.run_id == run_id and row.motion == motion:
            return  # This output was already applied.
        if not run.is_test and row.status == "ignored" and row.review_after is not None and row.review_after <= today:
            # An ignored account whose review date has passed comes back on the same row, with what it said before kept.
            before = {"motion": row.motion, "status": row.status, "ignore_reason": row.ignore_reason, "review_after": row.review_after.isoformat(), "reviewed": row.reviewed_at.date().isoformat() if row.reviewed_at else None}
            row.research_history = [*(row.research_history or []), {"research": row.research, "run_id": row.run_id, "at": utc_now_naive().isoformat(), **before}]
            row.past_context = contexts.get(passed.company_id) if passed.returning else {"deals": [], "sourcing": [before]}
            row.company_id = passed.company_id or row.company_id
            apply_research(row, account, run_id, rates)
            row.routing_notes = [*(row.routing_notes or []), _routing_note(motion, account, run_id)]
            row.motion, row.status, row.ignore_reason, row.review_after = motion, "pending_review", None, None
            row.review_loop_state, row.review_execution_id, row.review_loop_error, row.review_round = "none", None, None, 1
            row.reviewed_by_id, row.reviewed_at = None, None
            row.updated_at = utc_now_naive()
            tally.inserted += 1
            return
        if _note_routing(row, motion, account, run_id):
            tally.routed_to_existing += 1
        return

    row = SourcingAccountRecord(
        section=section, motion=motion, domain=passed.domain, company_name=_text(account.get("company")) or passed.domain, status="pending_review",
        company_id=passed.company_id, is_test=run.is_test, possible_duplicate=passed.possible_duplicate,
        review_loop_state="none",
        duplicate_of_id=passed.duplicate_of_id, duplicate_of_name=passed.duplicate_of_name,
        past_context=contexts.get(passed.company_id) if passed.returning else None, research_history=[], routing_notes=[_routing_note(motion, account, run_id)],
        created_at=utc_now_naive(), updated_at=utc_now_naive(),
    )  # fmt: skip
    apply_research(row, account, run_id, rates)
    session.add(row)
    await session.flush()
    tally.inserted += 1
    tally.possible_duplicates += 1 if passed.possible_duplicate else 0
    tally.cross_routed += 1 if cross else 0


async def _store_others(session: AsyncSession, run: StudioRunRecord, others: list[Any], tally: Tally) -> None:
    for other in others:
        if not isinstance(other, dict):
            continue
        domain = root_domain(other.get("domain"))
        if not domain:
            continue
        values = {
            "company_name": _text(other.get("company")) or "", "verdict": _text(other.get("verdict")), "motion": _text(other.get("motion")),
            "reason": _text(other.get("reason")), "run_id": run.execution_id, "research": other, "updated_at": utc_now_naive(),
        }  # fmt: skip
        await session.execute(insert(SourcingOtherRecord).values(domain=domain, created_at=utc_now_naive(), **values).on_conflict_do_update(index_elements=["domain"], set_=values))
        tally.others_stored += 1


def _motion_of(run: StudioRunRecord, account: dict[str, Any]) -> str | None:
    """The run's motion, unless the account names another of the same section: a partner run's M5 targets stay M5."""
    own = account.get("motion")
    if own in RESULT_MOTIONS and (run.motion is None or SECTION_OF[own] == SECTION_OF.get(run.motion)):
        return str(own)
    return run.motion


async def apply(session: AsyncSession, run: StudioRunRecord, output: dict[str, Any], today: date) -> Tally:
    """Insert a run's ``accounts`` and ``cross_routed`` through the gate and store its ``others``. The caller commits."""
    skip = await known.build(session, today)
    gate = Gate(skip)
    rates = sourcing_settings.rates_of(await sourcing_settings.load(session))
    tally = Tally()
    accounts = [(account, _motion_of(run, account), False) for account in _list(output.get("accounts")) if isinstance(account, dict) and _motion_of(run, account)]
    extras: list[Any] = []
    for account in _list(output.get("cross_routed")):
        if not isinstance(account, dict):
            continue
        if account.get("motion") in RESULT_MOTIONS:
            accounts.append((account, account["motion"], True))
        else:
            extras.append(account)  # Routed nowhere we have a queue for ("Out"): known, not queued.

    checked = [(account, motion, cross, gate.check(account.get("domain"), account.get("company"))) for account, motion, cross in accounts]
    contexts = await past_context.build(session, {verdict.company_id for *_, verdict in checked if isinstance(verdict, Passed) and verdict.returning and verdict.company_id})
    seen_names: dict[tuple[str, str], str] = {}
    for account, motion, cross, verdict in checked:
        if isinstance(verdict, Dropped):
            tally.skipped.append(verdict.log())
            tally.duplicates_dropped += 1 if verdict.reason == "skipped_duplicate" else 0
            continue
        # The same company twice in one output, under two domains: the first one stands.
        name_key = (SECTION_OF[motion], normalize_name(account.get("company")))
        if name_key[1] and seen_names.setdefault(name_key, verdict.domain) != verdict.domain:
            tally.skipped.append(Dropped(verdict.domain, str(account.get("company") or ""), "name_in_run", matched_name=seen_names[name_key]).log())
            tally.duplicates_dropped += 1
            continue
        await _place(session, run, account, motion, verdict, contexts, today, rates, tally, cross=cross)
    if not run.is_test:
        await _store_others(session, run, [*_list(output.get("others")), *extras], tally)
    return tally
