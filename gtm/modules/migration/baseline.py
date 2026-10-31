"""What M0 expects to find (spec 31.15): the counts from the verified production dump of 2026-10-31 08:05 UTC, which replace the estimates in 31.5."""
from __future__ import annotations

DUMP_FILE = "beacon-prod-20261031-080532Z.dump"
DUMP_SHA256 = "eae741ad5dd7eafe3c788df9263173319faa6642c270465314ca83e861c5d968"
DUMP_BYTES = 50_643_866
DUMP_ALEMBIC = "155"
DUMP_TOTAL_ROWS = 110_253
EXPECTED: dict[str, int] = {
    "companies": 1_700, "contacts": 6_967, "deals": 776, "deal_contacts": 3_214, "activities": 62_123, "meetings": 1_869, "call_recordings": 7_390, "tasks": 3_830, "outreach_sequences": 3_049, "users": 24,
}  # fmt: skip
# Older one-off backups already in the database. No job ever drops these.
KEPT_BACKUP_TABLES = ("contact_ownership_backup_121", "recotap_link_backup_123", "activity_detach_backup_124", "contact_move_backup_124", "deal_contact_detach_backup_124", "meeting_link_backup_124", "outreach_lane_backup_131")


def compare(found: dict[str, int]) -> dict[str, dict[str, int]]:
    """Each table's expected and found count. Production moves on after the dump, so this informs rather than stops anything."""
    return {table: {"expected": expected, "found": found.get(table, 0), "difference": found.get(table, 0) - expected} for table, expected in EXPECTED.items()}
