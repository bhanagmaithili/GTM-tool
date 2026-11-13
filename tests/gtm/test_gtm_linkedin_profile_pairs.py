"""Profile pairs (Rakesh, 13 Nov 2026): a profile's public address with its member id is learned for the rep only when the address is exactly one of THEIR people."""
from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import pairs, tokens, watching
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation, MonitorMessage, ProfilePair, ProfilePairsBody
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import company_for, person, rep_actor
from tests.gtm.test_gtm_watchtower_read_only import _contact, _message_step, _status

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
ACO = "ACoAABcdefghijklmnopqr"
ACO_URL = f"https://www.linkedin.com/in/{ACO}"


def _post(slug: str, member: str = ACO):
    return ProfilePairsBody(pairs=[ProfilePair(public_url=f"https://www.linkedin.com/in/{slug}", member_id=member)])


async def _learned(session):
    return (await session.execute(text("SELECT rep_user_id, address_key, contact_id, kind FROM linkedin_learned_address"))).all()


async def _verdicts(session):
    return [row[0] for row in (await session.execute(text("SELECT verdict FROM linkedin_intake_log WHERE endpoint = 'profile_pairs' ORDER BY row_index"))).all()]


async def _own_person(session, rep, slug="dana-lee", first="Dana", company=None):
    company = company or await company_for(session, rep, name="Acme")
    return await person(session, rep, company, first, linkedin_url=f"https://www.linkedin.com/in/{slug}")


async def test_a_unique_slug_of_the_reps_own_person_is_learned_once(db_session):
    rep = await rep_actor(db_session)
    contact = await _own_person(db_session, rep)
    now = utc_now_naive()
    first = await pairs.take_in(db_session, rep.user_id, _post("dana-lee"), now)
    assert (first.received, first.learned, first.already_known, first.skipped) == (1, 1, 0, 0)
    assert [(r[0], r[1], r[2], r[3]) for r in await _learned(db_session)] == [(rep.user_id, f"/in/{ACO.lower()}", contact, "member_id")]
    second = await pairs.take_in(db_session, rep.user_id, _post("dana-lee"), now)
    assert (second.learned, second.already_known) == (0, 1) and len(await _learned(db_session)) == 1
    assert await _verdicts(db_session) == ["learned", "already_known"]


async def test_an_unknown_slug_writes_nothing(db_session):
    rep = await rep_actor(db_session)
    await _own_person(db_session, rep)
    done = await pairs.take_in(db_session, rep.user_id, _post("nobody-here"), utc_now_naive())
    assert (done.learned, done.skipped) == (0, 1) and await _learned(db_session) == []
    assert await _verdicts(db_session) == ["no_such_address"]


async def test_two_prospects_with_the_slug_are_ambiguous(db_session):
    rep = await rep_actor(db_session)
    await _own_person(db_session, rep, company=await company_for(db_session, rep, name="Acme"))
    await _own_person(db_session, rep, company=await company_for(db_session, rep, name="Globex"))
    done = await pairs.take_in(db_session, rep.user_id, _post("dana-lee"), utc_now_naive())
    assert (done.learned, done.skipped) == (0, 1) and await _learned(db_session) == []
    assert await _verdicts(db_session) == ["ambiguous"]


async def test_a_prospect_that_is_another_reps_is_learned_too_no_ownership_rule_for_now(db_session):
    """Rakesh, 13 Nov: no hard rules on writing for another rep's prospect, until he says so."""
    rep = await rep_actor(db_session)
    other = await rep_actor(db_session)
    await _own_person(db_session, other)
    done = await pairs.take_in(db_session, rep.user_id, _post("dana-lee"), utc_now_naive())
    assert (done.learned, done.skipped) == (1, 0)
    assert await _verdicts(db_session) == ["learned"]


async def test_a_member_id_already_learned_for_someone_else_is_a_conflict_and_changes_nothing(db_session):
    rep = await rep_actor(db_session)
    await _own_person(db_session, rep)
    other = await _own_person(db_session, rep, slug="someone-else", first="Sam", company=await company_for(db_session, rep, name="Globex"))
    await pairs.take_in(db_session, rep.user_id, _post("someone-else"), utc_now_naive())
    done = await pairs.take_in(db_session, rep.user_id, _post("dana-lee"), utc_now_naive())
    assert (done.learned, done.skipped) == (0, 1)
    assert [(r[2]) for r in await _learned(db_session)] == [other]
    assert await _verdicts(db_session) == ["learned", "conflict"]


