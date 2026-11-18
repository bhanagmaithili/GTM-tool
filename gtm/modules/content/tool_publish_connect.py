"""Where a publish adapter gets a tool's saved keys: the tool connections engine (Settings, Integrations), read import-tolerantly because that engine may not be on every build.

Keys are entered by a person there, kept sealed, and are only ever handed to the adapter's client. Nothing here returns, logs or stores one.
"""
from __future__ import annotations

import importlib
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.tool_publish import NotConnected

ENGINE = "gtm.modules.tool_sync.service"


async def values_for(session: AsyncSession, tool: str, needed: tuple[str, ...]) -> dict[str, str]:
    """The saved fields of one tool connection (secret and not), only when it is switched on and every needed field is saved. Raises NotConnected otherwise."""
    try:
        engine: Any = importlib.import_module(ENGINE)
        models: Any = importlib.import_module("gtm.modules.tool_sync.models")
    except ImportError as error:
        raise NotConnected() from error
    row = await session.get(models.ToolConnection, tool)
    if row is None or not row.enabled:
        raise NotConnected("This tool's connection is switched off in Settings, Integrations.")
    values = {**{k: str(v) for k, v in (row.settings or {}).items()}, **engine._secrets(row)}
    if missing := [name for name in needed if not values.get(name)]:
        raise NotConnected(f"This tool's connection is missing: {', '.join(missing)}.")
    return values

