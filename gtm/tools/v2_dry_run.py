"""Read-only preview of the input a Studio v2 workflow would be sent for one content run: key NAMES (nested ones too) and the number of characters in each, the total as the sender counts it, the 60 000 limit, and what is missing.
Never values, never a Studio call, nothing queued, saved or flushed: the run is only read, the overrides below live in memory, and the session is rolled back and emptied (safe on a read-only connection).

    python -m gtm.tools.v2_dry_run <content_run_id> <agent> [--stage draft|recheck|package]
        [--brief-json '{"proof_points": ["TEST proof point: nothing here is a real claim"]}'] [--space "Employee advocacy"]

--brief-json and --space are what-if overrides applied in memory only (to prove the pass line before a real piece exists): they are never stored.
``crm_run_id`` is added to every Studio call by gtm/modules/sourcing/runs.py ``_flatten`` (the run's own id) when the run is sent; the preview adds a stand-in of the same length so the counts equal the real payload.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any
from unittest import mock

from gtm.integrations.studio import StudioError
from gtm.modules.content_sequences import agent, run_template, v2_inputs
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.v2_specs import MAX_CHARS, SPECS
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


def outline(payload: dict[str, Any]) -> dict[str, Any]:
    """Per top-level key: its characters, and for an object its keys with their characters, for a list its length and the item keys. Never a value."""
    def chars(v: Any) -> int:
        return len(json.dumps(v, default=str))

    out: dict[str, Any] = {}
    for key, value in payload.items():
        row: dict[str, Any] = {"chars": chars(value)}
        if isinstance(value, dict):
            row["keys"] = {k: chars(v) for k, v in value.items()}
        elif isinstance(value, list):
            row["items"] = len(value)
            if value and all(isinstance(i, dict) for i in value):
                row["item_keys"] = sorted({k for i in value for k in i})
        out[key] = row
    return out


async def _no_refusal(*_a: Any, **_k: Any) -> None:
    return None


async def preview(session: Any, run_id: uuid.UUID, name: str, stage: str, *, brief: dict[str, Any] | None = None, space: str | None = None) -> dict[str, Any]:
    token = None
    try:
        with session.no_autoflush:  # nothing the build touches in memory is ever written
            run = await session.get(Run, run_id)
            if run is None:
                return {"error": "No such content run."}
            if brief:
                run.brief = {**(run.brief if isinstance(run.brief, dict) else {}), **brief}  # in memory only
            token = v2_inputs.PREVIEW.set({"space": space} if space else None)
            studio = SimpleNamespace(id=uuid.uuid4(), job_slot=f"marketing.agent.{name}", request={"content_run_id": str(run.id), "piece_id": str(run.piece_id) if run.piece_id else None, "stage": stage, "agent": "pipeline", "studio_agent": name, "contract_version": "1.0"})
            if stage == "draft" and v2_inputs.is_v2(name):  # the same pre-send gate the real start goes through, first: a preview can never pass where the real path stops
                seq = (await run_template.of_run(session, run)).seq
                gate = v2_inputs.sketch_gap(run, name, getattr(seq, "piece_kind", None), None, str(getattr(seq, "channel", None) or run.channel_key or ""))
                if gate:
                    return {"agent": name, "stage": stage, "overrides": sorted([*(["brief"] if brief else []), *(["space"] if space else [])]), "limit": MAX_CHARS, "refusal": gate, "gate": "pre-send", "keys": {}}
            head = {"agent": name, "stage": stage, "overrides": sorted([*(["brief"] if brief else []), *(["space"] if space else [])]), "limit": MAX_CHARS}
            try:
                with mock.patch.object(agent.agent_spend, "refuse", _no_refusal):  # the preview never settles or refuses a run
                    payload = await agent.build(session, studio, utc_now_naive())
            except StudioError as why:
                return {**head, "refusal": str(why), "keys": {}}
        sent = {**payload, "crm_run_id": str(studio.id)}  # what runs._flatten adds on send
        return {**head, "refusal": None, "v2_workflow": name in SPECS and not SPECS[name].legacy, "total_chars": v2_inputs.size_of(sent), "keys": outline(sent)}
    finally:
        if token is not None:
            v2_inputs.PREVIEW.reset(token)
        session.expunge_all()  # drop every in-memory change (the override, the run's message) without flushing
        await session.rollback()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("agent")
    parser.add_argument("--stage", default="draft", choices=("draft", "recheck", "package"))
    parser.add_argument("--brief-json", default=None)
    parser.add_argument("--space", default=None)
    args = parser.parse_args()
    async with get_session_factory()() as session:
        print(json.dumps(await preview(session, uuid.UUID(args.run_id), args.agent, args.stage, brief=json.loads(args.brief_json) if args.brief_json else None, space=args.space), indent=2))
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
