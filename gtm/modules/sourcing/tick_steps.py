"""Each step of the sourcing tick on its own, so one that fails doesn't stop the others from starting runs and timing them out.

Before this, the tick ran its steps one after another, so an exception in any of them (the intent watch list, a schedule, the returning scan)
ended that minute's tick before a single queued run started or a silent one was timed out. Now a failing step is rolled back, logged by name
and counted, and the rest go on. The caller still reports the failure at the end, so a step that keeps failing stays visible in the task's
failures instead of being hidden.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
T = TypeVar("T")


class TickStepsFailed(Exception):
    """Raised by the task after every step has run, when any of them failed."""

    def __init__(self, names: list[str]) -> None:
        super().__init__(f"sourcing tick: {len(names)} step(s) failed: {', '.join(names)}")
        self.names = names


class Steps:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.failed: list[str] = []

    async def run(self, name: str, work: Callable[[], Awaitable[T]], default: T) -> T:
        """The step's result, or ``default`` if it raised: its work rolled back whole and its name noted."""
        try:
            return await work()
        except Exception:
            await self.session.rollback()
            self.failed.append(name)
            logger.exception("sourcing tick: step %s failed", name)
            return default

    def summary(self) -> dict[str, Any]:
        return {"failed_steps": list(self.failed)}
