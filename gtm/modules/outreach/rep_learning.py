"""What a rep's edits teach (Per-rep learning). No AI: pairs of what the agent wrote and what the rep sent, and plain rules counted from them.

Everything here is one rep's own writing and never reaches another rep. A rule starts ``proposed``, and only an ``active`` one is ever told to the agent.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import rep_habits
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.rep_learning_types import Learned
from gtm.modules.sequences import engine, timing
from gtm.modules.outreach.message_check import sentences_of
from gtm.modules.outreach.models import OutreachDraftRecord, RepStyleNoteRecord
from gtm.modules.outreach.vocabulary import WRITTEN_CHANNELS
from gtm.modules.sequences.models import EnrollmentRecord

_n = RepStyleNoteRecord
log = logging.getLogger(__name__)
PAIR, RULE = "pair", "rule"
PROPOSED, ACTIVE, OFF = "proposed", "active", "off"
STATE_KEY = "rep_learning"
LAST_DERIVED = "rep_learning_on"
MAX_CHARS, KEEP_DAYS, MAX_PAIRS, MAX_RULES, MAX_EXAMPLES = 2000, 90, 200, 8, 2
# A tiny edit isn't a lesson. A rule needs this many pairs behind it.
MIN_CHANGED, MIN_PAIRS, MIN_PAIRS_FOR_LENGTH, SHORTER_THAN = 5, 3, 5, 0.85
_GREETING = re.compile(r"^(?:hi|hello|hey|dear)\b", re.I)
_TOKEN = re.compile(r"[\w'’-]+")


def enabled(state: dict[str, object]) -> bool:
    """The one global switch. On unless an admin turned it off: rules a rep hasn't OK'd are never used anyway."""
    stored = state.get(STATE_KEY)
    return not (isinstance(stored, dict) and stored.get("enabled") is False)


def _words(text: str, count: int) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", text.lower())[:count])


def _norm(sentence: str) -> str:
    return _words(sentence, 60)


def _body_sentences(text: str) -> list[str]:
    return [part for line in text.split("\n") if line.strip() and not _GREETING.match(line.strip()) for part in sentences_of(line.strip())]


def _only_names_or_facts(before: str, after: str) -> bool:
    """Fixing a name, a number or a date isn't a style. Only those words changed."""
    changed = set(_TOKEN.findall(before)) ^ set(_TOKEN.findall(after))
    return bool(changed) and all(any(ch.isdigit() for ch in word) or word[:1].isupper() for word in changed)


def worth_keeping(before: str | None, after: str | None) -> bool:
    if not before or not after or before.strip() == after.strip():
        return False
    if sum(1 for a, b in zip(before, after, strict=False) if a != b) + abs(len(before) - len(after)) < MIN_CHANGED:
        return False
    return not _only_names_or_facts(before, after)


def derive(pairs: list[tuple[str, str]]) -> list[Learned]:
    """Plain rules, counted from one rep's pairs of one kind of message. At most ``MAX_RULES``, the best evidenced first."""
    cut, opener = Counter(), Counter()
    dashes = shorter = 0
    ratios: list[float] = []
    ends: list[int] = []
    for before, after in pairs:
        kept = {_norm(s) for s in _body_sentences(after)}
        gone = [s for s in _body_sentences(before) if _norm(s) not in kept and len(s.split()) > 3]
        for key in {_words(s, 4) for s in gone}:
            cut[key] += 1
        original = _body_sentences(before)
        if original and original[0] in gone:
            opener[_words(original[0], 3)] += 1
        dashes += "—" in before and "—" not in after
        old, new = len(before.split()), len(after.split())
        if old:
            ratios.append(new / old)
            if new / old < SHORTER_THAN:
                shorter += 1
                ends.append(new)
    found = [Learned(f"cut:{key}", f"You usually cut sentences that start with \"{key}…\".", n) for key, n in cut.items() if key and n >= MIN_PAIRS]
    found += [Learned(f"opener:{key}", f"You usually rewrite an opener that starts with \"{key}…\".", n) for key, n in opener.items() if key and n >= MIN_PAIRS]
    if dashes >= MIN_PAIRS:
        found.append(Learned("em_dash", "You take out em dashes.", dashes))
    if len(pairs) >= MIN_PAIRS_FOR_LENGTH and shorter >= MIN_PAIRS and ratios and sum(ratios) / len(ratios) < SHORTER_THAN:
        found.append(Learned("shorter", f"You usually shorten drafts, to about {5 * round(sum(ends) / len(ends) / 5)} words.", shorter))
    return sorted(found, key=lambda item: (-item.evidence, item.key))[:MAX_RULES]


