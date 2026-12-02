"""Repurposing list for the LinkedIn slots: what was published in the last two weeks (blogs, case studies, pages, newsletters; never a post, a draft or something with no address), each with up to two approved facts of a named customer, and the people who recorded topics. Read only."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from gtm.modules.author_voice.models import AuthorVoiceRecord
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import published
from tests.gtm.factories import make_user

NOW = datetime(2026, 12, 2, 9, 0)


def _piece(title, *, kind="article", posted=NOW - timedelta(days=2), url="https://beacon.li/blog/x", live=False, facts=()):
    return Piece(id=uuid.uuid4(), kind=kind, title=title, status="approved", posted_at=posted, posted_url=url, publish_state="live" if live else "none", fact_ids=[str(f) for f in facts])


async def test_only_recent_published_pieces_with_an_address_are_listed_newest_first(db_session):
    old, mid, new = _piece("Old blog", posted=NOW - timedelta(days=20)), _piece("Case study", kind="case_study", posted=NOW - timedelta(days=9)), _piece("New blog")
    db_session.add_all([old, mid, new, _piece("A post", kind="post"), _piece("No address", url=None), _piece("Not posted", posted=None)])
    await db_session.flush()
    out = await published.find(db_session, NOW)
    assert [(i.title, i.kind, i.published_on) for i in out.items] == [("New blog", "article", "2026-11-30"), ("Case study", "case_study", "2026-11-23")] and out.window_days == 14


async def test_a_website_piece_that_is_live_counts_and_its_facts_leave_out_an_anonymised_customer(db_session):
    named = Fact(id=uuid.uuid4(), customer_name="Acme", named=True, kind="number", claim="Acme cut go-live time by 40%", status="approved")
    hidden = Fact(id=uuid.uuid4(), customer_name="Secretco", named=False, kind="number", claim="Secretco Pay cut cycle time by 40%", status="approved")
    draft = Fact(id=uuid.uuid4(), customer_name="Draftco", named=True, kind="number", claim="Draftco saved 3 weeks", status="draft")
    site = _piece("Pillar", kind="page", posted=None, url=None, live=True, facts=[named.id, hidden.id, draft.id])
    site.live_url, site.publish_checked_at = "https://beacon.li/pillar", NOW - timedelta(days=1)
    db_session.add_all([named, hidden, draft, site])
    await db_session.flush()
    out = await published.find(db_session, NOW)
    assert [(i.url, i.facts) for i in out.items] == [("https://beacon.li/pillar", ["Acme cut go-live time by 40%"])]


async def test_people_are_the_active_ones_with_those_who_recorded_topics_first(db_session):
    deepak, nobody = await make_user(db_session, role="marketing", name="Deepak"), await make_user(db_session, role="marketing", name="Nobody")
    db_session.add_all([AuthorVoiceRecord(user_id=deepak, topics=["AI engineering", "Data pipelines"], samples=[], notes=""), AuthorVoiceRecord(user_id=nobody, topics=[], samples=[], notes="")])
    await db_session.flush()
    out = await published.find(db_session, NOW)
    names = [(p.name, p.topics) for p in out.people if p.name in ("Deepak", "Nobody")]
    assert names == [("Deepak", ["AI engineering", "Data pipelines"]), ("Nobody", [])]
