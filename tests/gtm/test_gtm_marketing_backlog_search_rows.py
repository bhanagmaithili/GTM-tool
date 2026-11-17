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
    assert "search_gaps" not in payload and payload["published_titles"] == []  # no data: Studio's optional key is left out, nothing invented

    monkeypatch.setattr(inputs, "_SEARCH_MODULE", "gtm.modules.google_sync.search_rows")

    gap = {**ROW, "title": "B", "url": "https://beacon.li/b", "position": 8.0}

    async def rows(session):
        return [ROW, gap]

    async def has(session):
        return True

    _module(monkeypatch, search_rows=rows, has_search_data=has)
    payload = await intel.build(db_session, run, NOW)
    assert payload["published_titles"] == ["A", "B"] and payload["search_gaps"] == [{"query": "B", "impressions": 100, "position": 8.0, "url": "https://beacon.li/b"}]  # data: page titles, and only the page seen often but ranked low is a gap
