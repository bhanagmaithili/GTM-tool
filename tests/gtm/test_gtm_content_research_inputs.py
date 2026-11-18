"""Studio's comparison drafter refuses to write without research about the rival, so the CRM sends `research` and `competitor_research` built from what it has (the idea's evidence and notes, the source library, the author's pasted Research
notes) and a comparison run without the rival and the pasted research waits and says "add research notes" instead of failing at Studio. An article and a page drafted before any research key existed and still never wait: their `research` is
the items there are, or an empty list. Studio is never called."""
from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from gtm.integrations.studio import StudioError
from gtm.modules.content_sequences import agent, research_inputs, runner
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import BASE, _marketer, _on, _setup, _slots, _the_run

PIECES = "/api/v2/content-pieces"
NOTES = "Beacon's rival launched an implementation tool in 2026.\nhttps://example.com/launch\n\nThe rival's pricing page lists per-seat plans.\nhttps://example.com/pricing"


async def _waiting_run(api, db_session, kind, theme="A theme"):
    sid, owner, mine, theirs, admin = await _setup(api, db_session)
    await db_session.execute(text("UPDATE content_sequences SET piece_kind = :k WHERE id = :id"), {"k": kind, "id": sid})
    await db_session.commit()
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": theme})
    return sid, mine, admin, run


def test_pasted_notes_become_one_item_per_block_with_the_first_address_as_its_url():
    items = research_inputs.notes_items(NOTES, source="author's research notes")
    assert [i["url"] for i in items] == ["https://example.com/launch", "https://example.com/pricing"]
    assert items[0]["title"] == "Beacon's rival launched an implementation tool in 2026." and "per-seat" in items[1]["summary"] and items[0]["source"] == "author's research notes"
    assert research_inputs.notes_items("", source="x") == [] and research_inputs.notes_items("  \n\n  ", source="x") == []


def test_an_ideas_evidence_is_one_item_each_and_its_brief_is_not_research():
    idea = SimpleNamespace(title="Why implementations slip", why_now="Q4 plans are set", audience="Heads of services", angle="the handoff", target_phrase="implementation handoff",
                           evidence=[{"source": "call", "ref": "https://example.com/call", "excerpt": "Buyers said the handoff is where it slips."}, {"source": "note", "ref": "", "excerpt": ""}])
    evidence, brief = research_inputs.idea_items(idea)
    assert len(evidence) == 1 and evidence[0]["url"] == "https://example.com/call" and "handoff" in evidence[0]["summary"]
    assert len(brief) == 1 and "Why now: Q4 plans are set" in brief[0]["summary"] and "Audience: Heads of services" in brief[0]["summary"]
    assert research_inputs.idea_items(None) == ([], [])


async def test_an_article_with_no_idea_and_no_notes_runs_exactly_as_before_with_an_empty_research_list(api, db_session):
    sid, mine, _, run = await _waiting_run(api, db_session, "article")
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"  # an article has drafted without any research: it never waits
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert got["format"] == "article" and got["research"] == [] and got["competitor_research"] == []  # the keys are there, as empty lists (Studio's own default)


async def test_an_article_with_research_notes_is_queued_and_the_call_carries_them_as_research(api, db_session):
    sid, mine, _, run = await _waiting_run(api, db_session, "article")
    assert run["piece_id"]
    saved = await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"research_notes": NOTES})
    assert saved.status_code == 200 and saved.json()["research_notes"] == NOTES
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert got["format"] == "article" and got["request"]["asset_type"] == "article"
    assert [i["url"] for i in got["research"] if i["source"] == "author's research notes"] == ["https://example.com/launch", "https://example.com/pricing"]
    assert got["competitor_research"] == []  # an article's notes are its research; the competitor list is for a comparison page


async def test_a_comparison_page_needs_the_rival_and_the_pasted_research_and_sends_them_as_competitor_research(api, db_session):
    sid, mine, _, run = await _waiting_run(api, db_session, "comparison_page", "Beacon vs a rival")
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "waiting" and "name the competitor" in after["agent_message"] and "Research notes" in after["agent_message"]
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "Rival Co"})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    still = await _the_run(api, mine, sid)
    assert still["agent_state"] == "waiting" and "name the competitor" not in still["agent_message"] and "Research notes" in still["agent_message"]  # the rival alone isn't enough
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"research_notes": NOTES})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert got["format"] == "comparison" and got["request"]["asset_type"] == "comparison" and got["competitor"] == "Rival Co"
    assert [i["url"] for i in got["competitor_research"]] == ["https://example.com/launch", "https://example.com/pricing"]


async def test_clearing_the_comparisons_notes_after_queueing_stops_the_call_before_studio(api, db_session):
    _, mine, _, run = await _waiting_run(api, db_session, "comparison_page", "Beacon vs a rival")
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"competitor": "Rival Co", "research_notes": NOTES})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"research_notes": ""})
    with pytest.raises(StudioError, match="research notes"):
        await agent.build(db_session, studio, datetime(2026, 11, 18))


