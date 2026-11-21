"""Framer (website) on the tool connections engine, steps 2 and 3 of the Framer publish: the key is sealed, Test connection reads collections and names what is missing, and the client
can only read and make DRAFTS. A fake runner stands in for the Node helper: real Framer is never called.
"""
from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from gtm.integrations import framer as framer_module
from gtm.integrations.brevo import ToolError
from gtm.integrations.framer import REQUIRED_FIELDS, Framer, missing_fields
from gtm.modules.tool_sync import registry, service
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/tools"
KEY = "FRAMER-SECRET-KEY-1"
PROJECT = "https://framer.com/projects/Beacon--abc123"


class FakeRunner:
    """Answers like the Node helper would, and remembers every request and the environment it was handed."""

    def __init__(self, collections=None, answer=None) -> None:
        self.calls: list[tuple[dict, dict]] = []
        self.collections = collections if collections is not None else [{"id": "c1", "name": "Pillar pages", "fields": list(REQUIRED_FIELDS)}]
        self.answer = answer

    async def __call__(self, request, env):
        self.calls.append((request, env))
        if self.answer is not None:
            return self.answer
        if request["op"] == "collections":
            return {"ok": True, "result": self.collections}
        if request["op"] == "find_item":
            return {"ok": True, "result": None}
        return {"ok": True, "result": {"id": "item-1", "draft": True}}


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


def test_the_client_can_only_read_and_make_drafts():
    assert framer_module.OPS == ("collections", "find_item", "upsert_draft")
    public = {name for name in dir(Framer) if not name.startswith("_")}
    assert public == {"collections", "find_item", "upsert_draft", "page_text", "project_url"}  # no publish, no deploy, no way to make an item live


async def test_every_item_is_a_draft_and_the_caller_cannot_say_otherwise():
    runner = FakeRunner()
    client = Framer(KEY, PROJECT, runner)
    await client.upsert_draft("c1", "crm-1", {"Title": "A page"})
    request, env = runner.calls[-1]
    assert request["draft"] is True and request["crm_id"] == "crm-1" and request["op"] == "upsert_draft"
    with pytest.raises(ToolError):
        await client.upsert_draft("c1", "crm-1", {"Draft": False})
    assert len(runner.calls) == 1  # the refused one never reached the helper


async def test_the_key_goes_in_the_environment_only_never_in_the_request_or_an_error():
    runner = FakeRunner(answer={"ok": False, "error": f"bad key {KEY} for project"})
    client = Framer(KEY, PROJECT, runner)
    with pytest.raises(ToolError) as caught:
        await client.collections()
    request, env = runner.calls[0]
    assert env == {"FRAMER_API_KEY": KEY, "FRAMER_PROJECT_URL": PROJECT} and KEY not in json.dumps(request)
    assert KEY not in str(caught.value) and "[key]" in str(caught.value)
    refused = Framer(KEY, PROJECT, FakeRunner(answer={"ok": False, "access": True, "error": "x"}))
    with pytest.raises(ToolError) as access:
        await refused.collections()
    assert access.value.access is True and KEY not in str(access.value)


async def test_without_the_node_helper_it_says_so_and_contacts_nothing(monkeypatch):
    monkeypatch.setattr(framer_module, "BRIDGE", framer_module.BRIDGE.with_name("not-there.mjs"))
    with pytest.raises(ToolError) as caught:
        await Framer(KEY, PROJECT).collections()
    assert "isn't installed" in str(caught.value)


def test_faq_is_optional_and_nothing_the_collection_lacks_is_required():
    assert framer_module.OPTIONAL_FIELDS == ("FAQ",) and "FAQ" not in REQUIRED_FIELDS
    assert not {"Canonical URL", "Summary", "Hero image", "OG image"} & set(REQUIRED_FIELDS)
    assert missing_fields(list(REQUIRED_FIELDS)) == []  # no FAQ field: still fine


def test_missing_fields_match_names_exactly():
    assert missing_fields(list(REQUIRED_FIELDS)) == []
    assert missing_fields([f for f in REQUIRED_FIELDS if f != "CRM ID"] + ["crm id"]) == ["CRM ID"]


