"""Finding FAQ suggestions without spending credits: a client's question in a reply, and how the rep answered it, kept only when nothing in them names a person.

Only mail that a connected, synced mailbox logged against a prospect we track. A mailbox on the not-synced list is never read. Anything the checks are unsure about is dropped.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import notify, words
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.outreach import settings as outreach_settings_module

log = logging.getLogger(__name__)
LAST_RUN = "faq_suggested_on"
LAST_FOUND = "faq_suggested_found"  # how many the last daily step added, kept beside LAST_RUN so Settings can say when it last looked
LAST_ERROR = "faq_suggested_error"  # why the last daily step failed (short text), cleared by the next clean run, so a failure never reads as "found 0"
MAX_ERROR = 300
LOOKBACK_DAYS, KEEP_DAYS, MIN_ASKED, LONG_ANSWER, MAX_NEW, MAX_ANSWERS = 14, 90, 2, 300, 20, 3
_s, _f = FaqSuggestionRecord, FaqRecord

_REPLIES = text("""
SELECT a.id, a.content, a.contact_id, a.created_at, a.metadata->>'gmail_thread_id' AS thread, a.metadata->>'synced_by_user_id' AS synced_by,
       c.first_name, c.last_name, co.name AS company, co.domain AS domain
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


async def _candidates(session: AsyncSession, now: datetime) -> list[tuple[uuid.UUID, str, str]]:
    """(source activity, a question, the rep's cleaned answer), for question-like replies that were answered."""
    skip = {str(user) for user in await privacy.unsynced_users(session)}
    found: list[tuple[uuid.UUID, str, str]] = []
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
        found.extend((row["id"], question, answer) for question in words.questions_in(row["content"]) if words.is_clean(question, identity, strict=True))
    return found


async def run(session: AsyncSession, now: datetime) -> int:
    """Once a day. Groups near-identical questions and proposes those asked in two or more threads, or answered at length, that aren't already an FAQ or a suggestion. Never raises."""
    state = await outreach_settings_module.state_of(session)
    today = now.date().isoformat()
    if state.get(LAST_RUN) == today:
        return 0
    error: str | None = None
    try:
        async with session.begin_nested():
            made = await _suggest(session, now)
    except Exception as failure:  # noqa: BLE001 - the daily step must never stop the tick
        log.exception("faq: the daily suggestion step failed")
        made, error = 0, f"{type(failure).__name__}: {failure}".strip(" :")[:MAX_ERROR]
    await outreach_settings_module.save_state(session, {LAST_RUN: today, LAST_FOUND: made, LAST_ERROR: error})
    if made:
        await notify.tell(session, now)
    await session.commit()
    return made


async def last_checked(session: AsyncSession) -> tuple[str, int, str | None] | None:
    """(the day the daily step last ran, how many it found, why it failed or None), or None when it has never run."""
    state = await outreach_settings_module.state_of(session)
    return (str(state[LAST_RUN]), int(state.get(LAST_FOUND) or 0), str(state[LAST_ERROR]) if state.get(LAST_ERROR) else None) if state.get(LAST_RUN) else None


async def _suggest(session: AsyncSession, now: datetime) -> int:
    await session.execute(text("DELETE FROM faq_suggestion WHERE status = 'pending' AND created_at < :old"), {"old": now - timedelta(days=KEEP_DAYS)})
    known = [q for (q,) in (await session.execute(text("SELECT question FROM faq WHERE status = 'approved' UNION SELECT question FROM faq_suggestion WHERE question <> ''"))).all()]
    dismissed = [k for (k,) in (await session.execute(text("SELECT question_key FROM faq_suggestion WHERE status = 'dismissed'"))).all()]
    groups: list[dict] = []
    for activity_id, question, answer in await _candidates(session, now):
        for group in groups:
            if words.same_question(group["question"], question):
                group["sources"].add(activity_id)
                if answer not in group["answers"] and len(group["answers"]) < MAX_ANSWERS:
                    group["answers"].append(answer)
                if len(answer) > len(group["answer"]):
                    group["answer"] = answer
                break
        else:
            groups.append({"question": question, "answer": answer, "answers": [answer], "sources": {activity_id}})
    made = 0
    for group in sorted(groups, key=lambda g: -len(g["sources"])):
        asked = len(group["sources"])
        if made >= MAX_NEW or (asked < MIN_ASKED and len(group["answer"]) < LONG_ANSWER):
            continue
        if any(words.same_question(group["question"], other) for other in known) or words.key_of(group["question"]) in dismissed:
            continue
        session.add(_s(id=uuid.uuid4(), question=group["question"][:300], rep_answer=group["answer"], answers=group["answers"], review_for=words.review_reasons(group["answer"]), workspace="sales", question_key=words.key_of(group["question"]), source_activity_id=sorted(group["sources"], key=str)[0], asked_count=asked, status="pending", created_at=now))
        known.append(group["question"])
        made += 1
    return made
