"""The Brief check: a draft against its slot brief (length, the Keyword Inclusion Guide, call to action). Warn only; it reads and writes nothing."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.content import brief_check
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from tests.gtm.test_gtm_content_plan_research import BASE, _team

FILL = " ".join(["implementation work moves forward with clear steps and owners"] * 30)
LONG = f"""# Why SaaS implementations run late

SaaS implementation delays start early. {FILL}

## What slows SaaS implementation delays down and go-live

{FILL}

## Closing thoughts

Teams that plan well beat SaaS implementation delays. Book a demo to see how.
"""
RANGE = (200, 120_000)


def _piece(**kw) -> Piece:
    return Piece(**{"id": uuid.uuid4(), "kind": "article", "title": "SaaS implementation delays: why they happen", "body": LONG, "status": "draft", **kw})


def _by_key(result):
    return {r.key: r for r in result.rows}


def test_a_long_draft_with_the_primary_keyword_everywhere_and_the_cta_meets_the_brief():
    brief = {"keyword_source": "hand", "hand_keywords": ["SaaS implementation delays", "go-live"], "cta": "Book a demo"}
    out = brief_check.evaluate(_piece(), brief, [], RANGE)
    rows = _by_key(out)
    assert rows["length"].status == "pass" and rows["primary"].status == "pass" and rows["secondary"].status == "pass" and rows["cta"].status == "pass"
    assert out.has_brief and out.summary == "4 of 4 checks met the brief."


def test_a_missing_primary_keyword_says_where_it_is_missing_and_a_missing_secondary_and_cta_warn():
    brief = {"keyword_source": "hand", "hand_keywords": ["time to value", "onboarding automation"], "cta": "Book a demo"}
    out = brief_check.evaluate(_piece(body=LONG.replace("Book a demo to see how.", "Thanks for reading.").replace("SaaS implementation delays", "slow rollouts")), brief, [], RANGE)
    rows = _by_key(out)
    assert rows["primary"].status == "warn" and "missing from the title, the first 100 words, a subheading, the last paragraph" in rows["primary"].detail
    assert rows["secondary"].status == "warn" and "onboarding automation" in rows["secondary"].detail
    assert rows["cta"].status == "warn"


def test_the_approved_research_set_uses_its_high_priority_keyword_as_primary_and_a_post_needs_it_once():
    approved = [{"keyword": "onboarding automation", "priority": "medium"}, {"keyword": "SaaS implementation delays", "priority": "high"}]
    brief = {"keyword_source": "approved_set", "cta": None}
    out = brief_check.evaluate(_piece(kind="post", title="", body="SaaS implementation delays cost teams weeks. " * 5), brief, approved, (0, 0))
    rows = _by_key(out)
    assert rows["primary"].status == "pass" and "“SaaS implementation delays”" in rows["primary"].detail
    assert rows["secondary"].status == "warn" and rows["cta"].status == "na" and "length" not in rows


def test_length_outside_the_range_warns_with_the_count_and_a_piece_cta_counts():
    out = brief_check.evaluate(_piece(body="Too short.", cta_text="Book a demo"), {"cta": "Book a demo"}, [], (200, 1000))
    rows = _by_key(out)
    assert rows["length"].status == "warn" and "below the allowed 200 to 1,000" in rows["length"].detail and rows["cta"].status == "pass"
    assert rows.get("keywords") is not None and rows["keywords"].status == "na"


def test_matching_ignores_case_and_punctuation_and_needs_the_words_in_order():
    assert brief_check.has("Why SaaS-implementation DELAYS happen!", "saas implementation delays")
    assert not brief_check.has("delays in implementation", "implementation delays")
    assert not brief_check.has("anything", "")


async def test_a_piece_made_from_a_slot_is_checked_against_its_brief_and_a_loose_one_only_for_length(api, db_session):
    raghav, *_ = await _team(db_session)
    piece, loose = _piece(), _piece(title="Loose piece")
    db_session.add_all([piece, loose])
    await db_session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key="blog articles", slot_state="triggered", period_start=date(2026, 12, 8), publish_on=date(2026, 12, 8), piece_id=piece.id,
              brief={"keyword_source": "approved_set", "cta": "Book a demo"})
    db_session.add(run)
    await db_session.flush()
    db_session.add(ResearchSet(id=uuid.uuid4(), run_id=run.id, state="approved", keywords=[{"keyword": "SaaS implementation delays", "priority": "high"}]))
    await db_session.commit()
    got = (await api.get(f"/api/v2/content-pieces/{piece.id}/brief-check", headers=raghav[1])).json()
    assert got["has_brief"] is True and {r["key"]: r["status"] for r in got["rows"]}["primary"] == "pass" and len(got["guide"]) == 4
    other = (await api.get(f"/api/v2/content-pieces/{loose.id}/brief-check", headers=raghav[1])).json()
    assert other["has_brief"] is False and [r["key"] for r in other["rows"]] == ["length"] and "not made from a Plan slot" in other["summary"]
