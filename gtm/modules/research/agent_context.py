"""What the agents know, for the fallback meeting prep: the sources the Deal Assistant is sent (spec 33.11, 33.14).

Each line carries the key the prep cites it by. Beacon's approved facts and proof points come from the Sales Library
pages, so what a rep reads says the same about Beacon as the drafts do.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.dealcycle.contract import unwrap_prep
from gtm.modules.dealcycle.models import CommitmentRecord, DealStateRecord
from gtm.modules.deals import stage_notes
from gtm.modules.deals.models import DealRecord
from gtm.modules.outreach import pause_notes
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.research.sources import Registry, Source
from gtm.modules.sales_library import service as library

SIGNALS = 12
EVENTS = 5
NOTES = 6
PAUSES = 5
PROOF = 20
CHARS = 1500


def _said(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return " ".join(text.split())[:CHARS]


def _section(title: str, lines: list[str]) -> str:
    return "\n".join([title, *lines]) if lines else ""


def _cited(registry: Registry, url: Any, title: str, fallback: str) -> str:
    """A web source when the agent recorded one, else the record it came from."""
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        registry.add_web(url, title)
        return url
    return fallback


def _sourcing(found: dict[str, Any], key: str) -> str:
    account = found.get("account") or {}
    research = account.get("research_summary") or {}
    if not research and not account.get("motion"):
        return "The Sourcing Qualifier hasn't researched this account."
    lines = [f"- {label}: {_said(value)}" for label, value in (
        ("Verdict", research.get("verdict")), ("Tier", research.get("tier")), ("ICP fit out of 10", research.get("icp_fit")), ("Intent out of 10", research.get("intent")),
        ("Fit type", research.get("fit_type")), ("Why they fit", research.get("icp_why")), ("Why now", research.get("intent_why")), ("Reason", research.get("reason")),
        ("Key signals", research.get("key_signals")), ("Motion", account.get("motion")), ("Package", account.get("lead_package")), ("Personas to reach", account.get("personas")),
    ) if value not in (None, "", [])]  # fmt: skip
    return _section(f"The Sourcing Qualifier's research [{key}]:", lines)


async def _deal_read(session: AsyncSession, deal: DealRecord, key: str) -> str:
    state = await session.get(DealStateRecord, deal.id)
    commitments = (await session.scalars(select(CommitmentRecord).where(CommitmentRecord.deal_id == deal.id, CommitmentRecord.status == "open"))).all()
    lines = []
    if state is not None:
        lines += [f"- {label}: {_said(value)}" for label, value in (("Deal note", state.deal_note), ("Last assessment", state.assessment), ("Answers to the pre-call questions", state.answers), ("Earlier next-meeting prep", unwrap_prep(state.prep))) if value]
    lines += [f"- Open commitment ({row.owner_side}): {_said(row.text)}{f' by {row.due_at:%d %b %Y}' if row.due_at else ''}" for row in commitments]
    return _section(f"The Deal Assistant's read of this deal [{key}]:", lines)


async def block(session: AsyncSession, account: AccountRecord | None, deal: DealRecord | None, registry: Registry, now: datetime) -> str:
    """The agents' read of this account and deal, the rep notes they respect, and what may be said about Beacon, ready for the prompt."""
    parts: list[str] = []
    deal_key = None
    if deal is not None:
        deal_key = f"crm:deal:{deal.id}"
        registry.add(Source(deal_key, "crm", f"Deal: {deal.name}", ref={"type": "deal", "id": str(deal.id)}))
        parts.append(await _deal_read(session, deal, deal_key))
    if account is not None:
        key = f"crm:account:{account.id}"
        registry.add(Source(key, "crm", f"Research and signals: {account.name}", ref={"type": "account", "id": str(account.id)}))
        found = await context_service.research_of(session, account.id, deal.id if deal else None, now) or {}
        parts.append(_sourcing(found, key))
        parts.append(_section("Intent signals, newest first:", [
            f"- {signal.get('date') or signal.get('seen_at') or 'undated'} · {signal.get('type')} ({signal.get('polarity') or 'neutral'}): {_said(signal.get('detail'))}"
            f"{f' · {signal.get("person")}' if signal.get('person') else ''} [{_cited(registry, signal.get('source_url'), str(signal.get('detail') or 'Intent signal'), key)}]"
            for signal in (found.get("signals") or [])[:SIGNALS]
        ]))  # fmt: skip
        parts.append(_section("Events they're at:", [
            f"- {event.get('name')} · {event.get('date') or 'undated'} · {event.get('role') or 'taking part'} [{_cited(registry, event.get('source_url'), str(event.get('name') or 'Event'), key)}]"
            for event in (found.get("events") or [])[:EVENTS]
        ]))  # fmt: skip
        notes = (await stage_notes.for_agents(session, {account.id})).get(account.id, [])
        parts.append(_section("What reps wrote when deals here moved:", [f"- {note.get('date')} to {note.get('to_stage')}: {_said(note.get('reason_category') or '')} {_said(note.get('note') or '')} [{deal_key or key}]" for note in notes[:NOTES]]))
        people = list((await session.scalars(select(ProspectRecord.id).where(ProspectRecord.company_id == account.id))).all())
        pauses = await pause_notes.for_context(session, people)
        parts.append(_section("Campaigns reps paused here:", [f"- {pause.get('reason_label')}: {_said(pause.get('comment') or '')} [{key}]" for pause in pauses[:PAUSES]]))
    facts, _fx = await library.facts_for_run(session)
    parts.append(_section("Beacon's approved facts, the only claims to make about Beacon's security, deployment, data handling and company:", [f"- {_said(fact.get('category') or '')}: {_said(fact.get('claim') or '')}" for fact in facts]))
    proof = []
    for index, point in enumerate((await library.proof_for_run(session))[:PROOF]):
        proof_key = f"knowledge:proof:{index + 1}"
        registry.add(Source(proof_key, "knowledge", f"{point.get('client')}: {point.get('use_case') or point.get('metric') or 'proof point'}", point.get("video_link")))
        proof.append(f"- [{proof_key}] {point.get('client')} ({point.get('industry') or 'any industry'}): {_said(point.get('use_case') or '')} {_said(point.get('metric') or '')} {_said(point.get('impact') or '')}")
    parts.append(_section("Approved proof points:", proof))
    return "\n\n".join(part for part in parts if part)
