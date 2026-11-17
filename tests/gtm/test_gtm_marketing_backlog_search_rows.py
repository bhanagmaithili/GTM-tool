from __future__ import annotations

import sys
import types

from gtm.modules.marketing_backlog import inputs

ROW = {"url": "https://beacon.li/a", "title": "A", "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 3.2, "clicks_prev": 5, "impressions_prev": 80, "change_pct": 100.0}


def _module(monkeypatch, **fns):
    module = types.ModuleType(inputs._SEARCH_MODULE)
    for name, fn in fns.items():
        setattr(module, name, fn)
    monkeypatch.setitem(sys.modules, inputs._SEARCH_MODULE, module)


async def test_no_search_module_means_an_empty_list_and_no_data(db_session, monkeypatch):
    monkeypatch.delitem(sys.modules, inputs._SEARCH_MODULE, raising=False)
    monkeypatch.setattr(inputs, "_SEARCH_MODULE", "gtm.modules.google_sync.no_such_search_module")
    assert await inputs.search_rows(db_session) == []
    assert await inputs.has_search_data(db_session) is False


async def test_the_readers_rows_pass_through_and_non_dict_rows_are_dropped(db_session, monkeypatch):
    async def rows(session):
        return [ROW, "junk", None]

    async def has(session):
        return True

    _module(monkeypatch, search_rows=rows, has_search_data=has)
    assert await inputs.search_rows(db_session) == [ROW]
    assert await inputs.has_search_data(db_session) is True


async def test_a_failing_reader_never_fails_the_request(db_session, monkeypatch):
    async def boom(session):
        raise RuntimeError("down")

    _module(monkeypatch, search_rows=boom, has_search_data=boom)
    assert await inputs.search_rows(db_session) == []
    assert await inputs.has_search_data(db_session) is False


async def test_the_request_carries_search_rows_and_a_note_only_when_there_is_no_data(api, db_session, monkeypatch):
    from gtm.modules.marketing_backlog import intel
    from tests.gtm.test_gtm_marketing_backlog import make_channel, marketer
    from tests.gtm.test_gtm_marketing_backlog_intel import NOW, _slot

    owner, _mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()

    monkeypatch.setattr(inputs, "_SEARCH_MODULE", "gtm.modules.google_sync.no_such_search_module")
    payload = await intel.build(db_session, run, NOW)
    assert payload["inputs"]["search_rows"] == [] and payload["input_notes"] == {"search_rows": "no search data yet"}  # no data: an empty list AND a note saying so

    monkeypatch.setattr(inputs, "_SEARCH_MODULE", "gtm.modules.google_sync.search_rows")

    async def rows(session):
        return [ROW]

    async def has(session):
        return True

    _module(monkeypatch, search_rows=rows, has_search_data=has)
    payload = await intel.build(db_session, run, NOW)
    assert payload["inputs"]["search_rows"] == [ROW] and payload["input_notes"] == {}  # data: rows pass through, no note
