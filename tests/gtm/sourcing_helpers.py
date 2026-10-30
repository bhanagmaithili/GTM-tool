"""What the sourcing tests share: a fake Agent Studio, research results and a run taken from queue to finish."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord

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
    def __init__(self) -> None:
        self.started: list[tuple[str, dict[str, Any]]] = []
        self.executions: dict[str, dict[str, Any]] = {}
        self.fail_start: Exception | None = None
        self.fail_read: Exception | None = None
        self.fail_answer: Exception | None = None
        self.answers: list[tuple[str, str]] = []

    async def start(self, workflow_id: str, payload: dict[str, Any]) -> str:
        if self.fail_start:
            raise self.fail_start
        self.started.append((workflow_id, payload))
        execution_id = f"ex-{len(self.started)}"
        self.executions[execution_id] = {"status": "running"}
        return execution_id

    async def execution(self, execution_id: str) -> dict[str, Any]:
        if self.fail_read:
            raise self.fail_read
        return self.executions[execution_id]

    async def workflow_exists(self, workflow_id: str) -> bool | None:
        return True

    async def answer_gate(self, execution_id: str, answer: str) -> None:
        if self.fail_answer:
            raise self.fail_answer
        self.answers.append((execution_id, answer))

    def finish(self, execution_id: str, result: dict[str, Any], status: str = "succeeded") -> None:
        self.executions[execution_id] = {"status": status, "context": {"vars": {"publish": {"output": json.dumps(json.dumps(result))}}}}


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
