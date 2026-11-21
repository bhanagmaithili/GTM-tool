"""One line for a test that runs a REAL agent on a new-flow channel: the spend cap defaults to 0 (no real agent call), so such a test sets a cap first. Never changes the check or the default."""
from __future__ import annotations

from gtm.modules.content_sequences import agent_spend
from gtm.modules.sourcing.settings import load as load_settings


async def allow_real_agents(session, usd: float = 100.0) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), agent_spend.KEY: {"daily_usd": usd}}
    await session.flush()
