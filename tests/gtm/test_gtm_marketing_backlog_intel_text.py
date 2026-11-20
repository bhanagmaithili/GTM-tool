"""Backlog walk fix 60: an idea's text is cut at a word end, never mid-word; only an approved, unexpired fact backs an idea."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.marketing_backlog import intel


def test_text_over_the_limit_is_cut_at_a_word_end_with_an_ellipsis():
    text = "Teams cut delivery time and saw an 88% reduction in configuration effort across projects"
    out = intel._text(text, 60)
    assert out is not None and len(out) <= 60 and out.endswith("…")
    assert not out.rstrip("…").endswith("configura")  # never mid-word
    assert out.rstrip("…").split()[-1] in text.split()


def test_text_within_the_limit_is_unchanged_and_empty_is_none():
    assert intel._text("  short  ", 60) == "short"
    assert intel._text("   ", 60) is None and intel._text(None, 60) is None


async def test_only_an_approved_unexpired_fact_backs_an_idea(db_session):
    def fact(status: str, expires: date | None):
        return ClientFactRecord(id=uuid.uuid4(), customer_name="Acme", claim="88% reduction in configuration effort", value="88%", status=status, expires_on=expires)

    good, draft, expired = fact("approved", None), fact("draft", None), fact("approved", date.today() - timedelta(days=1))
    db_session.add_all([good, draft, expired])
    await db_session.commit()
    kept, gone = await intel._known_facts(db_session, [str(good.id), str(draft.id), str(expired.id), str(uuid.uuid4())])
    assert kept == [str(good.id)] and gone == 3
