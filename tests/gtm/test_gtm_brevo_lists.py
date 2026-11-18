# ruff: noqa: F811  (the sealed fixture is imported from test_gtm_tool_sync and named as a test argument)
"""Brevo lists and senders (read only): marketing admins only, the key is never returned, nothing is written, and the real client only issues GETs."""
from __future__ import annotations

import httpx
from sqlalchemy import func, select

from gtm.integrations.brevo import Brevo, ToolError
from gtm.modules.tool_sync.models import ToolConnection
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_tool_sync import BASE, FakeBrevo, _admin, _use, sealed  # noqa: F401


class Lists(FakeBrevo):
    async def lists(self):
        return [{"id": 3, "name": "Newsletter", "uniqueSubscribers": 812}, {"id": 7, "name": "Webinar leads", "uniqueSubscribers": 40}]

    async def senders(self):
        return [{"id": 1, "name": "Beacon", "email": "hello@beacon.li", "active": True}, {"id": 2, "name": "Old", "email": "old@beacon.li", "active": False}]


async def test_without_a_saved_key_it_says_so_and_adds_no_row(api, db_session, sealed):
    h = await _admin(db_session)
    body = (await api.get(f"{BASE}/brevo/lists", headers=h)).json()
    assert body == {"ok": False, "message": "Save the Brevo key first.", "lists": [], "senders": []}
    assert await db_session.scalar(select(func.count()).select_from(ToolConnection)) == 0


async def test_the_lists_and_senders_come_back_and_the_key_never_does(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "SECRET-KEY-1"}}, headers=h)
    _use(monkeypatch, Lists())
    response = await api.get(f"{BASE}/brevo/lists", headers=h)
    assert response.json() == {
        "ok": True, "message": None,
        "lists": [{"id": 3, "name": "Newsletter", "size": 812}, {"id": 7, "name": "Webinar leads", "size": 40}],
        "senders": [{"id": 1, "name": "Beacon", "email": "hello@beacon.li", "active": True}, {"id": 2, "name": "Old", "email": "old@beacon.li", "active": False}],
    }  # fmt: skip
    assert "SECRET-KEY-1" not in response.text


async def test_a_refused_key_is_a_plain_message_not_an_error(api, db_session, sealed, monkeypatch):
    class Refused(FakeBrevo):
        async def lists(self):
            raise ToolError("Brevo refused the key.", access=True)

    h = await _admin(db_session)
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "K"}}, headers=h)
    _use(monkeypatch, Refused())
    assert (await api.get(f"{BASE}/brevo/lists", headers=h)).json()["message"] == "Brevo refused the key."


async def test_only_marketing_admins_may_read_them(api, db_session, sealed):
    await _admin(db_session)
    _, rep = await _person(db_session, "ae")
    assert (await api.get(f"{BASE}/brevo/lists", headers=rep)).status_code == 403


async def test_the_real_client_pages_the_lists_and_only_issues_gets():
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.path.endswith("/senders"):
            return httpx.Response(200, json={"senders": [{"id": 1, "name": "B", "email": "b@x.io", "active": True}]})
        offset = int(request.url.params["offset"])
        page = [{"id": offset + i, "name": f"L{offset + i}", "uniqueSubscribers": 1} for i in range(50 if offset == 0 else 3)]
        return httpx.Response(200, json={"lists": page})

    client = Brevo("K", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert len(await client.lists()) == 53 and (await client.senders())[0]["email"] == "b@x.io"
    assert {m for m, _ in seen} == {"GET"}
