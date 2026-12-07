"""The Event mapping: what each conversion event is worth, which deal stages make which event, and how old an event may be when it is sent to each platform. A marketing admin edits it; the defaults are the Demand gen flow's own.
It changes only the rows built from now on (a row already built keeps the value it was built with), and nothing is sent by changing it."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.stages import DEFAULT_STAGES
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Unprocessable

KEY = "event_mapping"  # in the Marketing settings map
EVENTS = ("sql", "opportunity", "closed_won")  # the events a deal stage can make; MQL comes from the score rule, in Lead scoring's Rules
EDITABLE_VALUES = ("mql", "sql")  # Opportunity sends the deal amount and Closed won the revenue: they are the deal's own
DEFAULT_VALUES = {"mql": Decimal("100.00"), "sql": Decimal("5000.00")}
DEFAULT_DEAL_STAGE = {"demo_done": "sql", "poc_agreed": "opportunity", "closed_won": "closed_won"}
DEFAULT_WINDOWS = {"google_ads": 90, "linkedin": 90, "meta": 7, "reddit": 30, "openai": 30}  # how old an event may be when it is sent (to confirm with each platform)
STAGE_IDS = {s["id"]: s["label"] for s in DEFAULT_STAGES}


@dataclass(frozen=True)
class Mapping:
    values: dict[str, Decimal] = field(default_factory=lambda: dict(DEFAULT_VALUES))
    deal_stage: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_DEAL_STAGE))
    windows: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_WINDOWS))
    saved_by: str | None = None
    saved_at: str | None = None

    @property
    def changed(self) -> bool:
        return self.values != DEFAULT_VALUES or self.deal_stage != DEFAULT_DEAL_STAGE or self.windows != DEFAULT_WINDOWS


def _money(label: str, raw: Any) -> Decimal:
    try:
        value = Decimal(str(raw)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as error:
        raise Unprocessable(f"{label}: type an amount in dollars.") from error
    if value <= 0 or value > Decimal("10000000"):
        raise Unprocessable(f"{label}: an amount between $0.01 and $10,000,000.")
    return value


def validate(body: dict[str, Any]) -> dict[str, Any]:
    """The mapping as it will be stored, or the first thing wrong in words."""
    values = {k: _money(f"The {k.upper()} value", body.get("values", {}).get(k, DEFAULT_VALUES[k])) for k in EDITABLE_VALUES}
    deal_stage: dict[str, str] = {}
    for stage, event in (body["deal_stage"] if "deal_stage" in body else DEFAULT_DEAL_STAGE).items():
        if stage not in STAGE_IDS:
            raise Unprocessable(f"{stage}: that is not a deal stage.")
        if event not in EVENTS:
            raise Unprocessable(f"{STAGE_IDS[stage]}: pick SQL, Opportunity or Closed won, or leave it out.")
        deal_stage[stage] = event
    if not deal_stage:
        raise Unprocessable("At least one deal stage has to make an event.")
    windows: dict[str, int] = {}
    for platform, default in DEFAULT_WINDOWS.items():
        raw = (body.get("windows") or {}).get(platform, default)
        if not isinstance(raw, int) or isinstance(raw, bool) or not 1 <= raw <= 365:
            raise Unprocessable(f"{platform}: the upload window is a number of days, 1 to 365.")
        windows[platform] = raw
    return {"values": {k: str(v) for k, v in values.items()}, "deal_stage": deal_stage, "windows": windows}


async def load(session: AsyncSession) -> Mapping:
    saved = ((await load_settings(session)).event_sweeps or {}).get(KEY)
    if not isinstance(saved, dict):
        return Mapping()
    try:
        clean = validate(saved)
    except Unprocessable:
        return Mapping()  # a stored mapping that can't be used falls back to the defaults, never to a half-read one
    return Mapping(values={k: Decimal(v) for k, v in clean["values"].items()}, deal_stage=clean["deal_stage"], windows=clean["windows"], saved_by=saved.get("by"), saved_at=saved.get("at"))


async def save(session: AsyncSession, body: dict[str, Any], by: str, now: datetime) -> Mapping:
    clean = validate(body)
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {**clean, "by": by, "at": now.isoformat(timespec="seconds")}}
    await session.flush()
    return await load(session)


async def reset(session: AsyncSession) -> Mapping:
    row = await load_settings(session)
    kept = dict(row.event_sweeps or {})
    kept.pop(KEY, None)
    row.event_sweeps = kept
    await session.flush()
    return Mapping()
