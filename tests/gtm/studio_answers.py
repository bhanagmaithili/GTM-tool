"""Recorded shapes of Studio's Content Pipeline answers (v9/v10 and the contract_version 1.0 envelope), as fixtures: no Studio call, no network. Taken from the 21 Nov pipeline note (real keys, short text)."""
from __future__ import annotations

import json
from typing import Any

BODY = "Implementation teams lose weeks to handover gaps. " * 12  # about 600 characters
GOOD_V10: dict[str, Any] = {"workflow": "content-pipeline", "crm_run_id": "r1", "status": "succeeded", "errors": [], "brief": {"status": "ok", "brief": {"topic": "handover"}}, "draft": {"title": "Closing the handover gap", "body": BODY}, "check": {"verdict": "pass"}, "package": {}}
GOOD_PAGE: dict[str, Any] = {**GOOD_V10, "draft": {"h1": "Beacon for handover", "answer_first": "Short answer.", "sections": [{"h2": "Why", "body_md": BODY}], "faq": []}}
GOOD_ENVELOPE: dict[str, Any] = {"workflow": "Mkt v2 - Long-form", "crm_run_id": "r1", "status": "succeeded", "errors": [], "contract_version": "1.0", "result": {"title": "Closing the handover gap", "body": BODY}, "usage": {}}
TRUNCATED: dict[str, Any] = {**GOOD_V10, "status": "partial", "errors": ["draft: output was cut off (max tokens); JSON repaired, last field may be incomplete"], "draft": {"title": "Closing the handover gap", "body": BODY, "_truncated_repaired": True}}
TRUNCATED_NO_STATUS_CHANGE: dict[str, Any] = {**GOOD_V10, "draft": {"title": "Closing the handover gap", "body": BODY, "_truncated_repaired": True}}
FAILED_MISSING: dict[str, Any] = {"workflow": "Mkt v2 - Long-form", "crm_run_id": "r1", "status": "failed", "errors": ["brief: topic"], "contract_version": "1.0", "result": {}, "usage": {}}
EMPTY_BODY: dict[str, Any] = {**GOOD_V10, "draft": {"title": "Closing the handover gap", "body": ""}}
NO_TITLE: dict[str, Any] = {**GOOD_V10, "draft": {"body": BODY}}
TOO_SHORT: dict[str, Any] = {**GOOD_V10, "draft": {"title": "T", "body": "Too short."}}
MALFORMED = '{"workflow": "content-pipeline", "status": "succeeded", "draft": {"title": "x", "body": '  # a JSON string cut mid-text, not parseable


def as_string(answer: dict[str, Any]) -> str:
    return json.dumps(answer)
