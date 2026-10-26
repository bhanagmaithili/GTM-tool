"""Settings shows the tl;dv cursor from the block the sync now writes, not
the frozen legacy top-level key."""
from app.api.v1.endpoints.settings import _normalized_sync_schedule


def test_last_synced_comes_from_the_tldv_block():
    read = _normalized_sync_schedule(
        {"tldv_last_synced_at": "2026-10-01T00:00:00", "tldv_sync": {"last_synced_at": "2026-10-25T09:30:00"}}
    )
    assert read.tldv_last_synced_at == "2026-10-25T09:30:00"


def test_legacy_key_still_shown_before_the_first_new_run():
    assert _normalized_sync_schedule({"tldv_last_synced_at": "2026-10-01T00:00:00"}).tldv_last_synced_at == "2026-10-01T00:00:00"
