"""Slice 0: the agent gate imports run_steps and service; each import order loads in a FRESH interpreter (a cycle one order hides shows as a non-zero exit)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ORDERS = {
    "gate_first": ["gtm.modules.content_sequences.agent_gate", "gtm.modules.content_sequences.agent", "app.celery_app"],
    "contract_first": ["gtm.modules.content_sequences.agent_contract", "gtm.modules.content_sequences.pipeline", "gtm.modules.content.service"],
    "worker": ["gtm.modules.directories.service", "app.celery_app", "gtm.modules.content_sequences.agent_gate"],
}


@pytest.mark.parametrize("name", list(ORDERS))
def test_the_gate_loads_in_every_order(name: str):
    done = subprocess.run([sys.executable, "-c", "; ".join(f"import {m}" for m in ORDERS[name])], cwd=ROOT, capture_output=True, text=True, timeout=600, check=False)
    assert done.returncode == 0, f"{name}: {done.stderr[-1500:]}"
