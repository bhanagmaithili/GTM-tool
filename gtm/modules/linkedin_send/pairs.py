"""Profile pairs (Rakesh, 13 Nov 2026): Watchtower 0.4.13 posts a profile's public address with its member id when a rep opens it.

The member id is learned for this rep (suggestions.learn, never replace) only when the PUBLIC address matches exactly one prospect and that prospect is one of the rep's own people,
and the id is not already learned for someone else. Matching by name is never used. A later Messaging row with that member id then matches by address in Matcher.find, before by-name.
Nothing else is written. One intake-log row per pair; never answers 500.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import intake_log, suggestions, watching
from gtm.modules.linkedin_send.intake_log import Row, text
from gtm.modules.linkedin_send.matcher import Matcher, public_address
from gtm.modules.linkedin_send.read_schemas import ProfilePair, ProfilePairsBody, ProfilePairsResult
from gtm.modules.linkedin_send.seen import public_not_available
from gtm.modules.watchtower.matching import person_key

log = logging.getLogger(__name__)
ENDPOINT = "profile_pairs"
MEMBER = re.compile(r"^ACo[A-Za-z0-9_-]{12,}$")
LEARNED, KNOWN, CONFLICT, MALFORMED, NO_ADDRESS, AMBIGUOUS, NOT_OWN = "learned", "already_known", "conflict", "malformed", "no_such_address", "ambiguous", "not_own"


def _valid(pair: ProfilePair) -> tuple[str, str] | None:
    """(public address key, member id key) or None when either is malformed."""
    member = (pair.member_id or "").strip()
    if not MEMBER.match(member) or public_address(pair.public_url) is None or public_not_available(pair.public_url, None):
        return None
    public_key, member_key = person_key(pair.public_url), person_key(f"https://www.linkedin.com/in/{member}")
    return (public_key, member_key) if public_key and member_key and public_key != member_key else None


async def _one(session: AsyncSession, rep_id: uuid.UUID, matcher: Matcher, pair: ProfilePair, now: datetime) -> tuple[str, uuid.UUID | None]:
    keys = _valid(pair)
    if keys is None:
        return MALFORMED, None
    found = await matcher.find(pair.public_url, None, None)  # the public address only: never a name
    if found is None or matcher.reason != "address":
        return (AMBIGUOUS if matcher.reason == "two_prospects_one_address" else NO_ADDRESS), None
    if not await matcher.is_own(found):
        return NOT_OWN, found
    member_key = keys[1]
    known = (await suggestions.learned_for(session, rep_id, {member_key})).get(member_key)
    if known is not None:
        return (KNOWN if known == found else CONFLICT), found
    await suggestions.learn(session, rep_id, found, member_key, "member_id", now)
    return LEARNED, found


async def take_in(session: AsyncSession, rep_id: uuid.UUID, body: ProfilePairsBody, now: datetime) -> ProfilePairsResult:
    rep = await watching.heard(session, rep_id, now)
    result = ProfilePairsResult(received=len(body.pairs))
    matcher = Matcher(session, rep_id)
    try:
        async with session.begin_nested():
            await matcher.prime([pair.public_url for pair in body.pairs])
    except Exception:  # noqa: BLE001
        log.exception("couldn't prime the matcher for a profile-pairs post")
    logged: list[Row] = []
    for pair in body.pairs:
        payload = {"address": text(pair.public_url), "member_id": text(pair.member_id)}
        try:
            async with session.begin_nested():
                verdict, contact_id = await _one(session, rep_id, matcher, pair, now)
        except Exception:  # noqa: BLE001
            log.exception("couldn't take in one profile pair")
            verdict, contact_id = "error", None
        if verdict == CONFLICT:
            log.warning("profile pair: a member id is already learned for a different prospect; nothing changed (rep %s)", rep_id)
        if verdict == LEARNED:
            result.learned += 1
        elif verdict == KNOWN:
            result.already_known += 1
        else:
            result.skipped += 1
        logged.append(Row(payload, verdict, None, contact_id, "profile"))
    try:
        async with session.begin_nested():
            await intake_log.record(session, rep_id, watching.client_of(rep), ENDPOINT, logged)
    except Exception:  # noqa: BLE001
        log.exception("couldn't log a profile-pairs post")
    await session.commit()
    return result
