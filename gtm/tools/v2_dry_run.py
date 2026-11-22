"""Read-only preview of the input a Studio v2 workflow would be sent for one content run: the KEY NAMES and the number of characters in each key, the total, the 60 000 limit, and what is missing. Never values, never a Studio call,
nothing queued or written (the session is rolled back).

    python -m gtm.tools.v2_dry_run <content_run_id> <agent> [--stage draft|recheck|package]
    e.g. python -m gtm.tools.v2_dry_run 5b1e... social-drafter
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from types import SimpleNamespace

from gtm.integrations.studio import StudioError
from gtm.modules.content_sequences import agent
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.v2_inputs import SPECS, size_of
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def preview(session, run_id: uuid.UUID, name: str, stage: str) -> dict:
    run = await session.get(Run, run_id)
    if run is None:
        return {"error": "No such content run."}
    studio = SimpleNamespace(id=uuid.uuid4(), job_slot=f"marketing.agent.{name}", request={"content_run_id": str(run.id), "piece_id": str(run.piece_id) if run.piece_id else None, "stage": stage, "agent": "pipeline", "studio_agent": name, "contract_version": "1.0"})
    agent.agent_spend.refuse = _no_refusal  # the preview never settles or refuses a run
    try:
        payload = await agent.build(session, studio, utc_now_naive())
    except StudioError as why:
        return {"agent": name, "stage": stage, "refusal": str(why), "keys": {}, "limit": 60_000}
    return {"agent": name, "stage": stage, "keys": {k: len(json.dumps(v, ensure_ascii=False)) for k, v in payload.items()}, "total_chars": size_of(payload), "limit": 60_000, "v2_workflow": name in SPECS and not SPECS[name].legacy, "refusal": None}


async def _no_refusal(*_a, **_k):
    return None


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("agent")
    parser.add_argument("--stage", default="draft", choices=("draft", "recheck", "package"))
    args = parser.parse_args()
    async with get_session_factory()() as session:
        try:
            print(json.dumps(await preview(session, uuid.UUID(args.run_id), args.agent, args.stage), indent=2))
        finally:
            await session.rollback()  # read only: nothing is kept
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
