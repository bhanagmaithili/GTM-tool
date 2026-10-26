"""ClickUp "Import from CRM" must never wipe native pipeline data (D1).

The replace step selected EVERY deal id and deleted them (770 in prod) with
their activities, tasks, milestones and contact links; the endpoint defaulted
replace_existing to true (a bare `{}` POST wiped the pipeline), and a
client-supplied cache_dir made re-runs silently re-import a stale disk cache.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints.crm_imports import ClickUpCrmImportRequest
from app.services import clickup_import


class _RecordingSession:
    def __init__(self, selects):
        self.sql: list[str] = []
        self._selects = list(selects)

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": False}))
        self.sql.append(sql)
        rows = self._selects.pop(0) if sql.lstrip().startswith("SELECT") and self._selects else []
        return SimpleNamespace(
            rowcount=len(rows) or 1,
            scalars=lambda: SimpleNamespace(all=lambda: rows),
            first=lambda: None,
        )


def test_request_defaults_to_upsert_and_has_no_cache_dir():
    body = ClickUpCrmImportRequest()
    assert body.replace_existing is False
    assert "cache_dir" not in ClickUpCrmImportRequest.model_fields
    # An old client still sending cache_dir is ignored, not honoured.
    assert not hasattr(ClickUpCrmImportRequest(cache_dir="/etc"), "cache_dir")


async def test_replace_only_targets_clickup_sourced_records(monkeypatch):
    clickup_deal = uuid4()
    session = _RecordingSession([[clickup_deal], [], []])
    purge_deals = AsyncMock(return_value={"deals_deleted": 1})
    purge_contacts = AsyncMock(return_value={"contacts_deleted": 0})
    monkeypatch.setattr(clickup_import, "purge_deals", purge_deals)
    monkeypatch.setattr(clickup_import, "purge_contacts", purge_contacts)

    stats = await clickup_import.replace_pipeline_deal_data(session)

    deal_select = session.sql[0]
    assert "FROM deals" in deal_select and "deals.external_source =" in deal_select
    placeholder_select = session.sql[1]
    assert "FROM contacts" in placeholder_select and "enrichment_data @>" in placeholder_select
    purge_deals.assert_awaited_once_with(session, [clickup_deal])
    assert stats.deals_deleted == 1


async def test_import_always_reads_clickup_live(monkeypatch):
    built = {}

    class FakeClient:
        def __init__(self, token, base_url, cache_dir=None):
            built["cache_dir"] = cache_dir

        async def get_fields(self, list_id):
            return []

        async def get_all_tasks(self, list_id):
            return []

    monkeypatch.setattr(clickup_import, "ClickUpClient", FakeClient)
    monkeypatch.setattr(clickup_import, "_resolve_clickup_config", AsyncMock(return_value={
        "api_token": "t", "api_base": "https://api.clickup.com/api/v2", "deals_list_id": "123",
        "team_id": "", "space_id": "",
    }))
    monkeypatch.setattr(clickup_import, "_load_users", AsyncMock(return_value=({}, {})))
    replace = AsyncMock()
    monkeypatch.setattr(clickup_import, "replace_pipeline_deal_data", replace)
    session = SimpleNamespace(commit=AsyncMock())

    result = await clickup_import.import_sales_crm_clickup(session)

    assert built["cache_dir"] is None
    replace.assert_not_awaited()  # default is upsert, never replace
    assert result["import"]["top_level_tasks_seen"] == 0


def test_celery_task_defaults_to_upsert_and_tolerates_legacy_cache_dir(monkeypatch):
    from app.tasks import crm_import

    captured = {}

    async def fake_async_import(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(crm_import, "_async_import", fake_async_import)
    # A message queued by the old API still carries cache_dir.
    assert crm_import.run_clickup_import.run(cache_dir="/tmp/stale") == {"ok": True}
    assert captured["replace_existing"] is False
    assert "cache_dir" not in captured