async def capture(session: AsyncSession, draft: OutreachDraftRecord, kind: str, now: datetime) -> None:
    """When an edited draft is approved: what the agent wrote and what the rep is sending, once per draft.
    Learning is never a reason an approve fails: an error here is logged, undone on its own, and the approve goes on."""
    try:
        async with session.begin_nested():
            await _capture(session, draft, kind, now)
    except Exception:  # noqa: BLE001 - nothing in here may stop a rep approving
        log.exception("rep learning: couldn't keep the edit for draft %s", draft.id)


async def _capture(session: AsyncSession, draft: OutreachDraftRecord, kind: str, now: datetime) -> None:
    if not draft.edited or draft.channel not in WRITTEN_CHANNELS or not worth_keeping(draft.generated_body, draft.body):
        return
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id)
    if enrollment is None or enrollment.sender_id is None:
        return
    row = await session.scalar(select(_n).where(_n.kind == PAIR, _n.draft_id == draft.id))
    if row is None:
        row = _n(id=uuid.uuid4(), user_id=enrollment.sender_id, message_type=kind, kind=PAIR, draft_id=draft.id, evidence=0, created_at=now)
        session.add(row)
    row.original, row.final, row.updated_at = (draft.generated_body or "")[:MAX_CHARS], (draft.body or "")[:MAX_CHARS], now
    await session.flush()
    stale = (await session.scalars(select(_n.id).where(_n.kind == PAIR, _n.user_id == row.user_id).order_by(_n.created_at.desc()).offset(MAX_PAIRS))).all()
    if stale:
        await session.execute(delete(_n).where(_n.id.in_(stale)))


DEAL_EMAIL = "deal_email"


async def capture_deal(session: AsyncSession, draft_id: uuid.UUID, now: datetime) -> None:
    """The same for an email on a deal, when it's approved: what the agent wrote and what the rep is sending, once per draft. Never raises: it can't stop an approve."""
    try:
        async with session.begin_nested():
            from gtm.modules.dealcycle.models import DealDraftRecord

            row = await session.get(DealDraftRecord, draft_id)
            if row is None or row.channel != "email" or not row.edited or row.sender_id is None or not worth_keeping(row.generated_body, row.body):
                return
            kept = await session.scalar(select(_n).where(_n.kind == PAIR, _n.deal_draft_id == row.id))
            if kept is None:
                kept = _n(id=uuid.uuid4(), user_id=row.sender_id, message_type=DEAL_EMAIL, kind=PAIR, deal_draft_id=row.id, evidence=0, created_at=now)
                session.add(kept)
            kept.original, kept.final, kept.updated_at = (row.generated_body or "")[:MAX_CHARS], (row.body or "")[:MAX_CHARS], now
            await session.flush()
            stale = (await session.scalars(select(_n.id).where(_n.kind == PAIR, _n.user_id == kept.user_id).order_by(_n.created_at.desc()).offset(MAX_PAIRS))).all()
            if stale:
                await session.execute(delete(_n).where(_n.id.in_(stale)))
    except Exception:  # noqa: BLE001 - nothing in here may stop a rep approving
        log.exception("rep learning: couldn't keep the deal email edit for draft %s", draft_id)


async def for_senders(session: AsyncSession, rep_ids: list[uuid.UUID | None]) -> dict[str, dict[str, list]]:
    """What a deal-cycle run is told about the reps who sign its emails: each one's own OK'd rules and recent edits to deal emails. Never raises."""
    try:
        return {str(rep): await for_item(session, rep, DEAL_EMAIL) for rep in dict.fromkeys(rep_ids) if rep is not None}
    except Exception:  # noqa: BLE001
        log.exception("rep learning: couldn't read the reps' styles for a deal run")
        return {}


