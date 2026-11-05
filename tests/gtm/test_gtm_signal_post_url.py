"""A Sales Navigator alert's post address (and where Watchtower got it): stored with the alert, and filled in when the same alert comes again with one."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import func, select

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.watchtower import config, signals
from gtm.modules.watchtower.schemas import IncomingSignal, SignalsBody
from tests.gtm.factories import make_account, make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 5, 12, 0)
POST = "https://www.linkedin.com/feed/update/urn:li:activity:7123456789/"


def alert(**fields: Any) -> IncomingSignal:
    return IncomingSignal(**{"type": "post", "key": "p1", "person": "Jane Doe", "person_url": "https://www.linkedin.com/in/jane-doe", "company": "Acme", "detail": "Hiring", "captured_at": "2026-11-05T10:00:00Z", **fields})


async def rep(session, name: str = "Zoe") -> Any:
    who = await make_user(session, role="ae", name=name)
    await config.config_for(session, who, None, NOW, seen=True)
    return who


async def sent(session, who, *items: IncomingSignal):
    return await signals.take_in(session, who, SignalsBody(signals=list(items)), "watchtower/0.4.0", NOW)


async def rows(session) -> list[IntentSignalRecord]:
    return list((await session.scalars(select(IntentSignalRecord).execution_options(populate_existing=True))).all())


async def test_the_post_address_and_where_it_came_from_are_stored(db_session):
    me = await rep(db_session)
    await sent(db_session, me, alert(post_url=POST, post_url_source="link"), alert(key="p2", post_url=POST + "x", post_url_source="guess"), alert(key="p3", post_url="javascript:alert(1)", post_url_source="id"), alert(key="p4"))
    found = {row.signal_key: (row.source_url, (row.extra or {}).get("post_url_source")) for row in await rows(db_session)}
    assert found == {"p1": (POST, "link"), "p2": (POST + "x", None), "p3": (None, None), "p4": (None, None)}  # an unknown source or a non-web address isn't kept


async def test_the_same_alert_again_with_a_post_address_fills_it_in_once_and_never_replaces_one(db_session):
    me = await rep(db_session)
    await sent(db_session, me, alert())
    again = await sent(db_session, me, alert(post_url=POST, post_url_source="id"))
    [row] = await rows(db_session)
    assert (row.source_url, row.extra) == (POST, {"post_url_source": "id"}) and again.duplicates == 1 and again.stored == 0  # no second signal

    await sent(db_session, me, alert(post_url="https://www.linkedin.com/posts/other-post", post_url_source="link"))
    [row] = await rows(db_session)
    assert (row.source_url, row.extra) == (POST, {"post_url_source": "id"})  # only when it was empty
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 1


async def test_a_second_rep_reading_the_same_alert_on_an_account_fills_the_address_too(db_session):
    ae, sdr = await rep(db_session, "Zoe"), await rep(db_session, "Yan")
    await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=ae, sdr_id=sdr)
    await sent(db_session, ae, alert())  # the account's timeline has it once
    await sent(db_session, sdr, alert(post_url=POST, post_url_source="link"))
    [row] = await rows(db_session)
    assert (row.source_url, (row.extra or {}).get("post_url_source")) == (POST, "link")
