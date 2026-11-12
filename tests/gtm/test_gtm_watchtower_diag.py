"""What a rep's Watchtower says about itself is kept as words only, for 30 days, capped, and shown to whoever runs LinkedIn sending."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from app.api.v1.endpoints import linkedin_send as routes
from gtm.modules.linkedin_send import diag, views
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord, LinkedInWatchtowerDiagRecord
from gtm.modules.linkedin_send.schemas import DiagBody, DiagEvent, SendHealth
from gtm.modules.watchtower import queue as sales_nav_queue
from tests.gtm.factories import make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 5, 12, 0)
_d = LinkedInWatchtowerDiagRecord


def event(**fields) -> DiagEvent:
    return DiagEvent(**{"at": "2026-11-05T11:59:00Z", "kind": "verify", "page": "messaging", "result": "not_found", "detail": "no invite on page", "v": "2", **fields})


async def rows(session):
    return (await session.scalars(select(_d).order_by(_d.at))).all()


async def test_only_words_are_kept_message_content_and_addresses_are_not(db_session):
    rep = await make_user(db_session, role="ae", name="Dana")
    body = DiagBody(version="watchtower/0.3.8", events=[
        event(),
        event(kind="Sent Message!", page="Hi Jane, great post about your launch", result="OK", detail="saw https://www.linkedin.com/in/jane-doe and jane@acme.com in the box"),
    ])  # fmt: skip

    done = await routes.linkedin_diag(body, db_session, rep)

    assert (done.received, done.kept, done.refused) == (2, 2, 0)
    first, second = await rows(db_session)
    assert (first.kind, first.page, first.result, first.detail, first.v, first.version) == ("verify", "messaging", "not_found", "no invite on page", "2", "0.3.8")
    # A sentence isn't a word: the page is dropped, the kind falls back to other, and addresses come out of the detail.
    assert (second.kind, second.page, second.result, second.detail) == ("other", None, "ok", "saw and in the box")
    assert (await db_session.get(LinkedInSendRepRecord, rep)).watchtower_version == "0.3.8"


async def test_a_long_detail_is_cut_and_a_rep_is_capped_at_200_an_hour(db_session):
    rep = await make_user(db_session, role="ae", name="Dana")
    await routes.linkedin_diag(DiagBody(events=[event(detail="x" * 400)]), db_session, rep)
    assert len((await rows(db_session))[0].detail) == diag.MAX_DETAIL
    for _ in range(4):
        await routes.linkedin_diag(DiagBody(events=[event() for _ in range(50)]), db_session, rep)
    done = await routes.linkedin_diag(DiagBody(events=[event(), event()]), db_session, rep)
    assert (done.kept, done.refused) == (0, 2)  # 200 are in this hour already: the fourth batch was cut at 49
    assert await db_session.scalar(select(func.count()).select_from(_d)) == diag.PER_HOUR


async def test_thirty_days_on_each_write_and_in_the_nightly_purge(db_session):
    rep, other = await make_user(db_session, role="ae", name="Dana"), await make_user(db_session, role="ae", name="Omar")
    old = NOW - timedelta(days=31)
    for who in (rep, other):
        await db_session.execute(text("INSERT INTO linkedin_watchtower_diag (id, rep_user_id, at, kind, created_at) VALUES (gen_random_uuid(), :u, :at, 'old', :at)"), {"u": who, "at": old})
    await diag.take_in(db_session, rep, DiagBody(events=[event()]), routes.when, NOW)
    assert sorted(row.kind for row in await rows(db_session)) == ["old", "verify"]  # this rep's old one went; the other's stays
    assert await diag.purge(db_session, NOW) == 1
    assert [row.kind for row in await rows(db_session)] == ["verify"]
    assert callable(sales_nav_queue.diag.purge)  # the nightly Watchtower job runs it


async def test_health_stores_the_version_and_the_overview_shows_events_to_editors_only(db_session):
    rep = await make_user(db_session, role="ae", name="Dana")
    await routes.linkedin_health(SendHealth(type="captcha", detail="LinkedIn asked", version="watchtower/0.3.8"), db_session, rep)
    await routes.linkedin_diag(DiagBody(events=[event(at="2026-11-05T11:00:00Z", kind="start"), event()]), db_session, rep)
    await db_session.commit()

    editor = (await views.overview(db_session, can_edit=True, now=NOW)).people
    viewer = (await views.overview(db_session, can_edit=False, now=NOW)).people
    [shown] = [p for p in editor if p.user.id == rep]
    assert (shown.version, [line.kind for line in shown.diag], shown.pause_reason.startswith("LinkedIn asked for a CAPTCHA")) == ("0.3.8", ["verify", "start"], True)
    assert [p.diag for p in viewer if p.user.id == rep] == [[]]


async def test_a_batch_of_100_events_is_accepted_and_logged_and_a_longer_one_is_trimmed_never_refused(db_session):
    rep = await make_user(db_session, role="ae", name="Dana")
    done = await routes.linkedin_diag(DiagBody(events=[event() for _ in range(100)]), db_session, rep)  # what shipped Watchtowers send: it used to be a 422 that blocked every later batch
    assert (done.received, done.kept, done.refused) == (100, 100, 0)
    assert await db_session.scalar(select(func.count()).select_from(_d)) == 100
    long = DiagBody(events=[event() for _ in range(250)])
    assert len(long.events) == 200  # trimmed to 200 a call, not a validation error
    again = await routes.linkedin_diag(long, db_session, rep)
    assert (again.kept, again.refused) == (100, 100)  # the hour's 200 still holds
