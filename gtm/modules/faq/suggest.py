"""Finding FAQ suggestions without spending credits: a client's question in a reply, and how the rep answered it, kept only when nothing in them names a person.

Only mail that a connected, synced mailbox logged against a prospect we track. A mailbox on the not-synced list is never read. Anything the checks are unsure about is dropped.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import meeting_parse, meetings_source, notify, words
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.platform import workspace

log = logging.getLogger(__name__)
LAST_RUN = "faq_suggested_on"
LAST_SOURCES = "faq_suggested_sources"  # per source: {"email": {"found": n, "error": None}, "meetings": {...}}; a source that threw says why, and the other still ran
LAST_FOUND = "faq_suggested_found"  # how many the last daily step added, kept beside LAST_RUN so Settings can say when it last looked
LAST_ERROR = "faq_suggested_error"  # why the last daily step failed (short text), cleared by the next clean run, so a failure never reads as "found 0"
MAX_ERROR = 300
LOOKBACK_DAYS, KEEP_DAYS, MIN_ASKED, LONG_ANSWER, MAX_NEW, MAX_ANSWERS = 14, 90, 2, 300, 20, 3
SINGLE_VIA = "single_call"  # added_via of a suggestion asked once (the meeting rule's second path), so the reviewer sees it
SHARED = "both"  # one FAQ list for everyone: a found suggestion shows in Sales and in Partnerships, and what is approved from it is used by both
MIXED = "_mixed"  # added_via suffix when the sources were Partnerships' and Sales' together: it goes to both sets of reviewers (audience.py)
PARTNER_ONLY = "_partner"  # added_via suffix when every source was a Partnerships reply or call (a free-text field: no migration)
_s, _f = FaqSuggestionRecord, FaqRecord

_REPLIES = text("""
SELECT a.id, a.content, a.contact_id, a.created_at, a.metadata->>'gmail_thread_id' AS thread, a.metadata->>'synced_by_user_id' AS synced_by,
       c.first_name, c.last_name, co.name AS company, co.domain AS domain,
       COALESCE((SELECT d.workspace FROM outreach_draft d WHERE d.id::text = a.metadata->>'draft_id'),
                (SELECT e.workspace FROM enrollments e WHERE e.contact_id = c.id ORDER BY e.enrolled_at DESC LIMIT 1), 'sales') AS ws
FROM activities a JOIN contacts c ON c.id = a.contact_id LEFT JOIN companies co ON co.id = c.company_id
WHERE a.type = 'email' AND a.metadata->>'event_type' = 'reply_received' AND a.created_at >= :since AND a.content IS NOT NULL AND a.metadata->>'gmail_thread_id' IS NOT NULL
ORDER BY a.created_at
""")
_ANSWER = text("""
SELECT b.content, u.name AS rep_name FROM activities b LEFT JOIN users u ON u.id = b.created_by_id
WHERE b.type = 'email' AND b.contact_id = :contact AND b.metadata->>'gmail_thread_id' = :thread AND b.created_at > :after
  AND COALESCE(b.metadata->>'event_type', '') <> 'reply_received' AND b.metadata->>'synced_by_user_id' = :synced AND b.content IS NOT NULL