async def test_the_card_keeps_the_key_sealed_and_the_switch_needs_both_fields(api, db_session, sealed):
    h = await _admin(db_session)
    card = next(i for i in (await api.get(BASE, headers=h)).json()["items"] if i["tool"] == "framer")
    assert card["label"] == "Framer (website)" and card["enabled"] is False and card["ready"] is False
    assert [(f["name"], f["secret"]) for f in card["fields"]] == [("project_url", False), ("api_key", True), ("display_name", False)]  # the last is the optional name every card carries
    await api.put(f"{BASE}/framer/values", json={"values": {"project_url": PROJECT}}, headers=h)
    assert (await api.put(f"{BASE}/framer/switch", json={"enabled": True}, headers=h)).status_code == 422
    saved = await api.put(f"{BASE}/framer/values", json={"values": {"api_key": KEY}}, headers=h)
    assert saved.json()["ready"] is True and KEY not in saved.text and KEY not in (await api.get(BASE, headers=h)).text
    assert KEY not in (await service.row_of(db_session, "framer")).secrets


@pytest.mark.parametrize(
    ("collections", "words"),
    [
        ([], "no CMS collections yet"),
        ([{"id": "c9", "name": "Blog", "fields": []}], 'no collection named "Pillar pages" yet'),
        ([{"id": "c1", "name": "Pillar pages", "fields": ["Title", "Slug"]}], "is missing: Body, Meta title, Meta description, CRM ID, Author, Published date"),
        (None, "with every field the CRM fills in"),
    ],
)
async def test_test_connection_says_what_is_missing_in_plain_words(api, db_session, sealed, monkeypatch, collections, words):
    h = await _admin(db_session)
    await api.put(f"{BASE}/framer/values", json={"values": {"project_url": PROJECT, "api_key": KEY}}, headers=h)
    runner = FakeRunner(collections)
    monkeypatch.setitem(registry.SPECS, "framer", replace(registry.SPECS["framer"], make_client=lambda values: Framer(values["api_key"], values["project_url"], runner)))
    tested = (await api.post(f"{BASE}/framer/test", headers=h)).json()
    assert tested["ok"] is True and words in tested["message"] and KEY not in tested["message"]
    assert [c[0]["op"] for c in runner.calls] == ["collections"]  # it only read


async def test_test_connection_names_the_required_fields_the_crm_does_not_fill_with_their_types(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/framer/values", json={"values": {"project_url": PROJECT, "api_key": KEY}}, headers=h)
    info = [{"name": n, "type": "string", "required": True} for n in REQUIRED_FIELDS] + [{"name": "Hero image", "type": "image", "required": True}, {"name": "Author page", "type": "collectionReference", "required": True}, {"name": "Tagline", "type": "string", "required": False}, {"name": "Slug", "type": "slug", "required": True}]
    runner = FakeRunner([{"id": "c1", "name": "Pillar pages", "fields": [i["name"] for i in info], "field_info": info}])
    monkeypatch.setitem(registry.SPECS, "framer", replace(registry.SPECS["framer"], make_client=lambda values: Framer(values["api_key"], values["project_url"], runner)))
    message = (await api.post(f"{BASE}/framer/test", headers=h)).json()["message"]
    assert "Framer requires these too, which the CRM does not fill: Hero image (image), Author page (collectionReference)." in message
    assert "Tagline" not in message and "Slug (" not in message  # optional fields and the slug (always set) are not warned about
    plain = FakeRunner(None)  # a helper that sends no types (an older image): nothing extra is said
    monkeypatch.setitem(registry.SPECS, "framer", replace(registry.SPECS["framer"], make_client=lambda values: Framer(values["api_key"], values["project_url"], plain)))
    assert "requires these too" not in (await api.post(f"{BASE}/framer/test", headers=h)).json()["message"]


async def test_a_run_reads_no_number_even_when_switched_on(api, db_session, sealed):
    h = await _admin(db_session)
    await api.put(f"{BASE}/framer/values", json={"values": {"project_url": PROJECT, "api_key": KEY}}, headers=h)
    dry = (await api.post(f"{BASE}/framer/dry-run", headers=h)).json()
    assert dry["numbers"] == {} and dry["written"] == 0
