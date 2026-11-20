"""Blog articles (row 3, A3-2): the Blog template's Draft step is the content pipeline's (approved facts and the Checker) once Rakesh's agent switch is on, and an article's '## FAQ' is split into up to five question and answer pairs for the website.
Nothing is sent or posted; Studio is never called."""
from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content import faq
from gtm.modules.content_sequences import agent, runner
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import _marketer, _on, _slots

TEMPLATES = "/api/v2/content-sequence-templates"
SEQUENCES = "/api/v2/content-sequences"
PIECES = "/api/v2/content-pieces"
MARKETING = {workspace.HEADER: "marketing"}


def test_the_faq_is_split_into_question_and_answer_pairs_and_the_body_is_never_changed():
    body = "# Title\nIntro.\n## FAQ\n### What is X?\nX is a thing.\n\n**Is it safe?**\nA: Yes.\nReally.\nQ: Cost?\nFree.\n## Next steps\n### Not a question?\nNo.\n"
    before = body
    assert faq.split(body) == [{"question": "What is X?", "answer": "X is a thing."}, {"question": "Is it safe?", "answer": "Yes.\nReally."}, {"question": "Cost?", "answer": "Free."}]
    assert body == before


def test_the_faq_split_copes_with_a_missing_empty_or_odd_section():
    assert faq.split(None) == [] and faq.split("") == [] and faq.split("## Intro\ntext") == []
    assert faq.split("## FAQ\n") == [] and faq.split("## FAQ\n### Only a question?\n") == []  # nothing, or a question with no answer
    assert faq.split("## Faq\n### q?\na") == [{"question": "q?", "answer": "a"}]  # any case
    assert faq.split("## Frequently asked questions\n### q?\na") == [{"question": "q?", "answer": "a"}]
    assert faq.split("# FAQ\n### q?\na") == [] and faq.split("#### FAQ\n### q?\na") == []  # only a level 2 or 3 heading starts it
    assert faq.split("## FAQ\n### one\nfirst\n## FAQ\n### two\nsecond") == [{"question": "one", "answer": "first"}]  # a second FAQ section is not read
    assert faq.split("```\n## FAQ\n### q?\na\n```") == []  # inside a code fence
    assert faq.split("## FAQ\n### q?\n```\n## not a heading\n```\nlast") == [{"question": "q?", "answer": "```\n## not a heading\n```\nlast"}]
    assert faq.split("## FAQ\n**Bold?** and more\ntext") == []  # a bold lead-in on a longer line is not a question line


def test_at_most_five_pairs_are_returned():
    many = "## FAQ\n" + "".join(f"### Question {i}?\nAnswer {i}.\n" for i in range(9))
    out = faq.split(many)
    assert len(out) == 5 and out[0]["question"] == "Question 0?" and out[4]["answer"] == "Answer 4."


async def test_an_articles_detail_carries_the_faq_pairs_and_no_other_kind_does(api, db_session):
    _, mine = await _marketer(db_session)
    body = "Intro.\n## FAQ\n### Why?\nBecause.\n"
    article = (await api.post(PIECES, headers=mine, json={"title": "Blog", "kind": "article", "body": body})).json()
    got = (await api.get(f"{PIECES}/{article['id']}", headers=mine)).json()
    assert got["faq_items"] == [{"question": "Why?", "answer": "Because."}] and got["body"] == body
    post = (await api.post(PIECES, headers=mine, json={"title": "Post", "kind": "post", "body": body})).json()
    assert (await api.get(f"{PIECES}/{post['id']}", headers=mine)).json()["faq_items"] == []
    plain = (await api.post(PIECES, headers=mine, json={"title": "No faq", "kind": "article", "body": "Just text."})).json()
    assert (await api.get(f"{PIECES}/{plain['id']}", headers=mine)).json()["faq_items"] == []


async def test_nobody_outside_marketing_reads_a_piece_or_its_faq(api, db_session):
    _, mine = await _marketer(db_session)
    article = (await api.post(PIECES, headers=mine, json={"title": "Blog", "kind": "article", "body": "## FAQ\n### Why?\nBecause."})).json()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        who = bearer(token_for(await make_user(db_session, role=role), role))
        assert (await api.get(f"{PIECES}/{article['id']}", headers=who)).status_code == 403
        assert (await api.get(f"{PIECES}/{article['id']}", headers={**who, workspace.HEADER: "partner"})).status_code == 403


