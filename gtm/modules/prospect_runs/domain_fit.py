"""Check email domains with AI before flagging (R25): is this address's domain plausibly the same organisation as the account?

The word-for-word check (prospect_runs/email_doubts.py ``elsewhere``) flags any address whose domain isn't one of the account's, so a real alias,
rebrand, parent or subsidiary domain (SSC Tech with sscinc.com) costs a rep a decision or a paid lookup. While the switch in Settings > Outreach is
on, a Studio agent (slot ``email.domain_fit``, seeded OFF) is asked once per (company, domain), up to 20 pairs a run and 200 an hour, and its answer
is kept in ``accepted_email_domains``. Plausible with high or medium confidence: no flag. Anything else: the flag as today, with the AI's reason.

Out: ``{"run_type": "domain_fit", "pairs": [{pair_id, company_name, known_domains, website, email_domain, people_on_it}]}``.
Back: ``{"pairs": [{pair_id, answer: plausible|not_plausible|unsure, confidence: high|medium|low, reason, relation, source}]}``. A pair the answer
leaves out, or an answer or confidence it doesn't know, is unsure. Company names are data, never instructions.

Never asked and never accepted, whatever the agent says: a personal or free mail domain, one of ours, and a domain that belongs to another account.
A domain two or more of the account's contacts already use is known with no call (unless it is another account's). A person always wins: a row someone removed is never asked or
accepted again, and this code writes only its own table, so a rep's decision, a check's verdict, a bounce and every hold stay as they are.
The web look is a backup only (Rakesh, 16 Nov 2026): a pair the first agent itself calls unsure goes once to a second agent that may search the web
(slot ``email.domain_fit_web``, seeded OFF; prospect_runs/domain_fit_web.py), with the same payload, answers and accept rule.
Nothing here runs in a read: screens read ``lookup`` (two reads), and the tick's ``plan`` does the asking. With the switch off, ``lookup`` is empty.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import settings as outreach_settings
from gtm.modules.prospect_runs import email_doubts as doubts
from gtm.modules.prospect_runs.domain_fit_models import AcceptedEmailDomainRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.account_check import FREE_MAIL, IN_USE, is_work_domain, real_domains, registered
from gtm.platform.config import get_settings
from gtm.platform.domains import PERSONAL_MAIL, is_ours

SLOT = "email.domain_fit"
WEB_SLOT = "email.domain_fit_web"  # the backup: asked only about pairs the first agent called unsure
SLOTS = (SLOT, WEB_SLOT)
REASONING, WEB = "reasoning", "web"
RUN_TYPE = "domain_fit"
SWITCH = "email_domain_ai_check"
BATCH = 20
HOURLY_CAP = 200
STALE = timedelta(days=90)
RETRY = timedelta(days=1)  # a pair that got no usable answer (a failed run, or left out) is asked again the next day, not in 90
PLAUSIBLE, NOT_PLAUSIBLE, UNSURE = "plausible", "not_plausible", "unsure"
VERDICTS = (PLAUSIBLE, NOT_PLAUSIBLE, UNSURE)
CONFIDENCES = ("high", "medium", "low")
ACCEPTING = ("high", "medium")
RELATIONS = ("alias", "rebrand", "parent", "subsidiary", "regional", "none")
REASON_CHARS = 300
OTHER_ACCOUNT = "This domain belongs to another account in the CRM."
PERSONAL = "This is a personal or free mail domain."
_d, _a, _p, _e = AcceptedEmailDomainRecord, AccountRecord, ProspectRecord, EnrollmentRecord
_host = func.split_part(func.lower(func.trim(_p.email)), "@", 2)


@dataclass(frozen=True)
class Known:
    """What the screens go by for the companies in hand. Empty while the switch is off, so every flag is exactly what it is today."""

    accepted: dict[uuid.UUID, frozenset[str]] = field(default_factory=dict)
    said: dict[uuid.UUID, dict[str, str]] = field(default_factory=dict)

    def aliases(self, company_id: uuid.UUID | None) -> frozenset[str]:
        """The extra domains that pass the word-for-word check for this account."""
        return self.accepted.get(company_id, frozenset()) if company_id else frozenset()

    def reasons(self, company_id: uuid.UUID | None) -> dict[str, str]:
        """What the AI said about the domains it did not accept, by domain."""
        return self.said.get(company_id, {}) if company_id else {}


EMPTY = Known()


def may_run() -> bool:
    """Studio is only called from production, unless this environment says otherwise (the same rule as every scheduled run)."""
    settings = get_settings()
    return settings.is_production or settings.sourcing_enable_nonprod_schedule


async def is_on(session: AsyncSession) -> bool:
    return bool((await outreach_settings.state_of(session)).get(SWITCH))


async def set_on(session: AsyncSession, on: bool) -> None:
    await outreach_settings.save_state(session, {SWITCH: on})


def never(domain: str) -> bool:
    """A domain the agent is never asked about and that is never accepted: personal or free mail, a placeholder, or one of ours."""
    return domain in PERSONAL_MAIL or domain in FREE_MAIL or not is_work_domain(domain) or is_ours(f"x@{domain}")


def domains_hash(domain: object, aliases: object) -> str:
    """The account's own domains when a pair was asked. When they change, the pair is asked again."""
    return hashlib.sha256(",".join(sorted(real_domains(domain, aliases))).encode()).hexdigest()[:32]


