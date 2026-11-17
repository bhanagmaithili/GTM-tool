"""Call mentions: topics, competitors and questions read from what a meeting already stores (X-8's input). Nothing of the call's text is kept beyond short strings."""
from __future__ import annotations

from datetime import timedelta
import uuid

from sqlalchemy import func, select, text

from gtm.modules.call_mentions import competitors, mentions_for_window, refresh, rules
from gtm.modules.call_mentions.models import CallMentionRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account

SUMMARY = "They compared us with Acme Corp on pricing. Is SOC 2 report available? Next quarter go-live matters. Can you integrate with Workday and what about Acme Corp support?"


async def _meeting(db, account, at, **columns):
    values = {"status": "completed", "meeting_type": "discovery", "manually_linked": False, "is_internal": False, "created_at": utc_now_naive(), "scheduled_at": at, "workspace": "sales", **columns}
    return await insert_row(db, "meetings", title="Call", company_id=account, **values)


async def _battlecard(db, name):
    await db.execute(text("INSERT INTO battlecards (id, category, competitor, response, title, trigger, is_active, created_at, updated_at) VALUES (gen_random_uuid(), 'competitor', :n, 'x', 'x', 'x', true, now(), now())"), {"n": name})


def test_rules_read_topics_competitors_and_questions_without_keeping_the_text():
    found = rules.read([SUMMARY], ["Acme Corp"])
    keys = {(m.topic, m.competitor, bool(m.question)) for m in found}
    assert ("pricing", "Acme Corp", False) in keys and ("security", "", True) in keys and ("integration", "Acme Corp", True) in keys  # the question names the competitor, so it carries it
    assert all(len(m.question) <= rules.QUESTION_MAX for m in found) and all(m.topic in {*rules.TOPICS, rules.GENERAL, ""} for m in found)
    long = "Is " + "x" * 300 + "?"
    assert len(rules.read([long], [])[0].question) <= rules.QUESTION_MAX
    assert sum(bool(m.question) for m in rules.read(["A one? B two? C three? D four? E five?"], [])) <= rules.QUESTIONS_PER_MEETING
    assert rules.competitor_in("we use acmecorp now", ["Acme"]) == ""  # whole words only


async def test_a_window_reads_sales_and_partner_meetings_idempotently_and_never_fills_the_quote(db_session):
    await _battlecard(db_session, "Acme Corp")
    sales, partner = await make_account(db_session, name="Sales Co", domain="sales.example"), await make_account(db_session, name="Partner Co", domain="partner.example")
    now = utc_now_naive()
    await _meeting(db_session, sales, now - timedelta(days=2), ai_summary=SUMMARY)
    await _meeting(db_session, partner, now - timedelta(days=3), ai_summary=SUMMARY, workspace="partner")
    await _meeting(db_session, sales, now - timedelta(days=60), ai_summary=SUMMARY)  # outside the window
    await _meeting(db_session, sales, now - timedelta(days=1), ai_summary=None, next_steps=None)  # nothing stored
    await db_session.commit()
    first = await mentions_for_window(db_session, 30)
    assert {row["kind"] for row in first} == {"sales", "partner"} and {row["account"] for row in first} == {"a customer"}  # neither has an approved fact: no name goes out
    assert {row["quote_excerpt"] for row in first} == {""}
    assert any(row["competitor"] == "Acme Corp" and row["topic"] == "pricing" for row in first)
    assert set(first[0]) >= {"date", "account", "kind", "topic", "competitor", "question", "quote_excerpt"}
    count = await db_session.scalar(select(func.count()).select_from(CallMentionRecord))
    assert await refresh(db_session, 30) == 0 and await db_session.scalar(select(func.count()).select_from(CallMentionRecord)) == count  # idempotent
    assert len(await mentions_for_window(db_session, 30)) == len(first)


async def test_a_title_only_summary_is_not_read_and_a_new_provider_adds_names(db_session):
    account = await make_account(db_session, name="Zed", domain="zed.example")
    await _meeting(db_session, account, utc_now_naive() - timedelta(days=1), ai_summary="Call")  # the sync wrote the title
    await db_session.commit()
    assert await mentions_for_window(db_session, 30) == []

    async def extra(_session):
        return ["Globex"]

    competitors.register(extra)
    try:
        assert "Globex" in await competitors.names(db_session)
    finally:
        competitors._readers.remove(extra)


async def test_the_account_goes_out_under_the_approved_facts_rule_for_all_three_cases(db_session):
    from gtm.modules.client_facts.models import ClientFactRecord as Fact

    named = await make_account(db_session, name="Keka HR", domain="keka.example")
    hidden = await make_account(db_session, name="Zenith Pay", domain="zenith.example")
    bare = await make_account(db_session, name="Bare Inc", domain="bare.example")
    for account, is_named, stands_in in ((named, True, None), (hidden, False, "a UK payroll provider")):
        db_session.add(Fact(id=uuid.uuid4(), account_id=account, named=is_named, anonymised_name=stands_in, claim="Cut setup to 4 weeks", status="approved"))
    now = utc_now_naive()
    for account, who in ((named, "Keka HR"), (hidden, "Zenith Pay"), (bare, "Bare Inc")):
        await _meeting(db_session, account, now - timedelta(days=1), ai_summary=f"They asked about pricing. Is {who} ready for SOC 2?")
    await db_session.commit()
    rows = await mentions_for_window(db_session, 30)
    by_account = {row["account"] for row in rows}
    assert by_account == {"Keka HR", "a UK payroll provider", "a customer"}  # named: real name; anonymised: its stand-in; no fact: a customer
    assert not any("Zenith" in (row["question"] or "") or "Bare Inc" in (row["question"] or "") for row in rows)  # a hidden name is scrubbed out of the question too
    assert any("Keka HR" in (row["question"] or "") for row in rows if row["account"] == "Keka HR")  # a named one is left as it is
    assert all("account_id" not in row and row["quote_excerpt"] == "" for row in rows)  # no id to look a name up with, no quote
