"""Migration 172 splits "manage the team" into named permissions, and its downgrade takes back exactly what it added."""
import importlib.util
from pathlib import Path


def _migration_172():
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "172_permissions_and_audit.py"
    spec = importlib.util.spec_from_file_location("migration_172", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_each_role_keeps_what_it_had_and_the_downgrade_restores_it_exactly():
    migration = _migration_172()
    # As staging and production hold it: only the AE and SDR roles have an entry.
    saved = {"ae": {"crm_import": False, "prospect_migration": True, "manage_team": True, "run_pre_meeting_intel": True},
             "sdr": {"crm_import": False, "prospect_migration": True, "manage_team": False, "run_pre_meeting_intel": False}}  # fmt: skip
    upgraded = migration.with_new_permissions(saved)
    assert all(upgraded["ae"][key] for key in migration.SPLIT) and not any(upgraded["sdr"][key] for key in migration.SPLIT)
    assert (upgraded["sdr"]["export_data"], upgraded["agency"]["export_data"], upgraded["marketing"]["approve_leads"]) == (True, False, False)
    assert migration.without_new_permissions(upgraded) == saved
    # A setting changed after the upgrade survives the downgrade; nothing that was there before is lost.
    upgraded["sdr"]["crm_import"] = True
    assert migration.without_new_permissions(upgraded)["sdr"]["crm_import"] is True
    assert migration.without_new_permissions(migration.with_new_permissions(None)) == {}
    # A part of "manage the team" taken away after the upgrade isn't given back by the rollback.
    upgraded["ae"]["manage_users"] = False
    assert migration.without_new_permissions(upgraded)["ae"]["manage_team"] is False