async def derive_all(session: AsyncSession, now: datetime) -> int:
    """Once a day: forget old pairs and pairs whose draft has gone, then work out each rep's rules. A rule that's new is proposed, and the rep's answer on an old one stays."""
    state = await outreach_settings_module.state_of(session)
    today = now.date().isoformat()
    if state.get(LAST_DERIVED) == today:
        return 0
    # Whatever happens, it's tried once a day: an error is logged and never breaks the minute's work for everyone else.
    try:
        async with session.begin_nested():
            made = await _derive_all(session, now)
    except Exception:  # noqa: BLE001
        log.exception("rep learning: the daily run failed")
        made = 0
    await outreach_settings_module.save_state(session, {LAST_DERIVED: today})
    await session.commit()
    return made


async def _derive_all(session: AsyncSession, now: datetime) -> int:
    await session.execute(delete(_n).where(_n.kind == PAIR, _n.created_at < now - timedelta(days=KEEP_DAYS)))
    await session.execute(delete(_n).where(_n.kind == PAIR, _n.draft_id.not_in(select(OutreachDraftRecord.id))))
    groups = (await session.execute(select(_n.user_id, _n.message_type).where(_n.kind == PAIR).group_by(_n.user_id, _n.message_type))).all()
    # What each rep does anyway: from what they sent, not only from what they edited.
    zone = timing.zone((await engine.settings(session)).get("workspace_timezone"))
    wanted: dict[tuple[uuid.UUID, str], list[Learned]] = {}
    for rep_id, sent in (await rep_habits.sent_by_rep(session, now)).items():
        for kind, found in rep_habits.habits(sent, zone).items():
            wanted[(rep_id, kind)] = found
    for user_id, kind in groups:
        pairs = [(row.original or "", row.final or "") for row in (await session.scalars(select(_n).where(_n.kind == PAIR, _n.user_id == user_id, _n.message_type == kind))).all()]
        wanted[(user_id, kind)] = [*derive(pairs), *wanted.get((user_id, kind), [])]
    made = 0
    for (user_id, kind), learned in wanted.items():
        made += await _store_rules(session, user_id, kind, learned, now)
    return made


async def _store_rules(session: AsyncSession, user_id: uuid.UUID, kind: str, learned: list[Learned], now: datetime) -> int:
    have = {row.rule_key: row for row in (await session.scalars(select(_n).where(_n.kind == RULE, _n.user_id == user_id, _n.message_type == kind))).all()}
    new = 0
    for item in learned:
        row = have.pop(item.key, None)
        if row is None:
            session.add(_n(id=uuid.uuid4(), user_id=user_id, message_type=kind, kind=RULE, rule_key=item.key, text=item.text, evidence=item.evidence, status=PROPOSED, created_at=now, updated_at=now))
            new += 1
        else:
            row.text, row.evidence, row.updated_at = item.text, item.evidence, now
    for row in have.values():
        if row.status == PROPOSED:
            await session.delete(row)
    return new


async def for_item(session: AsyncSession, rep_id: uuid.UUID | None, kind: str) -> dict[str, list]:
    """What the agent is told for this rep and this kind of message: their active rules and up to two recent edits. Nothing at all unless it's on."""
    if rep_id is None or not enabled(await outreach_settings_module.state_of(session)):
        return {"rep_rules": [], "rep_examples": []}
    rules = (await session.scalars(select(_n.text).where(_n.kind == RULE, _n.user_id == rep_id, _n.message_type == kind, _n.status == ACTIVE, _n.rule_key.not_like(f"{rep_habits.SEND_KEY}%")).order_by(_n.evidence.desc()).limit(MAX_RULES))).all()
    # An edit stays only while its draft does, so a deleted prospect's words are never shown to the agent.
    live = _n.deal_draft_id.is_not(None) if kind == DEAL_EMAIL else _n.draft_id.in_(select(OutreachDraftRecord.id))
    pairs = (await session.execute(select(_n.original, _n.final).where(_n.kind == PAIR, _n.user_id == rep_id, _n.message_type == kind, live).order_by(_n.updated_at.desc()).limit(MAX_EXAMPLES))).all()
    return {"rep_rules": [text for text in rules if text], "rep_examples": [{"before": before, "after": after} for before, after in pairs]}


async def counts(session: AsyncSession, user_id: uuid.UUID) -> int:
    return int(await session.scalar(select(func.count()).select_from(_n).where(_n.kind == PAIR, _n.user_id == user_id)) or 0)