ORDER BY b.created_at LIMIT 1
""")


async def _candidates(session: AsyncSession, now: datetime, partner: set[uuid.UUID] | None = None) -> list[tuple[uuid.UUID, str, str, uuid.UUID | None]]:
    """(source activity, a question, the rep's cleaned answer, the activity to link), for question-like replies that were answered. Sales and Partnerships replies alike (a reply belongs to its campaign's workspace, else the person's latest one); ``partner`` gets the ids of the Partnerships ones."""
    skip = {str(user) for user in await privacy.unsynced_users(session)}
    found: list[tuple[uuid.UUID, str, str, uuid.UUID | None]] = []
    for row in (await session.execute(_REPLIES, {"since": now - timedelta(days=LOOKBACK_DAYS)})).mappings().all():
        if not row["synced_by"] or row["synced_by"] in skip:
            continue
        answered = (await session.execute(_ANSWER, {"contact": row["contact_id"], "thread": row["thread"], "after": row["created_at"], "synced": row["synced_by"]})).mappings().first()
        if answered is None:
            continue
        identity = words.identity_words(row["first_name"], row["last_name"], row["company"], (row["domain"] or "").split(".")[0], answered["rep_name"])
        answer = words.answer_of(answered["content"])
        if len(answer) < words.MIN_ANSWER or not words.is_clean(answer, identity, strict=False):
            continue
        if partner is not None and row["ws"] in (workspace.PARTNER,):
            partner.add(row["id"])
        found.extend((row["id"], question, answer, row["id"]) for question in words.questions_in(row["content"]) if words.is_clean(question, identity, strict=True))
    return found


async def run(session: AsyncSession, now: datetime) -> int:
    """Once a day. Groups near-identical questions and proposes those asked in two or more threads, or answered at length, that aren't already an FAQ or a suggestion. Never raises."""
    state = await outreach_settings_module.state_of(session)
    today = now.date().isoformat()
    if state.get(LAST_RUN) == today:
        return 0
    try:
        async with session.begin_nested():
            report = await _suggest(session, now)
    except Exception as error:  # noqa: BLE001 - the daily step must never stop the tick
        log.exception("faq: the daily suggestion step failed")
        report = {name: {"found": 0, "error": _why(error)} for name in SOURCES}
    made = sum(int(part["found"]) for part in report.values())
    await outreach_settings_module.save_state(session, {LAST_RUN: today, LAST_FOUND: made, LAST_SOURCES: report, LAST_ERROR: _summary(report)})
    if made:
        await notify.tell(session, now)
    await session.commit()
    return made


async def last_checked(session: AsyncSession) -> tuple[str, int, str | None] | None:
    """(the day the daily step last ran, how many it found, why it failed or None), or None when it has never run."""
    state = await outreach_settings_module.state_of(session)
    return (str(state[LAST_RUN]), int(state.get(LAST_FOUND) or 0), str(state[LAST_ERROR]) if state.get(LAST_ERROR) else None) if state.get(LAST_RUN) else None


def _summary(report: dict[str, dict]) -> str | None:
    """The overall error kept for older readers: None on a clean run, the one error when every source failed the same way (the whole step), else 'meetings failed: ..' joined."""
    failed = {name: str(part["error"]) for name, part in report.items() if part.get("error")}
    if not failed:
        return None
    if len(failed) == len(report) and len(set(failed.values())) == 1:
        return next(iter(failed.values()))[:MAX_ERROR]
    return "; ".join(f"{name} failed: {why}" for name, why in failed.items())[:MAX_ERROR]


def _why(error: Exception) -> str:
    return f"{type(error).__name__}: {str(error)[:120]}".strip(": ")


COUNT_KEYS = ("calls", "no_turns", "cut", "notes_text", "tldv", "cut_at_cap", "partner_calls")  # the per-call counts a source keeps from its last run


async def last_extras(session: AsyncSession) -> dict[str, dict]:
    """Plain per-source counts beyond found/error (meetings: calls read, which text each was read from, calls with no turns, calls still cut at the cap, Partnerships calls, the extractor's method and note)."""
    saved = (await outreach_settings_module.state_of(session)).get(LAST_SOURCES) or {}
    return {name: {**{k: int(v) for k, v in part.items() if k in COUNT_KEYS}, **{k: str(v) for k, v in part.items() if (k, v) != ("method", "rules") and k in ("method", "note") and v}} for name, part in saved.items() if isinstance(part, dict)}


async def last_sources(session: AsyncSession) -> list[tuple[str, int, str | None]]:
    """(source, found, why it failed or None) from the last run, in the order the sources run. Empty before the first run with sources."""
    saved = (await outreach_settings_module.state_of(session)).get(LAST_SOURCES) or {}
    return [(name, int(saved[name].get("found") or 0), saved[name].get("error")) for name in SOURCES if isinstance(saved.get(name), dict)]


async def _email(session: AsyncSession, now: datetime) -> tuple[list[tuple[uuid.UUID, str, str, uuid.UUID | None]], dict]:
    partner: set[uuid.UUID] = set()
    return await _candidates(session, now, partner), {"partner": partner}


async def _meetings(session: AsyncSession, now: datetime) -> tuple[list[tuple[uuid.UUID, str, str, uuid.UUID | None]], dict]:
    reading = await meetings_source.read(session, now)
    sources = reading.sources()
    extras = {"calls": reading.calls, "no_turns": reading.no_turns, "cut": reading.cut, "notes_text": sources["notes_text"], "tldv": sources["tldv"], "cut_at_cap": sources["cut_at_cap"], "partner_calls": reading.partner_calls, "partner": reading.partner, "method": reading.method, "note": reading.note}
    return [(c.call, c.question, c.answer, c.link) for c in reading.found], extras


# name -> (reader, what a suggestion records in added_via: empty for email, as before, and whether the meeting rules apply)
SOURCES: dict[str, tuple] = {"email": (_email, None, False), "meetings": (_meetings, "meeting", True)}


async def _suggest(session: AsyncSession, now: datetime) -> dict[str, dict]:
    await session.execute(text("DELETE FROM faq_suggestion WHERE status = 'pending' AND created_at < :old"), {"old": now - timedelta(days=KEEP_DAYS)})
    known = [q for (q,) in (await session.execute(text("SELECT question FROM faq WHERE status = 'approved' UNION SELECT question FROM faq_suggestion WHERE question <> ''"))).all()]
    dismissed = [k for (k,) in (await session.execute(text("SELECT question_key FROM faq_suggestion WHERE status = 'dismissed'"))).all()]
    report: dict[str, dict] = {}
    total = 0
    origins: dict[uuid.UUID, uuid.UUID] = {}  # each suggestion made now -> the email or call it was found in, to date it
    for name, (reader, via, strict) in SOURCES.items():
        try:
            async with session.begin_nested():
                found, extra = await reader(session, now)
                partner = extra.pop("partner", set())
                made = _propose(session, now, found, known, dismissed, via, MAX_NEW - total, strict, partner, origins)
            report[name] = {"found": made, "error": None, **extra}
            total += made
        except Exception as error:  # noqa: BLE001 - one source failing must not stop the other
            log.exception("faq: the %s source failed", name)
            report[name] = {"found": 0, "error": _why(error)}
    await _date_sources(session, origins)
    return report


async def _date_sources(session: AsyncSession, origins: dict[uuid.UUID, uuid.UUID] | None = None) -> None:
    """When the email or call a suggestion came from happened: the email's or the meeting's own date for the ones just made, and, for older ones still without it, the activity they point at."""
    for suggestion, origin in (origins or {}).items():
        await session.execute(text(
            "UPDATE faq_suggestion SET source_at = COALESCE((SELECT a.created_at FROM activities a WHERE a.id = :origin), (SELECT m.scheduled_at FROM meetings m WHERE m.id = :origin)) WHERE id = :id AND source_at IS NULL"
        ), {"id": suggestion, "origin": origin})
    await session.execute(text("UPDATE faq_suggestion s SET source_at = a.created_at FROM activities a WHERE a.id = s.source_activity_id AND s.source_at IS NULL"))


def _propose(session: AsyncSession, now: datetime, found: list[tuple[uuid.UUID, str, str, uuid.UUID | None]], known: list[str], dismissed: list[str], via: str | None, room: int, meeting_rules: bool = False, partner: set[uuid.UUID] | None = None, origins: dict[uuid.UUID, uuid.UUID] | None = None) -> int:
    """Groups near-identical questions and adds those asked in two or more threads or calls, or answered at length, that are new. ``sources`` counts distinct emails or calls. Email: asked twice, or an answer of 300+ characters. Meetings: asked in two calls; or asked once with a rep answer of 25+ words (labelled single_call, at most 5 a day); there is no character door."""
    groups = words.group_questions(found, MAX_ANSWERS)
    made = singles = 0
    for group in sorted(groups, key=lambda g: -len(g["sources"])):
        asked = len(group["sources"])
        once = asked < MIN_ASKED
        if made >= room or (once and not meeting_rules and len(group["answer"]) < LONG_ANSWER):
            continue
        if once and meeting_rules and meeting_parse.single_call_ok(group["answer"], singles) is False:
            continue
        if any(words.same_question(group["question"], other) for other in known) or words.key_of(group["question"]) in dismissed:
            continue
        first = sorted(group["sources"], key=str)[0]
        suggestion = uuid.uuid4()
        if origins is not None:
            origins[suggestion] = first
        session.add(_s(id=suggestion, question=group["question"][:300], rep_answer=group["answer"], answers=group["answers"], review_for=words.review_reasons(group["answer"]), workspace=SHARED, question_key=words.key_of(group["question"]), source_activity_id=group["links"][first], asked_count=asked, status="pending", created_at=now, added_via=_origin(SINGLE_VIA if once and meeting_rules else via, group["sources"], partner)))
        known.append(group["question"])
        made += 1
        singles += bool(once and meeting_rules)
    return made


def _origin(via: str | None, sources: set[uuid.UUID], partner: set[uuid.UUID] | None) -> str | None:
    """``email_partner``, ``meeting_partner`` or ``single_call_partner`` when every email or call behind a suggestion was Partnerships'; ``_mixed`` when some were and some were not (both reviewer sets see it); otherwise unchanged."""
    if not (partner and sources and set(sources) & partner):
        return via
    return f"{via or 'email'}{PARTNER_ONLY if set(sources) <= partner else MIXED}"
