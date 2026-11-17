"""Approved facts (P-27): which facts the Brief agent gets. A piece's account has its own; else the customer the words name; else all usable ones, newest first, at most 40, and the run says so.
Only approved, unexpired facts. Studio is never called."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.client_facts import brief
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content_sequences import agent, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run


async def _approved(api, mine, theirs, account=None, *, claim="Cut setup to 4 weeks", customer=None, **more):
    body = {"claim": claim, "value": "4 weeks", "source_url": f"{SOURCE}/{uuid.uuid4().hex[:6]}", **more}
    body.update({"account_id": str(account)} if account else {"customer_name": customer})
    made = await api.post(URL, headers=mine, json=body)
    assert made.status_code == 201, made.text
    assert (await api.post(f"{URL}/{made.json()['id']}/approve", headers=theirs)).status_code == 200
    return made.json()["id"]


async def test_only_usable_facts_go_and_a_customer_named_in_the_words_picks_its_facts(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    keka, darwin = await make_account(db_session, name="Keka HR"), await make_account(db_session, name="Darwinbox")
    k1, k2 = await _approved(api, mine, theirs, keka, claim="Keka went live in 4 weeks"), await _approved(api, mine, theirs, keka, claim="Keka cut tickets 30%")
    d1 = await _approved(api, mine, theirs, darwin, claim="Darwinbox rolled out in 6 weeks")
    await api.post(URL, headers=mine, json={"account_id": str(keka), "claim": "still a draft", "value": "1", "source_url": SOURCE})  # a draft is never sent
    expired = await _approved(api, mine, theirs, keka, claim="old one", expires_on=(date.today() + timedelta(days=30)).isoformat())
    await db_session.execute(text("UPDATE client_facts SET expires_on = '2020-01-01' WHERE id = :id"), {"id": expired})
    await db_session.commit()

    by_name = await brief.for_brief(db_session, None, "Why Keka HR switched")
    assert {str(f.id) for f in by_name.facts} == {k1, k2} and by_name.note is None and not by_name.truncated
    by_account = await brief.for_brief(db_session, darwin, "anything")
    assert [str(f.id) for f in by_account.facts] == [d1]


async def test_with_no_account_and_no_match_all_usable_facts_go_newest_first_and_the_run_says_so(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    first = await _approved(api, mine, theirs, customer="Abrigo", claim="Abrigo first")
    second = await _approved(api, mine, theirs, customer="Encore", claim="Encore second")
    await db_session.execute(text("UPDATE client_facts SET updated_at = now() + interval '1 hour' WHERE id = :id"), {"id": second})
    await db_session.commit()
    got = await brief.for_brief(db_session, None, "Pillar 1: What is implementation automation?")
    assert [str(f.id) for f in got.facts] == [second, first] and got.note == brief.NO_MATCH


async def test_the_cap_is_applied_and_reported(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    for number in range(3):
        await _approved(api, mine, theirs, customer=f"Customer {number}", claim=f"Claim {number}")
    got = await brief.for_brief(db_session, None, "nothing matches", cap=2)
    assert len(got.facts) == 2 and got.truncated is True
    assert (await db_session.scalar(select(Fact.id).limit(1))) is not None


async def test_a_run_with_no_account_sends_facts_in_the_payload_and_writes_the_note(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    await _approved(api, mine, theirs, customer="Abrigo", claim="Abrigo went live in 6 weeks")
    sid, _, owner, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, owner, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=owner, json={"theme": "Pillar 1"})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=owner)
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    sent = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert [f["text"].split(" (")[0] for f in sent["approved_facts"]] == ["Abrigo went live in 6 weeks"] and sent["approved_facts_truncated"] is False
    assert sent["approved_facts_note"] == brief.NO_MATCH
    row = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    assert "No customer matched: all approved facts sent." in row.agent_message
    await agent.build(db_session, studio, datetime(2026, 11, 18))  # building again does not repeat the note
    assert row.agent_message.count("No customer matched") == 1
