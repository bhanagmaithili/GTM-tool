"""get_meddpicc_snapshot feeds task and AI emitters; a legacy string level or
junk in one dimension must not raise for the whole deal."""
from app.services.meddpicc_updates import get_meddpicc_snapshot


def test_snapshot_tolerates_legacy_and_junk_levels():
    snapshot = get_meddpicc_snapshot({"meddpicc": {"metrics": "2", "champion": "high", "economic_buyer": 3}})
    assert snapshot["metrics"] == 2
    assert snapshot["economic_buyer"] == 3
    assert snapshot["champion"] == 0


def test_snapshot_of_missing_qualification_is_all_zero():
    assert set(get_meddpicc_snapshot(None).values()) == {0}