async def test_a_malformed_member_id_or_slug_is_never_written(db_session):
    rep = await rep_actor(db_session)
    await _own_person(db_session, rep)
    body = ProfilePairsBody(pairs=[
        ProfilePair(public_url="https://www.linkedin.com/in/dana-lee", member_id="ACoshort"), ProfilePair(public_url="https://www.linkedin.com/in/dana-lee", member_id="XYZ" + ACO),
        ProfilePair(public_url=ACO_URL, member_id=ACO), ProfilePair(public_url="https://www.linkedin.com/sales/lead/abc", member_id=ACO),
        ProfilePair(public_url="https://example.com/in/dana-lee", member_id=ACO), ProfilePair(public_url=None, member_id=None),
    ])  # fmt: skip
    done = await pairs.take_in(db_session, rep.user_id, body, utc_now_naive())
    assert (done.received, done.learned, done.skipped) == (6, 0, 6) and await _learned(db_session) == []
    assert await _verdicts(db_session) == ["malformed"] * 6


async def test_another_reps_pair_is_not_used_by_this_reps_monitor_rows(db_session):
    rep = await rep_actor(db_session)
    other = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    await pairs.take_in(db_session, other.user_id, _post("dana-lee"), utc_now_naive())  # the other rep has no such person: nothing learned for anyone
    assert await _learned(db_session) == []
    await db_session.execute(text("INSERT INTO linkedin_learned_address (id, rep_user_id, address_key, contact_id, kind, created_at) VALUES (:i, :r, :k, :c, 'member_id', now())"), {"i": uuid.uuid4(), "r": other.user_id, "k": f"/in/{ACO.lower()}", "c": contact.id})
    now = utc_now_naive() + timedelta(hours=1)
    row = MonitorBody(conversations=[MonitorConversation(person_url=ACO_URL, person_url_kind="member_id", person_name="Zed Unrelated", observed_at=now.isoformat(), messages=[MonitorMessage(direction="sent", sent_label="Today", text="Hi")])])
    result = await watching.monitor(db_session, rep.user_id, row, now)
    assert result.matched == 0 and await _status(db_session, draft.id) != "sent"


async def test_a_learned_pair_settles_the_message_step_by_address_even_when_the_name_does_not_match(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = utc_now_naive() + timedelta(hours=1)
    row = MonitorBody(conversations=[MonitorConversation(person_url=ACO_URL, person_url_kind="member_id", person_name="Zed Unrelated", observed_at=now.isoformat(), messages=[MonitorMessage(direction="sent", sent_label="Today", text="Hi")])])
    assert (await watching.monitor(db_session, rep.user_id, row, now)).matched == 0 and await _status(db_session, draft.id) != "sent"  # no pair: the name does not fit
    await pairs.take_in(db_session, rep.user_id, _post(contact.linkedin_url.rsplit("/", 1)[1]), utc_now_naive())
    result = await watching.monitor(db_session, rep.user_id, row, now)
    assert (result.matched, result.cleared) == (1, 1) and await _status(db_session, draft.id) == "sent"
    verdict = (await db_session.execute(text("SELECT verdict, verdict_detail FROM linkedin_intake_log WHERE endpoint = 'monitor' ORDER BY received_at DESC, row_index LIMIT 1"))).one()
    assert tuple(verdict) == ("matched", "learned")  # by address (find), not by_name_queue


@pytest.fixture
async def watchtower(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


async def test_the_endpoint_needs_the_token_answers_200_with_counts_and_never_500_on_junk(db_session, watchtower):
    rep = await rep_actor(db_session)
    await _own_person(db_session, rep)
    assert (await watchtower.post("/api/v1/linkedin/profile-pairs", json={"pairs": []})).status_code == 401
    assert (await watchtower.post("/api/v1/linkedin/profile-pairs", json={"pairs": []}, headers={"Authorization": "Bearer nope"})).status_code == 401
    token, _ = tokens.issue(rep.user_id, utc_now_naive())
    headers = {"Authorization": f"Bearer {token}", "X-Beacon-Client": "watchtower/0.4.13"}
    good = await watchtower.post("/api/v1/linkedin/profile-pairs", json={"pairs": [{"public_url": "https://www.linkedin.com/in/dana-lee", "member_id": ACO}]}, headers=headers)
    assert good.status_code == 200 and good.json() == {"received": 1, "learned": 1, "already_known": 0, "skipped": 0}
    junk = await watchtower.post("/api/v1/linkedin/profile-pairs", json={"pairs": [{"public_url": 5, "member_id": None}, {"x": 1}, {"public_url": "%%%", "member_id": "ACo" + "é" * 20}], "extra": 1}, headers=headers)
    assert junk.status_code in (200, 422) and (junk.status_code == 422 or junk.json()["skipped"] == 3)
    too_many = await watchtower.post("/api/v1/linkedin/profile-pairs", json={"pairs": [{"public_url": "x", "member_id": "y"}] * 21}, headers=headers)
    assert too_many.status_code == 422
