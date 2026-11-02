"""What the sourcing tests share: a fake Agent Studio, research results and a run taken from queue to finish."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from gtm.modules.sourcing import results, runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioConnectionRecord, StudioJobSlotRecord, StudioRunRecord

NOW = datetime(2026, 10, 30, 17, 0)  # Friday, 10:00 in Los Angeles.


def account(domain: str, company: str, **fields: Any) -> dict[str, Any]:
    return {"domain": domain, "company": company, "verdict": "Target", "tier": "A", "icp_fit": 8, "intent": 6, "confidence": "high", "reason": f"{company} fits", **fields}


def output(accounts: list[dict] | None = None, **fields: Any) -> dict[str, Any]:
    found = accounts or []
    return {
        "event": "run.completed", "run_id": "ex-1", "rounds": 2, "researched_count": 10, "qualified_count": len(found), "skipped_known_count": 3, "exa_fallbacks": 1,
        "sources_used": ["SRC-1"], "accounts": found, "cross_routed": [], "others": [], "health": {"ok": True, "issues": [], "shortfall": None}, **fields,
    }  # fmt: skip


class FakeStudio:
    """Records what was started. A result posted with ``finish`` arrives through the real endpoint code at the next tick (see conftest)."""

    def __init__(self) -> None:
        self.started: list[tuple[str, dict[str, Any]]] = []
        self.agent_calls: list[dict[str, Any]] = []
        self.pending: list[dict[str, Any]] = []
        self.fail_start: Exception | None = None

    def _record(self, target: str, text: str) -> None:
        # A domain look-up's message is its mode, then the list. Everything else is JSON.
        fields = {"mode": text.split(":", 1)[0], "accounts": json.loads(text.split(":", 1)[1])} if text.startswith("DOMAIN:") else json.loads(text)
        self.started.append((target, {**fields, "data": text}))

    async def trigger_workflow(self, url: str, body: dict[str, Any]) -> None:
        if self.fail_start:
            raise self.fail_start
        self._record(url.split("/webhook/")[1].split("/")[0], body["data"])

    async def run_agent(self, access: Any, *, agent_id: str, query: str, metadata: dict[str, str]) -> None:
        if self.fail_start:
            raise self.fail_start
        self.agent_calls.append({"agent_id": agent_id, "metadata": metadata, "access": access})
        self._record(agent_id, query)

    def finish(self, crm_run_id: str, result: dict[str, Any], status: str = "succeeded", error: str | None = None) -> None:
        self.pending.append({"workflow": "test", "crm_run_id": crm_run_id, "status": status, "output": json.dumps(json.dumps(result)), "error": error})

    async def post_pending(self, session: Any, now: datetime) -> None:
        pending, self.pending = self.pending, []
        for body in pending:
            await results.receive(session, body, now)


async def wire_agents(session, *keys: str) -> None:
    """The key, secret and token an agent call needs, and an ID for each job named."""
    row = await session.get(StudioConnectionRecord, 1)
    if row is None:
        session.add(StudioConnectionRecord(id=1, agent_key_sealed="key", agent_secret_sealed="secret", token_sealed="service-token", token_hash="0" * 64))
    for key in keys:
        slot = await session.get(StudioJobSlotRecord, key)
        slot.studio_id, slot.enabled = f"agent-{key}", True
    await session.flush()


async def run_through(session, studio: FakeStudio, motion: str = "M1", result: dict | None = None, now: datetime = NOW, **kwargs: Any) -> StudioRunRecord:
    run = await runs.queue_run(session, motion, **kwargs)
    await runs.tick(session, studio, now)
    await session.refresh(run)
    assert run.status == "running", run.error
    if result is not None:
        studio.finish(run.execution_id, result)
        await runs.tick(session, studio, now + timedelta(minutes=10))
        await session.refresh(run)
    return run


async def rows(session, **conditions: Any) -> list[SourcingAccountRecord]:
    stmt = select(SourcingAccountRecord).order_by(SourcingAccountRecord.created_at)
    for key, value in conditions.items():
        stmt = stmt.where(getattr(SourcingAccountRecord, key) == value)
    return list((await session.scalars(stmt)).all())
