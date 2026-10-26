"""Model IDs come from settings, and every setting is declared once.

The cheap-model and transcription IDs used to be string literals in five
modules, so switching models meant hunting them down; and the Zippy/Qdrant
settings were declared twice in Settings, where the later copy silently won.
"""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

from app.config import Settings

ROOT = Path(__file__).resolve().parents[1]

MODEL_CALL_SITES = [
    "app/tasks/email_sync.py",
    "app/services/personal_email_sync.py",
    "app/services/tldv_sync.py",
    "app/services/text_extraction.py",
    "app/tasks/transcribe_call.py",
]


def _settings_declarations() -> Counter:
    tree = ast.parse((ROOT / "app/config.py").read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    names = [
        stmt.target.id
        for stmt in cls.body
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
    ]
    return Counter(names)


def test_every_setting_is_declared_once():
    duplicated = {name: n for name, n in _settings_declarations().items() if n > 1}
    assert duplicated == {}


def test_model_ids_are_not_hard_coded_in_call_sites():
    for rel in MODEL_CALL_SITES:
        source = (ROOT / rel).read_text()
        assert "claude-haiku" not in source, rel
        assert '"whisper-1"' not in source, rel


def test_model_defaults_keep_todays_values():
    fields = Settings.model_fields
    assert fields["CLAUDE_MODEL_SIMPLE"].default == "claude-haiku-4-5-20251001"
    assert fields["OPENAI_TRANSCRIPTION_MODEL"].default == "whisper-1"
    assert fields["ZIPPY_MODEL"].default == "claude-sonnet-4-6"
    assert fields["QDRANT_COLLECTION"].default == "beacon_knowledge"