async def _blog_sequence(api, db_session, *, agent_on: bool, start: str = "2026-11-16"):
    owner, mine = await _marketer(db_session)
    head, theirs = await _marketer(db_session, "marketing_head")
    admin = await make_user(db_session, role="admin")
    admin_h = {**bearer(token_for(admin, "admin")), **MARKETING}
    await _slots(db_session)
    await _on(api, admin_h, agent_on=agent_on)
    made = await api.post(f"{TEMPLATES}/blog_articles/create", headers=mine, json={"channel": "Blog articles", "start_date": start})
    assert made.status_code == 201, made.text
    await db_session.execute(text("UPDATE content_sequences SET persona = 'Head of Implementation', motion = 'M2 - mid-market' WHERE id = :id"), {"id": made.json()["id"]})  # the Brief agent needs both: a template-made sequence has none until a person writes them
    return made.json(), mine, theirs, head, admin_h


async def test_the_blog_template_names_the_pipeline_only_while_the_agent_switch_is_on(api, db_session):
    off, *_ = await _blog_sequence(api, db_session, agent_on=False)
    assert all(s["agent"] is None for s in off["step_list"])  # as before: a person drafts
    on, *_ = await _blog_sequence(api, db_session, agent_on=True, start="2026-11-23")  # another start date: the same date would return the draft already made
    assert [(s["kind"], s["agent"]) for s in on["step_list"]] == [("theme_request", None), ("agent", "pipeline"), ("review", None), ("approve", None), ("publish", None)]
    pillar = await api.post(f"{TEMPLATES}/pillar_pages/create", headers=(await _marketer(db_session))[1], json={"channel": "Pillar pages", "start_date": "2026-11-16"})
    assert all(s["agent"] is None for s in pillar.json()["step_list"])  # only the Blog template names an agent


async def test_a_blog_run_goes_to_the_pipeline_as_an_article_and_its_faq_shows_on_the_piece(api, db_session):
    seq, mine, theirs, head, _ = await _blog_sequence(api, db_session, agent_on=True)
    sid = seq["id"]
    await api.patch(f"{SEQUENCES}/{sid}", headers=mine, json={"approver_id": str(head)})
    assert (await api.post(f"{SEQUENCES}/{sid}/submit", headers=mine)).status_code == 200
    assert (await api.post(f"{SEQUENCES}/{sid}/approve", headers=theirs)).status_code == 200
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = (await api.get(f"{SEQUENCES}/{sid}", headers=mine)).json()["runs"][0]
    await api.patch(f"{SEQUENCES}/runs/{run['id']}", headers=mine, json={"theme": "Why onboarding takes 14 weeks"})
    await runner.sweep(db_session, date(2026, 11, 18))
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1 and queued[0].job_slot == agent.PIPELINE_SLOT and queued[0].request["stage"] == "draft"
    payload = await agent.build(db_session, queued[0], datetime(2026, 11, 18))
    assert payload["format"] == "article" and payload["request"]["asset_type"] == "article" and payload["theme"] == "Why onboarding takes 14 weeks" and payload["nothing_is_sent"] is True
    assert "approved_facts" in payload and "client_permissions" in payload  # the central facts, not the agent's own
    body = "We cut onboarding.\n## FAQ\n### How long?\nSix weeks.\n### Who pays?\nNobody extra.\n"
    out = json.dumps({"status": "succeeded", "draft": {"title": "Onboarding in 6 weeks", "body": body}, "check": ["facts ok"]})
    await agent.finish(db_session, queued[0], status="succeeded", output=out, error=None, now=datetime(2026, 11, 18, 9))
    run = (await api.get(f"{SEQUENCES}/{sid}", headers=mine)).json()["runs"][0]
    piece = (await api.get(f"{PIECES}/{run['piece_id']}", headers=mine)).json()
    assert piece["kind"] == "article" and piece["status"] == "draft" and piece["posted_url"] is None  # with its author first
    assert piece["faq_items"] == [{"question": "How long?", "answer": "Six weeks."}, {"question": "Who pays?", "answer": "Nobody extra."}]
    assert (await db_session.execute(text("SELECT count(*) FROM content_pieces WHERE posted_url IS NOT NULL"))).scalar() == 0  # nothing posted