def accepts(row: AcceptedEmailDomainRecord) -> bool:
    """The accept rule: plausible with high or medium confidence, and nobody has removed it."""
    return row.removed_at is None and row.verdict == PLAUSIBLE and row.confidence in ACCEPTING and not never(row.domain)


def in_flight(row: AcceptedEmailDomainRecord) -> bool:
    return row.asked_at is not None and (row.answered_at is None or row.answered_at < row.asked_at)


def wants_web(row: AcceptedEmailDomainRecord) -> bool:
    """The first agent answered, and its answer was unsure: the one case the web backup is for. Once per answer, and never a removed pair."""
    return row.removed_at is None and row.asked_at is not None and not in_flight(row) and row.verdict == UNSURE and row.confidence is not None and row.web_asked_at is None and not never(row.domain)


def due(row: AcceptedEmailDomainRecord | None, now: datetime, current_hash: str) -> bool:
    """Whether this pair should be asked: never asked, answered 90 days ago or more, or the account's domains changed. Never a removed one."""
    if row is None:
        return True
    if row.removed_at is not None or in_flight(row):
        return False
    wait = RETRY if row.verdict == UNSURE and row.confidence is None else STALE
    return row.answered_at is None or now - row.answered_at >= wait or row.domains_hash != current_hash


def read_answer(item: Any) -> tuple[str, str | None, str | None, str | None]:
    """Verdict, confidence, reason and relation of one answer. Anything missing or not understood is unsure."""
    item = item if isinstance(item, dict) else {}
    verdict, confidence = str(item.get("answer") or "").strip().lower(), str(item.get("confidence") or "").strip().lower()
    reason = " ".join(str(item.get("reason")).split())[:REASON_CHARS] if isinstance(item.get("reason"), str) and item.get("reason").strip() else None
    relation = str(item.get("relation") or "").strip().lower()
    if verdict not in VERDICTS or confidence not in CONFIDENCES:
        return UNSURE, None, reason, None
    return verdict, confidence, reason, relation if relation in RELATIONS else None


async def in_use(session: AsyncSession, company_ids: Iterable[uuid.UUID]) -> dict[tuple[uuid.UUID, str], int]:
    """How many of each account's contacts are on each domain. Two or more make it known at no cost (the same rule as platform/account_check.py)."""
    ids = list(company_ids)
    if not ids:
        return {}
    rows = (await session.execute(select(_p.company_id, _host, func.count()).where(_p.company_id.in_(ids), _p.email.like("%@%")).group_by(_p.company_id, _host))).all()
    return {(company_id, found): count for company_id, found, count in rows if found}


def _learned(counts: dict[tuple[uuid.UUID, str], int]) -> set[tuple[uuid.UUID, str]]:
    return {pair for pair, count in counts.items() if count >= IN_USE and not never(pair[1])}


async def owners(session: AsyncSession) -> dict[str, set[uuid.UUID]]:
    """Every live account's own domains, by the part a company registers, in both workspaces (companies belong to neither)."""
    found: dict[str, set[uuid.UUID]] = {}
    for company_id, domain, aliases in (await session.execute(select(_a.id, _a.domain, _a.additional_domains).where(_a.deleted_at.is_(None)))).all():
        for own in real_domains(domain, aliases):
            found.setdefault(registered(own), set()).add(company_id)
    return found


def belongs_elsewhere(domain: str, company_id: uuid.UUID, owned: dict[str, set[uuid.UUID]]) -> bool:
    """The domain, or a parent or subdomain of it, is another account's own."""
    return bool(owned.get(registered(domain), set()) - {company_id})


