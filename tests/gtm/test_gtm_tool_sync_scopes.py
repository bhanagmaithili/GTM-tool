"""X1-a: Test connection says whether the token can also do what posting (or changing campaigns) needs, from the permissions the sign-in already named. No extra call, nothing written."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet

from gtm.integrations.linkedin_ads import LinkedInAds
from gtm.integrations.linkedin_page import LinkedInPage
from gtm.modules.tool_sync import registry, service
from gtm.modules.tool_sync.scopes import can_do
from tests.gtm.test_gtm_tool_sync import BASE, _admin


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


PAGE_VALUES = {"client_id": "cid", "client_secret": "SECRET-CS", "refresh_token": "SECRET-RT", "page_id": "91181359"}


def test_can_do_says_yes_no_or_not_known_in_plain_words():
    assert can_do(["r_organization_social", "w_organization_social"], "w_organization_social", "post", "LinkedIn") == (
        True,
        "Can post: yes.",
    )
    can, note = can_do(["r_organization_social"], "w_organization_social", "post", "LinkedIn")
    assert can is False and "w_organization_social" in note and note.startswith("Can post: no.")
    can, note = can_do([], "w_organization_social", "post", "LinkedIn")
    assert can is None and "did not say which permissions" in note


def _token_only(scope):
    def handler(request: httpx.Request) -> httpx.Response:
        body = {"access_token": "AT-1", "expires_in": 3600}
        if scope is not None:
            body["scope"] = scope
        return httpx.Response(200, json=body) if "accessToken" in request.url.path else httpx.Response(200, json={})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "scope,expected",
    [
        ("r_organization_social,w_organization_social", ["r_organization_social", "w_organization_social"]),
        ("r_organization_social w_organization_social", ["r_organization_social", "w_organization_social"]),
        (None, []),
    ],
)
async def test_the_real_clients_keep_the_permissions_from_the_sign_in_answer(scope, expected):
    page = LinkedInPage("cid", "SECRET-CS", "SECRET-RT", "91181359", _token_only(scope))
    await page._bearer()
    ads = LinkedInAds("cid", "SECRET-CS", "SECRET-RT", "515605957", _token_only(scope))
    await ads._bearer()
    assert page.scopes == expected and ads.scopes == expected


class FakePage:
    def __init__(self, scopes):
        self.scopes = scopes

    async def followers(self):
        return 1200


async def _save_page(api, h):
    return await api.put(f"{BASE}/linkedin_page/values", json={"values": PAGE_VALUES}, headers=h)


@pytest.mark.parametrize(
    "scopes,can,words",
    [
        (["r_organization_social", "w_organization_social"], True, "Can post: yes."),
        (["r_organization_social"], False, "w_organization_social"),
        ([], None, "not known"),
    ],
)
async def test_test_connection_adds_the_can_it_post_line(api, db_session, sealed, monkeypatch, scopes, can, words):
    h = await _admin(db_session)
    assert (await _save_page(api, h)).status_code == 200
    spec = registry.SPECS["linkedin_page"]
    monkeypatch.setitem(registry.SPECS, "linkedin_page", replace(spec, make_client=lambda values: FakePage(scopes)))
    out = (await api.post(f"{BASE}/linkedin_page/test", headers=h)).json()
    assert out["ok"] is True and out["message"] == "working: 1200 followers" and out.get("can_write") is can
    assert words in out["write_note"] and "SECRET" not in str(out)


async def test_a_tool_with_no_scope_check_answers_exactly_as_before(api, db_session, sealed, monkeypatch):
    from tests.gtm.test_gtm_tool_sync import FakeBrevo, _use

    h = await _admin(db_session)
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "xkeysib-SECRET123"}}, headers=h)
    _use(monkeypatch, FakeBrevo())
    assert (await api.post(f"{BASE}/brevo/test", headers=h)).json() == {"ok": True, "message": "working: Beacon"}


async def test_only_a_marketing_admin_can_test(api, db_session, sealed):
    from tests.gtm.test_gtm_marketing_control import _person

    await _admin(db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        _, h = await _person(db_session, role)
        assert (await api.post(f"{BASE}/linkedin_page/test", headers=h)).status_code == 403