async def test_an_ideas_evidence_goes_in_as_research_for_an_article(api, db_session, monkeypatch):
    sid, mine, _, run = await _waiting_run(api, db_session, "article")
    idea = SimpleNamespace(title="Why implementations slip", why_now="Q4 plans are set", audience=None, angle=None, target_phrase=None, evidence=[{"source": "call", "ref": "https://example.com/call", "excerpt": "The handoff is where it slips."}])

    async def fake(session, found):
        return idea

    monkeypatch.setattr(research_inputs, "idea_of", fake)
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert [i["source"] for i in got["research"]][:2] == ["backlog idea evidence", "backlog idea"] and got["research"][0]["url"] == "https://example.com/call"


async def test_a_page_with_nothing_to_send_as_research_runs_as_before_with_an_empty_list(api, db_session):
    sid, mine, _, run = await _waiting_run(api, db_session, "page", "Pillar 1")
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"  # Pillar drafted before any research key existed: it never waits
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert got["format"] == "page" and got["research"] == [] and got["competitor_research"] == []


async def test_a_page_with_notes_on_its_run_is_queued_and_carries_them_as_research(api, db_session):
    sid, mine, _, run = await _waiting_run(api, db_session, "page", "Pillar 1")
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"notes": "Buyers say the handoff is where it slips. https://example.com/call"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    got = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert got["format"] == "page" and [i["source"] for i in got["research"]] == ["idea notes"] and "handoff" in got["research"][0]["summary"] and got["competitor_research"] == []


def test_a_source_library_entry_that_says_something_becomes_a_research_item_and_an_empty_one_does_not():
    assert research_inputs.library_items([{"source_id": "s", "title": "T", "summary": "S", "url": "https://x.example"}, {"source_id": "e", "title": "empty", "summary": " ", "url": ""}]) == [
        {"title": "T", "url": "https://x.example", "summary": "S", "source": "source library"}
    ]


async def test_only_the_author_or_an_admin_can_save_research_notes_and_only_marketing_sees_them(api, db_session):
    sid, mine, admin, run = await _waiting_run(api, db_session, "article")
    other, theirs = await _marketer(db_session)
    assert (await api.patch(f"{PIECES}/{run['piece_id']}", headers=theirs, json={"research_notes": NOTES})).status_code == 403  # another marketer
    assert (await api.patch(f"{PIECES}/{run['piece_id']}", headers=admin, json={"research_notes": NOTES})).status_code == 200  # an admin
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.patch(f"{PIECES}/{run['piece_id']}", headers=headers, json={"research_notes": NOTES})).status_code == 403, (role, headers.get(workspace.HEADER))
            assert (await api.get(f"{PIECES}/{run['piece_id']}", headers=headers)).status_code == 403, (role, headers.get(workspace.HEADER))


async def test_research_notes_are_tidied_capped_and_kept_off_other_kinds(api, db_session):
    _, mine, _, run = await _waiting_run(api, db_session, "article")
    saved = await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"research_notes": "  one  \r\n\r\n\r\n\r\n two  "})
    assert saved.json()["research_notes"] == "one\n\ntwo"
    assert (await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"research_notes": None})).json()["research_notes"] is None  # cleared
    other, headers = await _marketer(db_session)
    post = await api.post(PIECES, headers=headers, json={"kind": "post", "title": "A post"})
    changed = await api.patch(f"{PIECES}/{post.json()['id']}", headers=headers, json={"research_notes": "ignored"})
    assert changed.status_code == 200 and changed.json()["research_notes"] is None  # a post has no research notes


@pytest.mark.parametrize("kind", ["listing", "page", "article", "comparison_page"])
async def test_a_periods_notes_and_references_go_first_in_research_for_every_kind_with_their_addresses(db_session, kind):
    run = SimpleNamespace(id=None, notes="G2 rating 4.6 out of 5, 31 reviews.\n\nNo Capterra rating yet.", references="https://www.g2.com/products/beacon/reviews\n\nhttps://example.com/other")
    got = await research_inputs.for_run(db_session, run, None, kind, [{"title": "Lib", "summary": "Library words", "url": "https://lib.example.com"}])
    first = got["research"][:4]
    assert [i["source"] for i in first] == ["idea notes", "idea notes", "period references", "period references"]
    assert "4.6 out of 5" in first[0]["summary"] and [i["url"] for i in first[2:]] == ["https://www.g2.com/products/beacon/reviews", "https://example.com/other"]
    assert any(i["title"] == "Lib" for i in got["research"][4:])


async def test_a_run_with_no_notes_or_references_adds_nothing(db_session):
    got = await research_inputs.for_run(db_session, SimpleNamespace(id=None, notes=None, references=None), None, "listing", None)
    assert got == {"research": [], "competitor_research": []}


def test_the_brief_reads_the_references_in_words_after_the_notes():
    assert agent._notes_and_references(SimpleNamespace(notes="Verified: 4.6", references="https://g2.example/x")) == "Verified: 4.6\n\nReferences: https://g2.example/x"
    assert agent._notes_and_references(SimpleNamespace(notes="Only notes", references=None)) == "Only notes"
    assert agent._notes_and_references(SimpleNamespace(notes=None, references=" ")) is None