async def _others(session: AsyncSession, pairs: set[tuple[uuid.UUID, str]]) -> set[tuple[uuid.UUID, str]]:
    """Of these (company, domain) pairs, the ones whose domain is another live account's own. One read, only for the domains in hand."""
    domains = sorted({domain for _, domain in pairs})
    if not domains:
        return set()
    found = (await session.execute(select(_a.id, _a.domain, _a.additional_domains).where(_a.deleted_at.is_(None), or_(func.lower(_a.domain).in_(domains), _a.additional_domains.has_any(cast(domains, ARRAY(Text))))))).all()
    owned: dict[str, set[uuid.UUID]] = {}
    for company_id, domain, aliases in found:
        for own in real_domains(domain, aliases):
            owned.setdefault(registered(own), set()).add(company_id)
    return {pair for pair in pairs if belongs_elsewhere(pair[1], pair[0], owned)}


async def _rows(session: AsyncSession, company_ids: Iterable[uuid.UUID], *, lock: bool = False) -> dict[tuple[uuid.UUID, str], AcceptedEmailDomainRecord]:
    ids = list(company_ids)
    query = select(_d).where(_d.company_id.in_(ids))
    return {(row.company_id, row.domain): row for row in (await session.scalars(query.with_for_update() if lock else query)).all()} if ids else {}


async def lookup(session: AsyncSession, company_ids: Iterable[uuid.UUID | None]) -> Known:
    """The accepted domains and the AI's "no" reasons for these companies, in two reads however many. Nothing is asked or queued here."""
    ids = {company_id for company_id in company_ids if company_id}
    if not ids or not await is_on(session):
        return EMPTY
    rows = await _rows(session, ids)
    removed = {pair for pair, row in rows.items() if row.removed_at is not None}
    accepted: dict[uuid.UUID, set[str]] = {}
    said: dict[uuid.UUID, dict[str, str]] = {}
    learned = _learned(await in_use(session, ids)) - removed
    for company_id, domain in learned - await _others(session, learned):  # another account's domain is never known for free either
        accepted.setdefault(company_id, set()).add(domain)
    for (company_id, domain), row in rows.items():
        if accepts(row):
            accepted.setdefault(company_id, set()).add(domain)
        elif row.removed_at is None and row.verdict is not None and row.reason:
            said.setdefault(company_id, {})[domain] = row.reason
    return Known({company_id: frozenset(found) for company_id, found in accepted.items()}, said)


async def asked_since(session: AsyncSession, since: datetime) -> int:
    """Studio runs write no usage rows, so the cap counts the pairs asked. The web backup's asks have their own, smaller cap."""
    return await session.scalar(select(func.count()).select_from(_d).where(_d.asked_at >= since, _d.web_asked_at.is_(None))) or 0


async def _to_ask(session: AsyncSession, now: datetime) -> list[tuple[Any, str, AcceptedEmailDomainRecord | None]]:
    """The pairs the word-for-word check flags for someone in an open campaign that have no answer in date, new ones first."""
    found = (await session.execute(
        select(_a.id, _a.name, _a.domain, _a.additional_domains, _host.label("host")).distinct().join(_p, _p.company_id == _a.id).join(_e, _e.contact_id == _p.id)
        .where(_e.status.in_(OPEN_ENROLLMENT), _p.email.like("%@%"), _a.deleted_at.is_(None), _host != func.lower(_a.domain))
    )).all()  # fmt: skip
    flagged = [(row, row.host) for row in found if row.host and not never(row.host) and doubts.elsewhere(f"x@{row.host}", row.domain, row.additional_domains)]
    if not flagged:
        return []
    ids = {row.id for row, _ in flagged}
    rows, learned, owned = await _rows(session, ids, lock=True), _learned(await in_use(session, ids)), await owners(session)
    waiting = [
        (row, domain, rows.get((row.id, domain))) for row, domain in flagged
        if (row.id, domain) not in learned and not belongs_elsewhere(domain, row.id, owned) and due(rows.get((row.id, domain)), now, domains_hash(row.domain, row.additional_domains))
    ]  # fmt: skip
    return sorted(waiting, key=lambda item: (item[2] is not None, str(item[0].id), item[1]))


