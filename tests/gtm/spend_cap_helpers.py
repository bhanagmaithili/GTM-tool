"""One line for a test that runs a REAL agent on a new-flow channel: the spend cap defaults to 0 (no real agent call), so such a test sets a cap first. Never changes the check or the default."""
from __future__ import annotations

from gtm.modules.content_sequences import agent_spend, v2_specs
from gtm.modules.sourcing.settings import load as load_settings


async def allow_real_agents(session, usd: float = 100.0) -> None:
    v2_specs.SPECS.setdefault("real", v2_specs.Spec("real", None, (), legacy=True))  # the tests' stand-in agent "real" has a builder entry (an agent with none is refused: test_gtm_v2_inputs)
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), agent_spend.KEY: {"daily_usd": usd}}
    await session.flush()
