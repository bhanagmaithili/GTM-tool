"""Workflows > Connections: read-only status over the records the CRM already has. Admin only, no secret in the answer, nothing written, nothing called."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import select, text

from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_connections import catalog
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tool_sync.models import ToolConnection
from tests.gtm.test_gtm_marketing_control import _person, _plan

URL = "/api/v2/marketing/workflows/connections"
SECRET = "sk-LEAK-ME-12345"


def _sec(**values):
    """The secrets column as the CRM stores it when it has no encryption key (plain JSON), so a row counts as saved."""
    return json.dumps(values)


async def _rows(api, headers):
    got = await api.get(URL, headers=headers)
    assert got.status_code == 200
    return {r["key"]: r for r in got.json()["items"]}


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def test_only_marketing_admins_see_connections_and_everyone_else_gets_403(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True, name="Raghav")
    assert (await api.get(URL, headers=ceo)).status_code == 200
    assert (await api.get(URL, headers=raghav)).status_code == 200
    for role in ("marketing_head", "marketing", "ae", "sdr", "partnerships", "viewer"):
        _, h = await _person(db_session, role)
        assert (await api.get(URL, headers=h)).status_code == 403, role
    assert (await api.get(URL)).status_code in (401, 403)


async def test_an_empty_install_lists_every_connection_as_not_connected_with_what_it_can_do(api, db_session):
    rows = await _rows(api, await _admin(db_session))
    assert set(rows) == {e.key for e in catalog.ENTRIES}
    assert {r["status"] for r in rows.values()} == {"not_connected"}
    assert {r["kind"] for r in rows.values()} == {"source", "destination", "ads"}
    framer = {c["key"]: c["available"] for c in rows["framer"]["capabilities"]}
    assert framer == {"read": False, "draft": True, "schedule": False, "post": False, "live": True}
    assert not any(c["available"] for c in rows["video"]["capabilities"])  # no tool chosen yet
    assert not any(c["available"] for key in rows for c in rows[key]["capabilities"] if c["key"] in ("schedule", "post"))


async def test_status_follows_the_records_connected_needs_sign_in_and_not_connected(api, db_session):
    h = await _admin(db_session)
    when = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    db_session.add_all([
        ToolConnection(tool="framer", enabled=True, settings={"project_url": "https://framer.com/projects/x"}, secrets=_sec(api_key=SECRET), last_status="ok", last_synced_at=when),
        ToolConnection(tool="brevo", enabled=True, secrets=_sec(api_key=SECRET), last_status="failed", last_error="Brevo refused the key (401)."),
        ToolConnection(tool="g2", enabled=False, settings={"product_id": "42"}, secrets=_sec(api_token=SECRET)),
    ])
    await db_session.flush()
    rows = await _rows(api, h)
    assert rows["framer"]["status"] == "connected" and rows["framer"]["last_sync"] is not None
    assert rows["framer"]["account"] == "https://framer.com/projects/x"
    assert rows["brevo"]["status"] == "needs_sign_in" and "refused" in rows["brevo"]["note"]
    assert rows["g2"]["status"] == "not_connected" and rows["g2"]["note"] == "Saved, switched off."
    assert rows["youtube"]["status"] == "not_connected"


async def test_search_console_and_ga4_are_two_rows_over_the_one_google_record(api, db_session):
    h = await _admin(db_session)
    db_session.add(GoogleSyncSettings(id=1, enabled=True, service_account_key=_sec(type="service_account", private_key=SECRET), last_status="ok", last_synced_at=datetime(2026, 11, 20, tzinfo=UTC)))
    await db_session.flush()
    rows = await _rows(api, h)
    assert rows["search_console"]["status"] == rows["ga4"]["status"] == "connected"
    assert rows["search_console"]["account"] == "sc-domain:beacon.li" and rows["ga4"]["account"] == "485816560"
    row = await db_session.scalar(select(GoogleSyncSettings))
    row.last_status, row.last_error = "failed", "Google said no."
    await db_session.flush()
    assert (await _rows(api, h))["ga4"]["status"] == "needs_sign_in"


async def test_used_by_lists_the_plan_channels_by_name(api, db_session):
    h = await _admin(db_session)
    rows = await _rows(api, h)
    assert "Blog articles" in rows["framer"]["used_by"]
    assert "Blog articles" in rows["search_console"]["used_by"]
    assert rows["zoom"]["used_by"] == ["Webinars"]
    assert rows["google_ads"]["used_by"] == []


async def test_used_by_reads_the_registry_and_each_channels_own_setup(api, db_session):
    h = await _admin(db_session)
    blog = await db_session.scalar(select(ChannelRecord).where(ChannelRecord.name == "Blog articles"))
    other = await db_session.scalar(select(ChannelRecord).where(ChannelRecord.name == "Webinars"))
    assert "Blog articles" in (await _rows(api, h))["search_console"]["used_by"]  # the Research sources default
    blog.setup = {"sections": {"Research inputs": {"sources": ["G2 reviews"]}, "Destination and publishing": {"destination": "Brevo"}}}
    other.setup = {"sections": {"Destination and publishing": {"destination": "Framer"}}}  # Webinars is not a piece type, so only the registry says what it uses
    await db_session.flush()
    rows = await _rows(api, h)
    assert "Blog articles" not in rows["search_console"]["used_by"]  # a saved choice replaces the default
    assert "Blog articles" in rows["g2"]["used_by"] and "Blog articles" in rows["brevo"]["used_by"]
    assert "Blog articles" in rows["framer"]["used_by"]  # the registry still says Blog articles goes to Framer
    assert "Webinars" in rows["zoom"]["used_by"] and rows["framer"]["used_by"].count("Webinars") == 1  # a setup destination is read on any channel


async def test_no_secret_or_sealed_value_ever_appears_and_a_secret_field_is_never_the_account(api, db_session):
    h = await _admin(db_session)
    db_session.add(ToolConnection(tool="brevo", enabled=True, secrets=_sec(api_key=SECRET), last_status="ok"))
    db_session.add(ToolConnection(tool="g2", enabled=True, settings={"product_id": "42"}, secrets=_sec(api_token=SECRET), last_status="ok"))
    db_session.add(GoogleSyncSettings(id=1, enabled=True, service_account_key=_sec(private_key=SECRET), service_account_email="svc@x.iam"))
    await db_session.flush()
    body = (await api.get(URL, headers=h)).text
    assert SECRET not in body and "svc@x.iam" not in body
    assert (await _rows(api, h))["g2"]["account"] == "42"


async def test_reading_writes_nothing_and_it_has_no_write_route(api, db_session):
    h = await _admin(db_session)
    db_session.add(ToolConnection(tool="framer", enabled=True, settings={"project_url": "u"}, secrets=_sec(api_key=SECRET), last_status="ok"))
    await db_session.flush()
    before = {k: (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for k, t in (("c", "marketing_tool_connections"), ("r", "marketing_tool_sync_runs"), ("t", "tasks"), ("g", "marketing_google_sync"), ("ch", "mp_channel"))}
    updated = await db_session.scalar(select(ToolConnection.updated_at).where(ToolConnection.tool == "framer"))
    await api.get(URL, headers=h)
    after = {k: (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for k, t in (("c", "marketing_tool_connections"), ("r", "marketing_tool_sync_runs"), ("t", "tasks"), ("g", "marketing_google_sync"), ("ch", "mp_channel"))}
    assert before == after
    assert await db_session.scalar(select(ToolConnection.updated_at).where(ToolConnection.tool == "framer")) == updated
    for method in ("post", "put", "patch", "delete"):
        assert (await getattr(api, method)(URL, headers=h)).status_code == 405, method


def test_every_catalog_tool_exists_in_the_tool_registry_and_names_are_unique():
    from gtm.modules.tool_sync.registry import SPECS

    keys = [e.key for e in catalog.ENTRIES]
    assert len(keys) == len(set(keys))
    for e in catalog.ENTRIES:
        if e.tool:
            assert e.tool in SPECS, e.key
            if e.account_field:
                spec = SPECS[e.tool]
                assert e.account_field in {f.name for f in spec.fields} and e.account_field not in spec.secret_names
    assert {s for s in SPECS} <= {e.tool for e in catalog.ENTRIES if e.tool}  # a new tool must be given a kind here


async def test_a_name_typed_once_on_the_settings_card_comes_back_as_account_name_and_none_when_not_typed(api, db_session):
    h = await _admin(db_session)
    db_session.add(ToolConnection(tool="youtube", enabled=True, settings={"channel_id": "UC123", "display_name": "Beacon on YouTube"}, secrets=_sec(client_id="a", client_secret=SECRET, refresh_token="c"), last_status="ok"))
    db_session.add(ToolConnection(tool="g2", enabled=True, settings={"product_id": "42"}, secrets=_sec(api_token=SECRET), last_status="ok"))
    await db_session.flush()
    rows = await _rows(api, h)
    assert rows["youtube"]["account_name"] == "Beacon on YouTube" and rows["youtube"]["account"] == "UC123"
    assert rows["g2"]["account_name"] is None  # nothing typed: no lookup is made to find one


async def test_every_tool_card_has_the_one_optional_name_field_and_is_ready_without_it():
    from gtm.modules.tool_sync import service
    from gtm.modules.tool_sync.registry import NAME_FIELD, SPECS

    for spec in SPECS.values():
        assert [f.name for f in spec.fields].count(NAME_FIELD.name) == 1 and NAME_FIELD.optional and not NAME_FIELD.secret
        required = {f.name: "x" for f in spec.fields if not f.optional}
        row = ToolConnection(tool=spec.tool, enabled=True, settings={k: v for k, v in required.items() if k not in spec.secret_names}, secrets=_sec(**{k: v for k, v in required.items() if k in spec.secret_names}))
        assert service._ready(spec, row)  # no name typed, still ready