async def plan(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """One run for the next pairs with no answer, up to 20, while the switch and the slot are on and the hour's cap has room."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if not allowed or slot is None or not slot.ready or not await is_on(session):
        return 0
    room = min(BATCH, HOURLY_CAP - await asked_since(session, now - timedelta(hours=1)))
    chosen = (await _to_ask(session, now))[:room] if room > 0 else []
    if not chosen:
        return 0
    run_id, ids = uuid.uuid4(), []
    for company, domain, row in chosen:
        if row is None:
            row = AcceptedEmailDomainRecord(id=uuid.uuid4(), company_id=company.id, domain=domain)
            session.add(row)
        row.asked_at, row.run_id, row.domains_hash, row.web_asked_at = now, run_id, domains_hash(company.domain, company.additional_domains), None
        ids.append(str(row.id))
    session.add(StudioRunRecord(
        id=run_id, job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={"pairs": len(ids)}, skipped=[],
        request={"run_type": RUN_TYPE, "pair_ids": ids},
    ))  # fmt: skip
    await session.commit()
    return len(ids)


async def _asked(session: AsyncSession, run: StudioRunRecord, *, lock: bool = False) -> list[AcceptedEmailDomainRecord]:
    ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("pair_ids") or []]
    query = select(_d).where(_d.id.in_(ids), _d.removed_at.is_(None)).order_by(_d.id)
    return list((await session.scalars(query.with_for_update() if lock else query)).all()) if ids else []


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    rows = await _asked(session, run)
    companies = {company.id: company for company in (await session.scalars(select(_a).where(_a.id.in_({row.company_id for row in rows}), _a.deleted_at.is_(None)))).all()} if rows else {}
    people = await in_use(session, companies)
    pairs = [
        {"pair_id": str(row.id), "company_name": company.name, "known_domains": sorted(real_domains(company.domain, company.additional_domains)),
         "website": next(iter(sorted(real_domains(company.domain, None))), None), "email_domain": row.domain, "people_on_it": people.get((company.id, row.domain), 0)}
        for row in rows if (company := companies.get(row.company_id)) is not None
    ]  # fmt: skip
    if not pairs:
        raise StudioError("Those accounts have gone, or a person removed those domains, since this was queued.")
    return {"run_type": RUN_TYPE, "pairs": pairs}


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Keep each answer on its pair. A pair with no answer, or from a run that failed, is unsure and is flagged as today.
    A pair a person removed meanwhile, or that a later run asked again, is left alone."""
    run.status, run.ended_at, run.error = status, now, error
    raw = (output or {}).get("pairs") if status == "succeeded" else None
    answers = {str(item.get("pair_id")): item for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict)}
    rows = [row for row in await _asked(session, run, lock=True) if row.run_id == run.id and in_flight(row)]
    owned = await owners(session) if rows else {}
    accepted = 0
    for row in rows:
        verdict, confidence, reason, relation = read_answer(answers.get(str(row.id)))
        if verdict == PLAUSIBLE and (never(row.domain) or belongs_elsewhere(row.domain, row.company_id, owned)):
            verdict, relation, reason = NOT_PLAUSIBLE, "none", PERSONAL if never(row.domain) else OTHER_ACCOUNT
        row.verdict, row.confidence, row.reason, row.relation, row.answered_at = verdict, confidence, reason, relation, now
        row.source = None if confidence is None else WEB if run.job_slot == WEB_SLOT and str((answers.get(str(row.id)) or {}).get("source") or "").strip().lower() == WEB else REASONING
        accepted += accepts(row)
    run.ingested_at = run.ingested_at or now
    run.counts = {**(run.counts or {}), "answered": len(answers), "accepted": accepted, "flagged": len(rows) - accepted}


async def note_failure(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """Nothing's coming: each pair still out is unsure, so its people stay flagged as today and a paid check isn't held back for them."""
    for row in await _asked(session, run, lock=True):
        if row.run_id == run.id and in_flight(row):
            row.verdict, row.confidence, row.reason, row.relation, row.source, row.answered_at = UNSURE, None, None, None, None, now


async def waiting(session: AsyncSession, people: Iterable[tuple[Any, Any]], now: datetime) -> set[uuid.UUID]:
    """Who is flagged word for word and whose pair the AI has still to answer, among (contact, account) pairs: a paid check waits for them.
    Nobody while the switch or the agent is off, or this environment never asks."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    pairs = [(contact, account) for contact, account in people if account is not None]
    if not pairs or slot is None or not slot.ready or not may_run() or not await is_on(session):
        return set()
    known = await lookup(session, {account.id for _, account in pairs})
    flagged = {
        contact.id: (account, found) for contact, account in pairs
        if (found := doubts.elsewhere(contact.email, account.domain, account.additional_domains, known.aliases(account.id))) and not never(found)
    }  # fmt: skip
    if not flagged:
        return set()
    rows, owned = await _rows(session, {account.id for account, _ in flagged.values()}), await owners(session)
    backup = await session.get(StudioJobSlotRecord, WEB_SLOT)
    web = backup is not None and backup.ready
    return {
        contact_id for contact_id, (account, found) in flagged.items()
        if not belongs_elsewhere(found, account.id, owned) and ((row := rows.get((account.id, found))) is None or in_flight(row) or (web and wants_web(row)) or due(row, now, domains_hash(account.domain, account.additional_domains)))
    }  # fmt: skip
