"""RFC 7386 merge semantics used for Deal.qualification and Contact.enrichment_data."""
from app.services.json_merge_patch import merge_patch


def test_partial_patch_keeps_untouched_keys():
    stored = {"close_reason": "budget", "meddpicc": {"metrics": 2, "champion": 1}}
    merged = merge_patch(stored, {"meddpicc": {"champion": 3}})
    assert merged == {"close_reason": "budget", "meddpicc": {"metrics": 2, "champion": 3}}


def test_null_removes_only_that_key():
    stored = {"meddpicc_details": {"metrics": {"notes": "n", "contact": {"name": "A"}}}}
    merged = merge_patch(stored, {"meddpicc_details": {"metrics": {"contact": None}}})
    assert merged == {"meddpicc_details": {"metrics": {"notes": "n"}}}


def test_lists_and_scalars_replace():
    stored = {"tags": ["a", "b"], "score": 1}
    assert merge_patch(stored, {"tags": ["c"], "score": 2}) == {"tags": ["c"], "score": 2}


def test_full_object_from_a_current_client_round_trips():
    stored = {"meddpicc": {"metrics": 1}, "meddpicc_details": {"metrics": {"notes": "old"}}}
    sent = {"meddpicc": {"metrics": 2}, "meddpicc_details": {"metrics": {"notes": "new"}}}
    assert merge_patch(stored, sent) == sent


def test_stale_full_object_no_longer_erases_keys_it_never_had():
    # The drawer loaded the deal before the stage move stamped the close
    # reason; its MEDDPICC save must not wipe that reason.
    stored = {"meddpicc": {"metrics": 1}, "close_reason": "budget", "close_reason_detail": "cut"}
    sent = {"meddpicc": {"metrics": 2}}
    merged = merge_patch(stored, sent)
    assert merged["close_reason"] == "budget"
    assert merged["close_reason_detail"] == "cut"
    assert merged["meddpicc"] == {"metrics": 2}


def test_never_mutates_inputs_and_returns_new_objects():
    stored = {"meddpicc": {"metrics": 1}}
    patch = {"meddpicc": {"champion": 2}}
    merged = merge_patch(stored, patch)
    assert stored == {"meddpicc": {"metrics": 1}}
    assert patch == {"meddpicc": {"champion": 2}}
    assert merged is not stored and merged["meddpicc"] is not stored["meddpicc"]


def test_non_dict_target_is_treated_as_empty():
    assert merge_patch(None, {"a": 1}) == {"a": 1}
    assert merge_patch("legacy", {"a": {"b": None}}) == {"a": {}}
