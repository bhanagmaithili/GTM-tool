"""Import order must not matter. The web app and the Celery worker load modules in different orders, so each order runs in a FRESH interpreter: an import cycle that one order hides (a test suite imports in one fixed
order) shows here as a non-zero exit. The cycle this guards: content.service > next_step > piece_next > run_steps > content_sequences.service > content.service."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ORDERS = {
    "worker": ["gtm.modules.directories.service", "app.celery_app", "gtm.modules.content.make_live"],
    "content_first": ["gtm.modules.content.service", "gtm.modules.content.make_live", "gtm.modules.content_sequences.run_steps"],
    "sequences_first": ["gtm.modules.content_sequences.service", "gtm.modules.content_sequences.run_steps", "gtm.modules.content.service"],
    "run_steps_first": ["gtm.modules.content_sequences.run_steps", "gtm.modules.content.service", "gtm.modules.content_plan.slots"],
    "run_seq_first": ["gtm.modules.content_sequences.run_seq", "gtm.modules.content_sequences.theme_block", "gtm.modules.content_sequences.measure_tasks", "gtm.modules.content.service", "app.celery_app"],
    "worker_then_run_seq": ["app.celery_app", "gtm.modules.content_sequences.run_seq", "gtm.modules.content_sequences.piece_next", "gtm.modules.content_sequences.recheck"],
    "agent_parts_first": ["gtm.modules.content_sequences.agent_parts", "gtm.modules.content_sequences.agent", "app.celery_app", "gtm.modules.content.service"],
    "agent_then_run_seq": ["gtm.modules.content_sequences.agent", "gtm.modules.content_sequences.run_seq", "gtm.modules.content_sequences.recheck"],
    "placeholders_first": ["gtm.modules.content.draft_placeholders", "gtm.modules.content.tool_publish_brevo", "gtm.modules.content.draft_text"],
    "template_inputs_first": ["gtm.modules.content_sequences.template_inputs", "gtm.modules.content_sequences.agent", "app.celery_app", "gtm.modules.content.service"],
    "agent_then_template_inputs": ["gtm.modules.content_sequences.agent", "gtm.modules.content_sequences.template_inputs", "gtm.modules.content.piece_fields"],
    "piece_types_first": ["gtm.modules.content.piece_types", "gtm.modules.content.piece_fields", "gtm.modules.content_sequences.template_inputs", "app.celery_app"],
    "limits_first": ["gtm.modules.marketing_plan.limits", "gtm.modules.content_sequences.agent_contract", "gtm.modules.marketing_plan.workflows_limits_api", "app.celery_app"],
    "contract_then_limits": ["gtm.modules.content_sequences.agent_contract", "gtm.modules.content_sequences.agent_gate", "gtm.modules.marketing_plan.limits"],
    "checkers_first": ["gtm.modules.content.checkers", "gtm.modules.content.piece_fields", "gtm.modules.content_sequences.template_inputs", "gtm.modules.marketing_plan.setup_spec", "app.celery_app"],
    "package_inputs_first": ["gtm.modules.content_sequences.template_inputs", "gtm.modules.content_sequences.package_page", "gtm.modules.content_sequences.agent", "app.celery_app"],
    "spend_cap_first": ["gtm.modules.content_sequences.agent_spend", "gtm.modules.content_sequences.agent", "gtm.modules.marketing_plan.spend_cap", "app.celery_app", "gtm.modules.content.service"],
    "agent_then_spend_cap": ["gtm.modules.content_sequences.agent", "gtm.modules.content_sequences.agent_spend", "gtm.modules.marketing_plan.workflows_spend_cap_api", "gtm.modules.sourcing.runs"],
    "plan_first": ["gtm.modules.content_plan.slots", "gtm.modules.content.service", "gtm.modules.marketing_backlog.fill_waiting", "app.celery_app"],
}


@pytest.mark.parametrize("name", list(ORDERS))
def test_every_import_order_loads_in_a_fresh_interpreter(name: str):
    code = "; ".join(f"import {m}" for m in ORDERS[name])
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=600, check=False)
    assert done.returncode == 0, f"{name}: {done.stderr[-1500:]}"
