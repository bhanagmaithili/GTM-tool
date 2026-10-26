"""The agency role's permission row is readable and editable, and a client
that predates it (sending only ae/sdr/marketing) can't wipe it."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.api.v1.endpoints import settings as settings_endpoints
from app.models.settings import RolePermissionsUpdate

FLAGS_OFF = {
    "crm_import": False,
    "prospect_migration": False,
    "manage_team": False,
    "run_pre_meeting_intel": False,
    "manage_reports": False,
}


async def test_update_without_agency_keeps_its_row(monkeypatch):
    stored_agency = {**FLAGS_OFF, "prospect_migration": True}
    row = SimpleNamespace(role_permissions={"agency": stored_agency})
    monkeypatch.setattr(settings_endpoints, "_get_or_create", AsyncMock(return_value=row))
    session = SimpleNamespace(add=lambda _r: None, commit=AsyncMock(), refresh=AsyncMock())

    body = RolePermissionsUpdate(ae=FLAGS_OFF, sdr=FLAGS_OFF, marketing=FLAGS_OFF)
    read = await settings_endpoints.update_role_permissions(body, session, SimpleNamespace())

    assert read.agency.prospect_migration is True
    assert row.role_permissions["agency"] == stored_agency


async def test_agency_row_can_be_changed(monkeypatch):
    row = SimpleNamespace(role_permissions={})
    monkeypatch.setattr(settings_endpoints, "_get_or_create", AsyncMock(return_value=row))
    session = SimpleNamespace(add=lambda _r: None, commit=AsyncMock(), refresh=AsyncMock())

    body = RolePermissionsUpdate(ae=FLAGS_OFF, sdr=FLAGS_OFF, marketing=FLAGS_OFF, agency={**FLAGS_OFF, "manage_reports": True})
    read = await settings_endpoints.update_role_permissions(body, session, SimpleNamespace())

    assert read.agency.manage_reports is True
