"""The Events side of the audit moments: after_import once per real import, only the four event facts go out, and a failing audit never undoes an import."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.events import audit_call
from gtm.modules.events.models import EventRecord
from gtm.modules.marketing_plan import audit_hooks
from tests.gtm.test_gtm_events_accounts import make_event, who

ROWS = [{"company": "Acme Corp", "domain": "acme.com"}, {"company": "Globex", "domain": "globex.io"}]


def url(event) -> str:
    return f"/api/v2/events/{event}/accounts/import"


async def test_an_import_that_adds_rows_starts_the_after_import_audits_once_for_that_event(api, db_session, monkeypatch):
    _, token = await who(db_session)
    event_id = await make_event(db_session, name="CCO Summit London")
    calls = []

    async def fake(session, context=None):
        calls.append(context)
        return []

    monkeypatch.setattr(audit_hooks, "after_import", fake)
    assert (await api.post(url(event_id), json={"rows": ROWS}, headers=token)).status_code == 201
    assert len(calls) == 1
    event = await db_session.get(EventRecord, event_id)
    assert calls[0] == {"id": str(event_id), "name": "CCO Summit London", "date_start": event.date_start.isoformat(), "date_end": event.date_end.isoformat()}
    assert set(calls[0]) == {"id", "name", "date_start", "date_end"}  # no people, accounts, website or cost


async def test_an_import_that_adds_nothing_starts_no_audit(api, db_session, monkeypatch):
    _, token = await who(db_session)
    event_id = await make_event(db_session)
    calls = []

    async def fake(session, context=None):
        calls.append(context)
        return []

    monkeypatch.setattr(audit_hooks, "after_import", fake)
    assert (await api.post(url(event_id), json={"rows": ROWS}, headers=token)).status_code == 201
    assert (await api.post(url(event_id), json={"rows": ROWS}, headers=token)).status_code == 201  # the same list again adds none
    assert len(calls) == 1


async def test_an_audit_that_fails_never_undoes_the_import(api, db_session, monkeypatch):
    _, token = await who(db_session)
    event_id = await make_event(db_session)

    async def boom(session, context=None):
        raise RuntimeError("audit down")

    monkeypatch.setattr(audit_hooks, "after_import", boom)
    done = await api.post(url(event_id), json={"rows": ROWS}, headers=token)
    assert done.status_code == 201 and done.json()["added"] == 2


async def test_the_context_helper_gives_four_text_keys_and_nothing_for_no_event(db_session):
    event_id = await make_event(db_session)
    event = await db_session.get(EventRecord, event_id)
    ctx = audit_call.event_ctx(event)
    assert set(ctx) == {"id", "name", "date_start", "date_end"} and all(isinstance(v, str) for v in ctx.values())
    assert audit_call.context_for(None) is None
    assert await audit_call.after_import(db_session, None) == []


async def test_the_hooks_still_work_with_no_context(db_session):
    assert await audit_hooks.after_import(db_session) == []  # audit runs are off: nothing starts, nothing raises
    assert await audit_hooks.after_event(db_session) == [] and await audit_hooks.before_event(db_session) == []
